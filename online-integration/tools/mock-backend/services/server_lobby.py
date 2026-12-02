"""Host-owned lobby configuration and a private bridge to live Java rooms."""
from http.client import HTTPConnection
from pathlib import Path
import json
import secrets
import threading
import time

from .common import HttpError

TEAMS = ("auto", "team-blue", "team-green")
DEFAULTS = dict(name="", capacity=16, bots=8, autobalance=True,
                team_switch=True, map="", mode="", preset="")


def preset_description(data):
    defines = data.get("defines", {})
    parts = []
    for key, label in (("primary", "Без основного оружия"), ("secondary", "Без пистолетов"), ("special", "Без спецоружия")):
        if defines.get(key) == "disabled": parts.append(label)
    allowed = data.get("limit-slots")
    if allowed and "slot-special" not in allowed and defines.get("special") != "disabled":
        parts.append("Без спецоружия")
    weapon_names = dict(classic="классика",xm8="XM8",gepard="Гепард",g11="G11",toz34="ТОЗ-34")
    limits = data.get("limit-tags", {})
    common = limits.get("slot-primary") and limits.get("slot-primary") == limits.get("slot-secondary")
    if common: parts.append("Оружие: " + ", ".join(weapon_names.get(t,t) for t in limits["slot-primary"]))
    for slot, tags in limits.items():
        if common and slot in ("slot-primary", "slot-secondary"): continue
        title = {"slot-primary":"Основное", "slot-secondary":"Пистолеты"}.get(slot, "Оружие")
        parts.append(title + ": " + ", ".join(weapon_names.get(t, t) for t in tags))
    for key, value, label in (("friendlyFire", "true", "Урон союзникам"),
                              ("minimapEnabled", "false", "Без миникарты"),
                              ("shortVisibility", "true", "Короткая видимость"),
                              ("extendedTakeTime", "true", "Долгий подбор"),
                              ("tracers", "disabled", "Без трассеров"),
                              ("weaponStats", "disabled", "Без характеристик оружия")):
        if str(defines.get(key)).lower() == value: parts.append(label)
    return ". ".join(parts) + "." if parts else "Обычное снаряжение и правила выбранного режима."


def room_request(room, command):
    if not room or not room.alive() or not getattr(room, "admin_key", None):
        raise HttpError(409, {"error": "Игровой сервер ещё не готов."})
    connection = HTTPConnection("127.0.0.1", room.ports[2], timeout=4)
    try:
        connection.request("POST", "/redux-admin", json.dumps(command).encode(),
                           {"X-Redux-Admin": room.admin_key, "Content-Type": "application/json"})
        response = connection.getresponse()
        result = json.loads(response.read())
        if response.status != 200:
            raise HttpError(response.status, result)
        return result
    finally:
        connection.close()


class ServerLobby:
    def __init__(self, hub):
        self.hub = hub
        self.lock = threading.RLock()
        saved = hub.app.storage.get("server-lobby", "settings") or {}
        self.settings = dict(DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS})
        self.settings["name"] = self.settings["name"] or hub.name + " — Redux"
        self.teams, self.ready, self.kicked = {}, set(), {}
        self.bans = hub.app.storage.get("server-lobby", "bans") or {}
        self.activity_cache = (None, {}, 0)
        self.activity_loading = False

    def activity(self, room):
        key, cached, sampled = self.activity_cache
        if room and not self.activity_loading and (key != room.id or time.monotonic() - sampled > 3):
            self.activity_loading = True
            def refresh():
                try:
                    result = room_request(room, {"op": "state"})
                    self.activity_cache = room.id, {k: result[k] for k in ("map", "mode") if result.get(k)}, time.monotonic()
                except (OSError, ValueError, HttpError):
                    self.activity_cache = room.id, {}, time.monotonic()
                finally:
                    self.activity_loading = False
            threading.Thread(target=refresh, name="Server activity", daemon=True).start()
        return cached if room and key == room.id else {}

    def blocked(self, account):
        return account in self.bans or self.kicked.get(account, 0) > time.monotonic()

    def check_join(self, account):
        if account == self.hub.owner:
            return
        if self.blocked(account):
            raise HttpError(403, {"error": "Доступ к этому серверу закрыт хозяином."})
        active = {a for a, seen in self.hub.seen.items() if seen > time.monotonic() - 12}
        if account not in active and len(active) >= self.settings["capacity"]:
            raise HttpError(409, {"error": "Сервер заполнен."})

    def active_rooms(self):
        master = getattr(self.hub.app, "game_master", None)
        if not master:
            return []
        return [r for r in list(master.rooms.values())
                if r.alive() and (r.game == "lobby" or r is self.hub.match)]

    def live(self, command, required=False):
        results = []
        for room in self.active_rooms():
            try:
                results.append(room_request(room, command))
            except (OSError, ValueError, HttpError):
                if required:
                    raise
        return results

    def snapshot(self, account, owner):
        hub = self.hub
        names, live_players = {}, {}
        live_state = {}
        room = hub.match if hub.match and hub.match.alive() else hub.room(hub.owner)
        if room:
            try:
                live_state = room_request(room, {"op": "state"})
                for p in live_state.get("players", []):
                    if p.get("account"):
                        live_players[str(p["account"])] = p
            except (OSError, ValueError, HttpError):
                pass
        people = {a for a, seen in list(hub.seen.items())
                  if seen > time.monotonic() - 12 and not self.blocked(a)}
        if hub.owner:
            people.add(hub.owner)
        players = []
        for a in sorted(people, key=lambda a: (a != hub.owner, a)):
            profile = hub.app.storage.get("profiles", a) or {}
            live = live_players.get(a, {})
            players.append(dict(account=a, name=profile.get("name") or live.get("name") or a,
                                host=a == hub.owner, ready=a in self.ready,
                                team=(live.get("team") if hub.match and hub.match.alive() else None) or self.teams.get(a, "auto"),
                                ping=live.get("ping", -1), bot=False))
        for p in live_state.get("players", []):
            if p.get("bot"):
                players.append(dict(p, account="bot:" + str(p["id"]), ready=True, host=False))
        presets = {}
        for name in ("server-settings.json", "server-duel.json", "server-lobby.json"):
            try:
                data = json.loads((Path(hub.app.server_dir) / name).read_text(encoding="utf-8-sig"))
                presets.update(data.get("presets", {}))
            except (ValueError, OSError):
                pass
        human_count = max(1, sum(not p.get("bot") for p in players))
        visible_settings = dict(self.settings)
        visible_settings["bots"] = min(visible_settings["bots"], max(0, visible_settings["capacity"] - human_count))
        return dict(settings=visible_settings, players=players, owner=owner, me=account,
                    human_count=human_count, bot_limit=min(30, max(0, self.settings["capacity"] - human_count)),
                    preset_info={p: preset_description(value) for p, value in presets.items()},
                    published=getattr(getattr(hub.app, "steam_hub", None), "mode", "idle") == "host",
                    maps=hub.maps, presets=sorted(presets), running=bool(hub.match and hub.match.alive()),
                    current=live_state, bans=[dict(account=a, name=n) for a, n in self.bans.items()] if owner else [])

    def configure(self, changes):
        if not isinstance(changes, dict):
            raise HttpError(400)
        candidate = dict(self.settings)
        for key, value in changes.items():
            if key not in DEFAULTS:
                raise HttpError(400)
            if key in ("capacity", "bots"):
                if type(value) is not int or not (2 <= value <= 32 if key == "capacity" else 0 <= value <= 30):
                    raise HttpError(400)
            elif key in ("autobalance", "team_switch"):
                if type(value) is not bool:
                    raise HttpError(400)
            elif not isinstance(value, str) or len(value) > (48 if key == "name" else 80):
                raise HttpError(400)
            candidate[key] = value.strip() if isinstance(value, str) else value
        if not candidate["name"] or any(ord(c) < 32 for c in candidate["name"]):
            raise HttpError(400)
        if candidate["map"] and candidate["map"] not in self.hub.maps:
            raise HttpError(400)
        modes = {m for modes in self.hub.maps.values() for m in modes}
        if candidate["mode"] and candidate["mode"] not in modes:
            raise HttpError(400)
        if candidate["map"] and candidate["mode"] and candidate["mode"] not in self.hub.maps[candidate["map"]]:
            raise HttpError(400, {"error": "Карта не поддерживает выбранный режим."})
        presets = self.snapshot(self.hub.owner, True)["presets"]
        if candidate["preset"] and candidate["preset"] not in presets:
            raise HttpError(400)
        if candidate["mode"] == "duel":
            candidate["capacity"], candidate["bots"] = 2, 0
            if candidate["preset"]:
                raise HttpError(400, {"error": "В дуэли используются собственные правила: выберите стандартный пресет."})
        active_accounts = {a for a,t in self.hub.seen.items() if t > time.monotonic() - 12 and not self.blocked(a)}
        if self.hub.owner: active_accounts.add(self.hub.owner)
        active = max(1, len(active_accounts))
        if candidate["capacity"] < active:
            raise HttpError(409, {"error": "Лимит меньше числа подключённых игроков."})
        bot_limit = min(30, candidate["capacity"] - active)
        if candidate["bots"] > bot_limit:
            if "bots" in changes:
                raise HttpError(400, {"error": "Боты занимают свободные места. Сейчас доступно: " + str(bot_limit)})
            candidate["bots"] = bot_limit
        if self.hub.match and self.hub.match.alive():
            # Map/mode/preset/capacity are locked during a match; bot and balance
            # controls are live and are acknowledged by the game server first.
            if any(candidate[k] != self.settings[k] for k in ("map", "mode", "preset", "capacity")):
                raise HttpError(409, {"error": "Сначала завершите текущий матч."})
            room_request(self.hub.match, dict(op="configure", bots=candidate["bots"],
                         autobalance=candidate["autobalance"], team_switch=candidate["team_switch"]))
        self.settings = candidate
        self.hub.app.storage.put("server-lobby", "settings", candidate)
        self.ready.clear()

    def command(self, account, owner, args):
        with self.lock:
            op = args.get("op", "state")
            if self.blocked(account) and not owner:
                raise HttpError(403)
            if op == "ready":
                if args.get("ready", True): self.ready.add(account)
                else: self.ready.discard(account)
            elif op == "team":
                target = str(args.get("account", account))
                team = args.get("team")
                if team not in TEAMS or (not owner and (target != account or not self.settings["team_switch"])):
                    raise HttpError(403)
                known = {p["account"] for p in self.snapshot(account, owner)["players"]}
                if target not in known:
                    raise HttpError(404)
                if self.hub.match and self.hub.match.alive():
                    if target.startswith("bot:") and owner:
                        room_request(self.hub.match, dict(op="team", id=int(target[4:]), team=team))
                    else:
                        room_request(self.hub.match, dict(op="team", account=target, team=team))
                self.teams[target] = team
                self.ready.discard(target)
            elif op != "state":
                if not owner:
                    raise HttpError(403)
                if op == "configure":
                    self.configure(args.get("settings", {}))
                elif op in ("kick", "ban"):
                    target = str(args.get("account", ""))
                    if target == self.hub.owner or not target or target.startswith("bot:"):
                        raise HttpError(403)
                    profile = self.hub.app.storage.get("profiles", target)
                    if not profile:
                        raise HttpError(404)
                    if op == "ban":
                        self.bans[target] = profile.get("name") or target
                        self.hub.app.storage.put("server-lobby", "bans", self.bans)
                    else:
                        self.kicked[target] = time.monotonic() + 30
                    self.live(dict(op="kick", account=target))
                    self.hub.members.discard(target)
                    self.hub.pending.pop(target, None)
                    self.hub.seen.pop(target, None)
                    self.ready.discard(target)
                elif op == "unban":
                    self.bans.pop(str(args.get("account", "")), None)
                    self.hub.app.storage.put("server-lobby", "bans", self.bans)
                elif op == "balance":
                    if self.hub.match and self.hub.match.alive():
                        state = room_request(self.hub.match, dict(op="balance"))
                        self.teams.update({str(p["account"]): p["team"] for p in state["players"] if p.get("account")})
                    else:
                        roster = self.snapshot(account, owner)["players"]
                        for i, p in enumerate(roster):
                            self.teams[p["account"]] = TEAMS[1 + i % 2]
                else:
                    raise HttpError(400)
            return self.snapshot(account, owner)


def get(hub):
    with hub.lock:
        if not hasattr(hub, "server_lobby"):
            hub.server_lobby = ServerLobby(hub)
        return hub.server_lobby

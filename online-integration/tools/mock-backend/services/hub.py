"""LAN discovery and group transitions for one locally hosted BrainOut hub."""
import json
import secrets
import socket
import threading
import time
from pathlib import Path

from .lan_visit import Visit
from . import game
from .radio import Radio
from . import radio_media
from .common import HttpError
from .login import token_from

PORT = 39518
QUERY = b"BrainOut hub discovery/10"


class Hub:
    def __init__(self, app, name, key):
        self.app = app
        radio_media.clear_legacy_cache(app)
        self.secret = key
        self.name = name
        self.uid = secrets.token_hex(12)
        self.lock = threading.RLock()
        self.transition = threading.Lock()
        self.visits = {}
        self.seen = {}
        self.pending = {}
        self.owner = None
        self.match = None
        self.members = set()
        # accounts that left the running match for the hub ("home"): the hub
        # does not pull them back into it until they ask ("rejoin")
        self.away = set()
        self.zones = {}
        with open(Path(app.server_dir) / "maps-set.json", encoding="utf-8-sig") as f:
            data = json.load(f)
        self.maps = {s["map"]: s["mode"].split(",") for s in data["sets"]
                     if s["map"] in data["maps"]}
        with open(Path(app.server_dir) / "zombie-set.json", encoding="utf-8-sig") as f:
            for entry in json.load(f)["sets"]:
                self.maps.setdefault(entry["map"], []).append("zombie")
        self.maps["duel"] = ["duel"]
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("", PORT))
        threading.Thread(target=self.announce, daemon=True).start()

    def room(self, account):
        rid = getattr(self.app, "player_rooms", {}).get(account)
        return game._master(self.app).rooms.get(rid)

    def in_lobby(self, account):
        room = self.room(account)
        return room and room.game == "lobby" and self.seen.get(account, 0) > time.monotonic() - 12

    def announce(self):
        while True:
            try:
                data, addr = self.listener.recvfrom(65535)
                if data != QUERY:
                    continue
                info = self.info()
                if not info:
                    continue
                self.listener.sendto(json.dumps(info).encode(), addr)
            except (ConnectionResetError, ConnectionRefusedError):
                continue
            except OSError:
                self.app.log.exception("Hub discovery stopped")
                return

    def info(self):
        with self.lock:
            in_match = self.match and self.match.alive()
            if not in_match and not self.in_lobby(self.owner):
                return None
            return {"protocol": "brainout-hub-10", "id": self.uid, "name": self.name,
                    "match": bool(in_match),
                    "players": sum(t > time.monotonic() - 12 for t in self.seen.values()),
                    "port": self.app.hub_port, **self.server_info(in_match)}

    def server_info(self, running):
        from .server_lobby import get
        lobby = get(self)
        settings = lobby.settings
        current = dict(self.match.settings, **lobby.activity(self.match)) if running else {}
        return dict(name=settings["name"], host_name=self.name, capacity=self.match.capacity if running else settings["capacity"],
                    map=current.get("map", ""), mode=current.get("mode", ""),
                    preset=current.get("preset", ""))

    def dispatch(self, ctx, action):
        if action == "info" and ctx.method == "GET":
            info = self.info()
            if info is None:
                raise HttpError(404)
            return info
        account = str(token_from(ctx)["account"])
        # Local watchdog: never waits on the remote host, game, radio or Steam RPC.
        if action == "connection":
            if not secrets.compare_digest(ctx.headers.get("X-Hub-Key", ""), self.secret):
                raise HttpError(403)
            visit = self.visits.get(account)
            steam = visit.steam if visit else None
            return {"disconnected": bool(steam and steam.mode != "guest" and steam.error),
                    "reason": steam.error if steam else ""}
        if action.startswith("steam-"):
            if ctx.method != "POST" or not secrets.compare_digest(ctx.headers.get("X-Hub-Key", ""), self.secret):
                raise HttpError(403)
            if action == "steam-close" and account in self.visits:
                raise HttpError(409, {"error": "Сначала вернитесь в свой хаб."})
            from .steam_hub import dispatch
            return dispatch(self.app, action)
        # Media preparation always runs on the listener's own machine, including guests.
        if action in ("radio-resolve", "radio-media"):
            if ctx.headers.get("X-Hub-Key", "") != self.secret:
                raise HttpError(403)
            return radio_media.resolve(self.app, ctx.arg("url", required=True)) if action == "radio-resolve" else radio_media.media(self.app, ctx.arg("video", required=True), ctx.arg("position", 0))
        # Unsynced playback uses the home hub radio, never the visited host.
        if action == "radio-personal":
            if not secrets.compare_digest(ctx.headers.get("X-Hub-Key", ""), self.secret):
                raise HttpError(403)
            with self.lock:
                if not hasattr(self, "radio"):
                    self.radio = Radio(self.app.storage)
                radio = self.radio
                radio.snapshot(self.in_lobby)
                if ctx.method == "POST":
                    radio.command(account, True, ctx.args)
                elif ctx.method != "GET":
                    raise HttpError(405)
                return radio.snapshot(self.in_lobby)
        from .server_lobby import get as lobby_for
        lobby = lobby_for(self)
        if lobby.blocked(account) and account != self.owner:
            raise HttpError(403, {"error": "Вы исключены с этого сервера."})
        master = game._master(self.app)
        owner = secrets.compare_digest(ctx.headers.get("X-Hub-Key", ""), self.secret)
        if action in ("visit", "unvisit"):
            if not owner or ctx.method != "POST":
                raise HttpError(403)
            with self.transition:
                visit = self.visits.get(account)
                if action == "visit":
                    if visit:
                        raise HttpError(409)
                    steam = getattr(self.app, "steam_hub", None)
                    if steam and steam.mode == "host":
                        raise HttpError(409, {"error": "Сначала закройте свою Steam-комнату."})
                    try:
                        visit = Visit(self.app, account, ctx.arg("endpoint", required=True))
                        result = visit.enter()
                    except (ValueError, OSError, HttpError) as exc:
                        if visit:
                            visit.close()
                        raise HttpError(503, {"error": str(exc)}) from exc
                    self.visits[account] = visit
                    return result
                if visit:
                    try:
                        if not visit.steam or visit.steam.mode == "guest":
                            visit.sync()
                            visit.request("/hub/leave", {}, 2)
                    except (HttpError, ValueError, OSError):
                        pass  # Last local checkpoint survives an unavailable host.
                    self.visits.pop(account, None)
                    visit.close()
                lobby = master.find_or_create("lobby", {})
                return {"target": lobby.id}
        visit = self.visits.get(account) if owner else None
        if visit:
            if action not in ("state", "maps", "zone", "radio", "server"):
                raise HttpError(403)
            if action == "state" and visit.steam and visit.steam.mode == "idle" and visit.steam.error:
                return {"disconnected": True}
            try:
                result = visit.request("/hub/" + action, ctx.args if ctx.method == "POST" else None,
                                       90 if action == "zone" else 3)
                if action == "state" and time.monotonic() - visit.last_read > 3:
                    visit.sync()
                return result
            except OSError as exc:
                raise HttpError(503) from exc
        if action == "server":
            return lobby.command(account, owner, ctx.args if ctx.method == "POST" else {})
        with self.lock:
            if not hasattr(self, "radio"):
                self.radio = Radio(getattr(self.app, "storage", None))
            if owner:
                self.owner = account
            if action == "leave" and ctx.method == "POST" and not owner:
                self.members.discard(account)
                self.pending.pop(account, None)
                self.seen.pop(account, None)
                return {"ok": True}
            if action == "radio" and ctx.method == "POST":
                if not self.in_lobby(account):
                    raise HttpError(403)
                self.radio.snapshot(self.in_lobby)
                return self.radio.command(account, owner, ctx.args)
            if action == "maps":
                return {"maps": self.maps}
            if action == "state":
                self.seen[account] = time.monotonic()
                room = self.room(account)
                if self.match and not self.match.alive():
                    self.members.clear()
                    self.away.clear()
                    self.pending = {a: t for a, t in self.pending.items() if t != self.match.id}
                    self.match = None
                if self.match and room and room.game == "lobby" and account not in self.zones \
                        and account not in self.away:
                    active = sum(a == self.owner or self.seen.get(a, 0) > time.monotonic() - 12 for a in self.members)
                    if account in self.members or active < self.match.capacity:
                        self.members.add(account)
                        self.pending[account] = self.match.id
                target = self.pending.get(account)
                if room and room.id == target:
                    self.pending.pop(account, None)
                    target = None
                return {"target": target or "", "room": room.game if room else "",
                        "match": bool(self.match and account in self.members),
                        "running": bool(self.match), "away": account in self.away,
                        "radio": self.radio.snapshot(self.in_lobby)}
        if action not in ("match", "return", "zone", "home", "rejoin") or ctx.method != "POST":
            raise HttpError(404)
        with self.transition:
            with self.lock:
                current = self.room(account)
                if not current:
                    raise HttpError(409)
                if action == "match":
                    options = dict(lobby.settings)
                    map_id, mode = ctx.arg("map", options["map"]), ctx.arg("mode", options["mode"])
                    if not owner or current.game != "lobby" or self.match:
                        raise HttpError(403)
                    participants = {a for a in self.seen if self.in_lobby(a)} | {account}
                    choices = [(m, g) for m, modes in self.maps.items() for g in modes
                               if (not map_id or m == map_id) and (not mode or mode == g)
                               and (g != "duel" or len(participants) <= 2 and not options["preset"])]
                    if not choices:
                        raise HttpError(409, {"error": "Для дуэли в хабе должно быть не больше двух игроков."} if mode == "duel" else {"error":"Нет подходящей карты."})
                    map_id, mode = secrets.choice(choices)
                    if len(participants) > options["capacity"]:
                        raise HttpError(409, {"error": "В лобби больше игроков, чем разрешено настройками."})
                if action == "zone" and (current.game != "lobby" or account in self.members):
                    raise HttpError(409)
                if action == "rejoin":
                    # back into the running match: the next state poll pulls the player in
                    if not self.match or not self.match.alive():
                        raise HttpError(409, {"error": "Матч уже закончился."})
                    self.away.discard(account)
                    return {"ok": True}
            if action == "match":
                with master.lock:
                    kind = mode if mode in ("duel", "zombie") else "main"
                    room = master._spawn(kind, {"map": map_id, "mode": mode, "keep-mode": True,
                                         "preset": options["preset"], "bots": 0 if mode == "duel" else options["bots"],
                                         "lobby": dict(teams=lobby.teams, bots=0 if mode == "duel" else options["bots"], autobalance=options["autobalance"],
                                                       team_switch=options["team_switch"])},
                                         capacity=2 if mode == "duel" else options["capacity"])
                try:
                    master._wait_ready(room)
                except Exception:
                    if room.alive():
                        room.proc.terminate()
                    raise
                with self.lock:
                    self.match = room
                    self.away.clear()
                    self.members = participants
                    for a in participants:
                        self.pending[a] = room.id
            elif action == "zone":
                with master.lock:
                    room = self.zones.get(account)
                    if not room or not room.alive():
                        room = master._spawn("freeplay", {})
                        self.zones[account] = room
                master._wait_ready(room)
                with self.lock:
                    self.pending[account] = room.id
            else:
                lobby = master.find_or_create("lobby", {})
                with self.lock:
                    if action == "return" and owner and self.match:
                        # "end the match for everyone": the whole group goes to the hub
                        old = self.match
                        for a in self.members:
                            self.pending[a] = lobby.id
                        self.members.clear()
                        self.away.clear()
                        self.match = None
                        self.retire(old)
                    else:
                        # "home" (or a guest's return): only this player leaves, the match goes on
                        self.members.discard(account)
                        if self.match and current.id == self.match.id:
                            self.away.add(account)
                    self.pending[account] = lobby.id
                    zone = self.zones.pop(account, None)
                    if zone:
                        self.retire(zone)
        return {"ok": True}

    def retire(self, room):
        def stop():
            if room.alive():
                room.proc.terminate()
        timer = threading.Timer(15, stop)
        timer.daemon = True
        timer.start()


def handle(ctx, rest):
    if not hasattr(ctx.app, "hub") or len(rest) != 1:
        raise HttpError(404)
    return ctx.app.hub.dispatch(ctx, rest[0])

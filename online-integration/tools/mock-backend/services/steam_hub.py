"""Steam room lifecycle and local transport, owned by a single worker thread."""
import atexit
from concurrent.futures import Future
from pathlib import Path
import queue
import secrets
import threading
import time

from .common import HttpError
from .steam_api import Steam, SteamError, Identity, C
from .steam_process import ProcessSteam
from .steam_mux import Mux
from .steam_gateway import Gateways


class SteamHub:
    def __init__(self, app, factory=ProcessSteam, dll=None):
        self.app = app
        self.factory = factory
        packaged = Path(__file__).resolve().parents[2] / "python" / "steam_api64.dll"
        self.dll = dll or (packaged if packaged.exists() else Path(__file__).with_name("steam_api64.dll"))
        self.commands = queue.Queue(maxsize=32)
        self.ready = threading.Event()
        self.stop_event = threading.Event()
        self.thread = None
        self.start_lock = threading.Lock()
        self.steam = None
        self.mux = None
        self.gateways = None
        self.mode = "idle"
        self.peer = 0
        self.error = ""
        self.next_members = self.next_metadata = 0
        self.ping_pending = {}
        self.pings = {}
        self.probe_replies = {}
        self.excluded_peers = set()
        self.closing_peers = set()
        atexit.register(self.close)

    def call(self, operation, *args, timeout=30):
        with self.start_lock:
            if self.stop_event.is_set():
                raise OSError("Steam-соединение остановлено.")
            if self.thread is None or not self.thread.is_alive():
                self.ready.clear()
                self.error = ""
                self.thread = threading.Thread(target=self.run, name="Steam network", daemon=True)
                self.thread.start()
        if not self.ready.wait(12):
            raise OSError("Steam долго запускается. Попробуйте ещё раз.")
        if not self.thread.is_alive() or (self.steam is None and self.error):
            raise OSError(self.error or "Steam-соединение остановлено.")
        future = Future()
        self.commands.put((operation, args, future), timeout=1)
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            raise OSError("Steam не ответил вовремя.")

    def run(self):
        try:
            self.steam = self.factory(self.dll)
            self.steam.on_wait = self.network_tick
            self.ready.set()
            while not self.stop_event.is_set():
                if self.steam:
                    self.steam.pump()
                try:
                    self.network_tick()
                except Exception as exc:
                    self.app.log.exception("Steam transport stopped")
                    self.error = str(exc)
                    self.reset()
                try:
                    operation, args, future = self.commands.get_nowait()
                except queue.Empty:
                    self.stop_event.wait(.005)
                    continue
                if not future.set_running_or_notify_cancel():
                    continue
                try:
                    if self.steam is None and operation in ("browse", "publish", "join"):
                        self.steam = self.factory(self.dll)
                        self.steam.on_wait = self.network_tick
                    future.set_result(getattr(self, "command_" + operation)(*args))
                except Exception as exc:
                    future.set_exception(OSError(str(exc)))
        except Exception as exc:
            self.error = str(exc)
            self.app.log.exception("Steam initialization failed")
        finally:
            self.ready.set()
            if self.steam:
                self.reset()
                self.steam.close()
                self.steam = None
            while not self.commands.empty():
                _, _, future = self.commands.get_nowait()
                if not future.done():
                    future.set_exception(OSError(self.error or "Steam остановлен."))

    def network_tick(self):
        if not self.steam:
            return
        now = time.monotonic()
        s = self.steam
        for peer, data, reliable in s.receive():
            if self.mux and data == b"BRDXSTOP" + self.mux.session and self.mode == "guest" and peer == self.peer:
                try: s.send(peer,b"BRDXACK!" + self.mux.session,True)
                except OSError: pass
                raise OSError("Хозяин закрыл сервер.")
            if self.mux and data == b"BRDXACK!" + self.mux.session and self.mode == "host":
                self.closing_peers.discard(peer)
                continue
            if data == b"BRDXKICK" and self.mode == "guest" and peer == self.peer:
                raise OSError("Хозяин исключил вас с сервера.")
            if len(data) == 17 and data[:8] == b"BRDXPING":
                if data[8:9] == b"?" and self.mode == "host":
                    # Public discovery probes can only elicit a tiny response.
                    if now - self.probe_replies.get(peer, 0) > 1:
                        if len(self.probe_replies) > 256: self.probe_replies.clear()
                        self.probe_replies[peer] = now
                        s.send(peer, data[:8] + b"!" + data[9:], False)
                elif data[8:9] == b"!":
                    pending = self.ping_pending.get(peer)
                    if pending and pending[0] == data[9:]:
                        self.pings[peer] = (max(1, round((now - pending[1]) * 1000)), now)
                        self.ping_pending.pop(peer, None)
                continue
            if self.mux:
                if peer not in self.mux.allowed and self.mode == "host" and peer in s.members() and not self.peer_blocked(peer):
                    self.mux.allowed.add(peer)
                self.mux.receive(peer, data, reliable)
        if not self.mux:
            return
        if now >= self.next_members:
            self.next_members = now + .25
            members = s.members()
            if self.mode == "guest" and (self.peer not in members or s.owner(s.mm, s.lobby) != self.peer):
                raise OSError("Хозяин закрыл Steam-комнату.")
            if self.mode == "host":
                blocked = {p for p in members - {s.me} if self.peer_blocked(p)}
                for peer in blocked - self.excluded_peers:
                    try: s.send(peer, b"BRDXKICK", True)
                    except OSError: pass
                self.excluded_peers = blocked
                self.mux.allowed = members - {s.me} - blocked
            else:
                self.mux.allowed = {self.peer}
            for peer in s.failed_peers:
                if self.mode == "guest" and peer == self.peer:
                    raise OSError("Steam потерял соединение с хозяином.")
                for stream in list(self.mux.streams.values()):
                    if stream.peer == peer:
                        self.mux.drop(stream)
            s.failed_peers.clear()
        self.mux.poll()
        if self.mode == "host" and now >= self.next_metadata:
            self.next_metadata = now + 3
            info = self.app.hub.info()
            if not info:
                raise OSError("Домашний хаб больше не доступен.")
            metadata = dict(players=str(info["players"]), state="match" if info["match"] else "hub",
                            name=info.get("name", self.app.hub.name), host_name=info.get("host_name", self.app.hub.name),
                            capacity=str(info.get("capacity", 16)), map=info.get("map", ""),
                            mode=info.get("mode", ""), preset=info.get("preset", ""))
            for key, value in metadata.items():
                key = key.encode()
                s.set_data(s.mm, s.lobby, key, value.encode())
            s.capacity(int(info.get("capacity", 16)))

    def peer_blocked(self, peer):
        from .server_lobby import get
        record = self.app.storage.get("credentials", "anonymous:steam:" + str(peer)) or {}
        return bool(record.get("account") and get(self.app.hub).blocked(str(record["account"])))

    def resolve(self, peer, port, udp):
        if port == 0 and not udp:
            return self.gateways.port(peer)
        master = getattr(self.app, "game_master", None)
        if not master:
            return None
        with master.lock:
            for room in master.rooms.values():
                if not room.alive():
                    continue
                tcp, datagram, http = room.ports
                if udp and port == datagram or not udp and port == tcp:
                    return port
                if not udp and port == http:
                    return self.gateways.port(peer, http)
        return None

    def command_state(self):
        return {"mode": self.mode, "lobby": str(self.steam.lobby) if self.steam and self.steam.lobby else "",
                "connected": self.steam is not None,
                "error": self.error, "stats": dict(self.mux.stats) if self.mux else {}}

    def command_browse(self):
        rooms = []
        peers = []
        for room in self.steam.list_rooms():
            lobby = int(room["code"])
            peer = self.steam.owner(self.steam.mm, lobby)
            if peer == self.steam.me or not peer:
                continue
            for key in ("players", "state", "host_name", "capacity", "map", "mode", "preset"):
                room[key] = (self.steam.get_data(self.steam.mm, lobby, key.encode()) or b"").decode("utf8", "replace")
            ping = self.pings.get(peer)
            room["ping"] = ping[0] if ping and time.monotonic() - ping[1] < 30 else -1
            peers.append(peer)
            rooms.append(room)
        self.steam.probes(peers, self.mode == "host")
        for peer in peers:
            if peer not in self.ping_pending or time.monotonic() - self.ping_pending[peer][1] > 4:
                nonce = secrets.token_bytes(8)
                self.ping_pending[peer] = nonce, time.monotonic()
                try: self.steam.send(peer, b"BRDXPING?" + nonce, False)
                except OSError: pass
        self.ping_pending = {p: v for p, v in self.ping_pending.items() if p in peers}
        self.pings = {p: v for p, v in self.pings.items() if p in peers}
        return dict(self.command_state(), rooms=rooms)

    def command_publish(self):
        if self.mode == "host":
            return self.command_state()
        if self.mode == "guest" or self.app.hub.visits:
            raise OSError("Сначала вернитесь в свой хаб.")
        if not self.app.hub.info():
            raise OSError("Сначала войдите в свой хаб.")
        self.reset()
        try:
            session = secrets.token_bytes(16)
            self.steam.create_room(session.hex(), self.app.hub.name + " — Redux")
            self.gateways = Gateways(self.app)
            self.mux = Mux(self.steam.send, session, host=True, resolve=self.resolve)
            self.mode = "host"
            self.steam.probes([], True)
            self.error = ""
            self.next_members = self.next_metadata = 0
            return self.command_state()
        except Exception:
            self.reset()
            raise

    def command_join(self, lobby):
        if self.mode == "host":
            raise OSError("Сначала закройте свою Steam-комнату.")
        if not str(lobby).isdigit() or not 0 < int(lobby) < 2**64:
            raise OSError("Неверный код Steam-комнаты.")
        self.reset()
        try:
            peer, token = self.steam.join_room(lobby)
            session = bytes.fromhex(token)
            if len(session) != 16:
                raise OSError("Несовместимая комната.")
            self.peer = peer
            self.mux = Mux(self.steam.send, session)
            self.mux.allowed = {peer}
            port = self.mux.listen(peer, 0)
            self.mode = "guest"
            self.error = ""
            self.next_members = 0
            return {"endpoint": "127.0.0.1:%s" % port, "identity": "steam:%s" % peer}
        except Exception:
            self.reset()
            raise

    def command_map(self, ports):
        if self.mode != "guest" or not self.mux:
            raise OSError(self.error or "Steam-соединение закрыто.")
        if len(ports) != 3 or any(not isinstance(p, int) or not 1 <= p <= 65535 for p in ports):
            raise OSError("Некорректные порты комнаты.")
        return [self.mux.listen(self.peer, p, udp=i == 1) for i, p in enumerate(ports)]

    def command_leave(self):
        try:
            if self.mode == "host" and self.mux and self.steam:
                self.closing_peers = self.steam.members() - {self.steam.me}
                for peer in self.closing_peers:
                    try: self.steam.send(peer,b"BRDXSTOP" + self.mux.session,True)
                    except OSError: pass
                deadline=time.monotonic()+.5
                while self.closing_peers and time.monotonic()<deadline:
                    self.steam.pump()
                    self.network_tick()
                    time.sleep(.005)
        except OSError:
            pass  # Closing remains possible when the host or Steam just disappeared.
        self.reset()
        if self.steam:
            self.steam.close()
            self.steam = None
        self.error = ""
        return self.command_state()

    def reset(self):
        self.mode, self.peer = "idle", 0
        self.ping_pending.clear()
        self.excluded_peers.clear()
        self.closing_peers.clear()
        self.pings.clear()
        if self.steam:
            try: self.steam.probes([], False)
            except OSError: pass
        if self.mux:
            self.mux.close()
            self.mux = None
        if self.gateways:
            self.gateways.close()
            self.gateways = None
        if self.steam and self.steam.lobby:
            for peer in self.steam.members() - {self.steam.me}:
                who = Identity.steam(peer)
                self.steam.close_peer(self.steam.net, C.byref(who))
            self.steam.leave(self.steam.mm, self.steam.lobby)
            self.steam.lobby = 0
        self.mode, self.peer = "idle", 0

    def close(self):
        self.stop_event.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(4)


def get(app):
    with app.lock:
        if not hasattr(app, "steam_hub"):
            app.steam_hub = SteamHub(app)
        return app.steam_hub


def dispatch(app, action):
    operations = {"steam-state": "state", "steam-browse": "browse",
                  "steam-publish": "publish", "steam-close": "leave"}
    try:
        return get(app).call(operations[action])
    except (OSError, KeyError) as exc:
        raise HttpError(503, {"error": str(exc)}) from exc

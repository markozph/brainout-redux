"""Windows x64 Steam Lobbies + modern NetworkingMessages, no game backend.

All calls run on the owning thread. The DLL comes from this project's bundled
steamworks4j distribution. This module does not emulate Steam or grant licenses.
"""
import ctypes as C
import os
import struct
import time
from pathlib import Path

APP_ID = 578310
PROTOCOL = b"brainout-redux-steam-game-2"
CHANNEL = 57832
U64, U32, I32, PTR = C.c_uint64, C.c_uint32, C.c_int32, C.c_void_p


class Identity(C.Structure):
    _pack_ = 1
    _fields_ = [("kind", I32), ("size", I32), ("data", C.c_ubyte * 128)]

    @classmethod
    def steam(cls, value):
        obj = cls()
        obj.kind, obj.size = 16, 8
        obj.data[:8] = struct.pack("<Q", value)
        return obj

    def steam_id(self):
        return struct.unpack("<Q", bytes(self.data[:8]))[0] if self.kind == 16 else 0


class Message(C.Structure):
    _fields_ = [("data", PTR), ("size", I32), ("connection", U32),
                ("peer", Identity), ("connection_user", C.c_int64),
                ("received", C.c_int64), ("number", C.c_int64),
                ("free_data", PTR), ("release", PTR), ("channel", I32),
                ("flags", I32)]


class Callback(C.Structure):
    _fields_ = [("user", I32), ("kind", I32), ("data", PTR), ("size", I32)]


class LobbyCreated(C.Structure):
    _fields_ = [("result", I32), ("lobby", U64)]


class LobbyEnter(C.Structure):
    _fields_ = [("lobby", U64), ("permissions", U32),
                ("locked", C.c_bool), ("response", U32)]


class LobbyList(C.Structure):
    _fields_ = [("count", U32)]


class SteamError(RuntimeError):
    pass


class Steam:
    def __init__(self, dll):
        if os.name != "nt" or C.sizeof(PTR) != 8:
            raise SteamError("Нужны Windows и 64-битный Python из пакета.")
        os.environ["SteamAppId"] = str(APP_ID)
        os.environ["SteamGameId"] = str(APP_ID)
        self.dll = C.CDLL(str(Path(dll).resolve()))
        self.lobby = 0
        self.initialized = False
        self.failures = []
        self.failed_peers = []
        self.allowed = set()
        self.allow_probes = False
        self.probe_window = 0
        self.probe_count = 0
        self._bind()
        if not self.init():
            raise SteamError("Steam не инициализировался. Откройте Steam на своём аккаунте; BRAIN / OUT должна быть в библиотеке.")
        self.initialized = True
        try:
            self.apps = self.get_apps()
            if not self.subscribed(self.apps, APP_ID):
                raise SteamError("На этом Steam-аккаунте нет доступа к BRAIN / OUT.")
            self.utils, self.mm, self.net = self.get_utils(), self.get_mm(), self.get_net()
            if not all((self.utils, self.mm, self.net)):
                raise SteamError("Steam не предоставил нужные интерфейсы.")
            self.me = self.get_id(self.get_user())
            if not self.me:
                raise SteamError("Нет SteamID: войдите в Steam.")
            self.manual_init()
            self.pipe = self.get_pipe()
            self.relay_init(self.get_net_utils())
        except BaseException:
            self.close()
            raise

    def fn(self, name, result, *args):
        f = getattr(self.dll, name)
        f.restype, f.argtypes = result, list(args)
        return f

    def _bind(self):
        f = self.fn
        self.init = f("SteamAPI_Init", C.c_bool)
        self.shutdown = f("SteamAPI_Shutdown", None)
        self.get_apps = f("SteamAPI_SteamApps_v008", PTR)
        self.subscribed = f("SteamAPI_ISteamApps_BIsSubscribedApp", C.c_bool, PTR, U32)
        self.get_utils = f("SteamAPI_SteamUtils_v010", PTR)
        self.get_user = f("SteamAPI_SteamUser_v021", PTR)
        self.get_id = f("SteamAPI_ISteamUser_GetSteamID", U64, PTR)
        self.get_mm = f("SteamAPI_SteamMatchmaking_v009", PTR)
        self.get_net = f("SteamAPI_SteamNetworkingMessages_SteamAPI_v002", PTR)
        self.get_net_utils = f("SteamAPI_SteamNetworkingUtils_SteamAPI_v004", PTR)
        self.relay_init = f("SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess", None, PTR)
        self.manual_init = f("SteamAPI_ManualDispatch_Init", None)
        self.get_pipe = f("SteamAPI_GetHSteamPipe", I32)
        self.run_frame = f("SteamAPI_ManualDispatch_RunFrame", None, I32)
        self.next_callback = f("SteamAPI_ManualDispatch_GetNextCallback", C.c_bool, I32, C.POINTER(Callback))
        self.free_callback = f("SteamAPI_ManualDispatch_FreeLastCallback", None, I32)
        self.complete = f("SteamAPI_ISteamUtils_IsAPICallCompleted", C.c_bool, PTR, U64, C.POINTER(C.c_bool))
        self.result = f("SteamAPI_ISteamUtils_GetAPICallResult", C.c_bool, PTR, U64, PTR, I32, I32, C.POINTER(C.c_bool))
        self.create = f("SteamAPI_ISteamMatchmaking_CreateLobby", U64, PTR, I32, I32)
        self.member_limit = f("SteamAPI_ISteamMatchmaking_SetLobbyMemberLimit", C.c_bool, PTR, U64, I32)
        self.join = f("SteamAPI_ISteamMatchmaking_JoinLobby", U64, PTR, U64)
        self.leave = f("SteamAPI_ISteamMatchmaking_LeaveLobby", None, PTR, U64)
        self.set_data = f("SteamAPI_ISteamMatchmaking_SetLobbyData", C.c_bool, PTR, U64, C.c_char_p, C.c_char_p)
        self.get_data = f("SteamAPI_ISteamMatchmaking_GetLobbyData", C.c_char_p, PTR, U64, C.c_char_p)
        self.owner = f("SteamAPI_ISteamMatchmaking_GetLobbyOwner", U64, PTR, U64)
        self.member_count = f("SteamAPI_ISteamMatchmaking_GetNumLobbyMembers", I32, PTR, U64)
        self.member = f("SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex", U64, PTR, U64, I32)
        self.filter = f("SteamAPI_ISteamMatchmaking_AddRequestLobbyListStringFilter", None, PTR, C.c_char_p, C.c_char_p, I32)
        self.distance = f("SteamAPI_ISteamMatchmaking_AddRequestLobbyListDistanceFilter", None, PTR, I32)
        self.list_call = f("SteamAPI_ISteamMatchmaking_RequestLobbyList", U64, PTR)
        self.by_index = f("SteamAPI_ISteamMatchmaking_GetLobbyByIndex", U64, PTR, I32)
        self.send_native = f("SteamAPI_ISteamNetworkingMessages_SendMessageToUser", I32, PTR, C.POINTER(Identity), PTR, U32, I32, I32)
        self.recv_native = f("SteamAPI_ISteamNetworkingMessages_ReceiveMessagesOnChannel", I32, PTR, I32, C.POINTER(PTR), I32)
        self.accept = f("SteamAPI_ISteamNetworkingMessages_AcceptSessionWithUser", C.c_bool, PTR, C.POINTER(Identity))
        self.close_peer = f("SteamAPI_ISteamNetworkingMessages_CloseSessionWithUser", C.c_bool, PTR, C.POINTER(Identity))

    def members(self):
        if not self.lobby:
            return set()
        return {self.member(self.mm, self.lobby, i)
                for i in range(min(32, self.member_count(self.mm, self.lobby)))}

    def pump(self):
        self.run_frame(self.pipe)
        cb = Callback()
        while self.next_callback(self.pipe, C.byref(cb)):
            try:
                if cb.kind == 1251 and cb.size >= C.sizeof(Identity):
                    who = Identity.from_buffer_copy(C.string_at(cb.data, C.sizeof(Identity)))
                    now = time.monotonic()
                    if now - self.probe_window > 10:
                        self.probe_window, self.probe_count = now, 0
                    public_probe = self.allow_probes and self.probe_count < 64
                    if who.steam_id() in self.members() or who.steam_id() in self.allowed or public_probe:
                        if public_probe: self.probe_count += 1
                        self.accept(self.net, C.byref(who))
                    else:
                        self.close_peer(self.net, C.byref(who))
                elif cb.kind == 1252:
                    # Do not log the raw struct: it can include IP addresses.
                    self.failures.append("steam_session_failed")
                    if cb.size >= C.sizeof(Identity):
                        self.failed_peers.append(Identity.from_buffer_copy(C.string_at(cb.data, C.sizeof(Identity))).steam_id())
            finally:
                self.free_callback(self.pipe)

    def wait(self, call, kind, cls, timeout=20):
        if not call:
            raise SteamError("Steam отклонил запрос.")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.pump()
            failed = C.c_bool()
            if self.complete(self.utils, call, C.byref(failed)):
                obj = cls()
                if failed.value or not self.result(self.utils, call, C.byref(obj), C.sizeof(obj), kind, C.byref(failed)) or failed.value:
                    raise SteamError("Запрос к Steam завершился ошибкой.")
                return obj
            if getattr(self, "on_wait", None):
                self.on_wait()
            time.sleep(.005)
        raise SteamError("Steam не ответил вовремя. Проверьте соединение со Steam.")

    def create_room(self, session, name="Steam test", public=True, capacity=16):
        if self.lobby:
            raise SteamError("Комната уже открыта.")
        r = self.wait(self.create(self.mm, 2 if public else 0, capacity), 513, LobbyCreated)
        if r.result != 1:
            raise SteamError("Steam не создал комнату: код %d" % r.result)
        self.lobby = r.lobby
        for key, value in ((b"redux_protocol", PROTOCOL), (b"session", session.encode()),
                           (b"name", name.encode()[:100]), (b"host", str(self.me).encode())):
            if not self.set_data(self.mm, self.lobby, key, value):
                raise SteamError("Не удалось записать настройки комнаты.")
        return self.lobby

    def probes(self, peers, hosting):
        self.allowed = set(peers[:50])
        self.allow_probes = bool(hosting)

    def capacity(self, limit):
        if not self.member_limit(self.mm, self.lobby, limit):
            raise SteamError("Steam не принял лимит игроков.")

    def join_room(self, lobby):
        r = self.wait(self.join(self.mm, int(lobby)), 504, LobbyEnter)
        if r.response != 1:
            raise SteamError("Не удалось войти в комнату: код %d" % r.response)
        self.lobby = r.lobby
        if self.get_data(self.mm, self.lobby, b"redux_protocol") != PROTOCOL:
            raise SteamError("Версия Steam-соединения этой комнаты несовместима.")
        original = self.get_data(self.mm, self.lobby, b"host")
        owner = self.owner(self.mm, self.lobby)
        if original != str(owner).encode() or owner == self.me:
            raise SteamError("Хозяин вышел или используется тот же аккаунт Steam.")
        return owner, (self.get_data(self.mm, self.lobby, b"session") or b"").decode()

    def list_rooms(self):
        self.filter(self.mm, b"redux_protocol", PROTOCOL, 0)
        self.distance(self.mm, 3)
        r = self.wait(self.list_call(self.mm), 510, LobbyList)
        return [{"code": str(self.by_index(self.mm, i)),
                 "name": (self.get_data(self.mm, self.by_index(self.mm, i), b"name") or b"").decode("utf8", "replace")}
                for i in range(min(50, r.count))]

    def send(self, peer, data, reliable=True):
        if len(data) > 128 * 1024:
            raise ValueError("packet too large")
        identity = Identity.steam(peer)
        buffer = C.create_string_buffer(data)
        # ReliableNoNagle=8|1; UnreliableNoNagle=1. Never silently enable
        # AutoRestartBrokenSession: failures must be visible to the caller.
        result = self.send_native(self.net, C.byref(identity), buffer, len(data), 9 if reliable else 1, CHANNEL)
        if result != 1:
            error = SteamError("Steam SendMessageToUser: код %d" % result)
            error.result = result
            raise error

    def receive(self):
        pointers = (PTR * 64)()
        count = self.recv_native(self.net, CHANNEL, pointers, len(pointers))
        if count < 0:
            raise SteamError("Ошибка приёма Steam.")
        for i in range(count):
            message = C.cast(pointers[i], C.POINTER(Message)).contents
            try:
                if 0 <= message.size <= 128 * 1024:
                    yield message.peer.steam_id(), C.string_at(message.data, message.size), bool(message.flags & 8)
            finally:
                C.CFUNCTYPE(None, PTR)(message.release)(pointers[i])

    def close(self):
        if self.initialized:
            if self.lobby:
                for peer in self.members() - {self.me}:
                    who = Identity.steam(peer)
                    self.close_peer(self.net, C.byref(who))
                self.leave(self.mm, self.lobby)
                self.lobby = 0
            self.shutdown()
            self.initialized = False

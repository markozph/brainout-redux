"""Deterministic in-process Steam substitute for integration tests only.
Never packaged with the game. Production always uses the real Steam API.
"""
import queue
import threading


class World:
    def __init__(self):
        self.lock = threading.RLock()
        self.rooms = {}
        self.peers = {}
        self.next_room = 100

    def factory(self, identity):
        return lambda dll: FakeSteam(self, identity)


class FakeSteam:
    def __init__(self, world, identity):
        self.world, self.me = world, identity
        self.lobby = 0
        self.closed = False
        self.mm = self.net = 0
        self.failures, self.failed_peers = [], []
        self.mail = queue.Queue()
        with world.lock:
            world.peers[identity] = self

    def pump(self):
        pass

    def probes(self, peers, hosting):
        pass

    def capacity(self, limit):
        pass

    def create_room(self, session, name, **kwargs):
        with self.world.lock:
            self.lobby = self.world.next_room
            self.world.next_room += 1
            self.world.rooms[self.lobby] = {"owner": self.me, "members": {self.me},
                                           "data": {b"session": session.encode(), b"name": name.encode()}}
            return self.lobby

    def join_room(self, room):
        with self.world.lock:
            r = self.world.rooms[int(room)]
            r["members"].add(self.me)
            self.lobby = int(room)
            return r["owner"], r["data"][b"session"].decode()

    def list_rooms(self):
        with self.world.lock:
            return [{"code": str(k), "name": v["data"][b"name"].decode()} for k, v in self.world.rooms.items()]

    def members(self):
        with self.world.lock:
            return set(self.world.rooms.get(self.lobby, {}).get("members", []))

    def owner(self, mm, lobby):
        with self.world.lock:
            return self.world.rooms.get(lobby, {}).get("owner", 0)

    def set_data(self, mm, lobby, key, value):
        with self.world.lock:
            self.world.rooms[lobby]["data"][key] = value
        return True

    def get_data(self, mm, lobby, key):
        with self.world.lock:
            return self.world.rooms[lobby]["data"].get(key, b"")

    def send(self, peer, data, reliable=True):
        self.world.peers[peer].mail.put((self.me, data, reliable))

    def receive(self):
        for _ in range(64):
            try:
                yield self.mail.get_nowait()
            except queue.Empty:
                return

    def close_peer(self, *_):
        pass

    def leave(self, mm, lobby):
        with self.world.lock:
            room = self.world.rooms.get(lobby)
            if room:
                room["members"].discard(self.me)
                if room["owner"] == self.me:
                    del self.world.rooms[lobby]
        self.lobby = 0

    def close(self):
        self.leave(0, self.lobby)
        self.closed = True

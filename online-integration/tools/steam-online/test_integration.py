import json
import logging
from pathlib import Path
import queue
import socket
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mock-backend"))
from services.steam_mux import Mux, HEADER, MAGIC, OPEN
from services.steam_gateway import control
from services.steam_hub import SteamHub
from services.common import Storage, HttpError
from fake_steam import World


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        while True:
            data = self.request.recv(4096)
            if not data:
                self.request.sendall(b"FINISHED")
                return
            self.request.sendall(data)


class UdpEcho(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        sock.sendto(data, self.client_address)


class MuxTests(unittest.TestCase):
    def setUp(self):
        self.tcp = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo)
        self.tcp.daemon_threads = True
        self.udp = socketserver.ThreadingUDPServer(("127.0.0.1", 0), UdpEcho)
        self.udp.daemon_threads = True
        for server in (self.tcp, self.udp):
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.qh, self.qg = queue.Queue(), queue.Queue()
        def resolver(peer, port, udp):
            server = self.udp if udp else self.tcp
            return port if port == server.server_address[1] else None
        self.host = Mux(lambda p, d, r: self.qg.put((1, d, r)), b"s"*16, True, resolver)
        self.guest = Mux(lambda p, d, r: self.qh.put((2, d, r)), b"s"*16)
        self.host.allowed = {2}
        self.guest.allowed = {1}
        self.stop = threading.Event()
        self.errors = []
        self.thread = None

    def start(self):
        def worker():
            try:
                while not self.stop.is_set():
                    for m, q in ((self.host, self.qh), (self.guest, self.qg)):
                        for _ in range(64):
                            try:
                                m.receive(*q.get_nowait())
                            except queue.Empty:
                                break
                        m.poll()
                    time.sleep(.001)
            except BaseException as exc:
                self.errors.append(exc)
        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.stop.set()
        if self.thread:
            self.thread.join(3)
        self.host.close()
        self.guest.close()
        for server in (self.tcp, self.udp):
            server.shutdown()
            server.server_close()
        self.assertEqual(self.errors, [])

    def test_large_tcp_half_close_and_backpressure(self):
        port = self.guest.listen(1, self.tcp.server_address[1])
        self.start()
        payload = bytes(range(256))*8192
        with socket.create_connection(("127.0.0.1", port), timeout=15) as sock:
            result = bytearray()
            def read():
                while True:
                    data = sock.recv(16384)
                    if not data:
                        break
                    result.extend(data)
            reader = threading.Thread(target=read)
            reader.start()
            sock.sendall(payload)
            sock.shutdown(socket.SHUT_WR)
            reader.join(20)
            self.assertFalse(reader.is_alive())
            self.assertEqual(result, payload+b"FINISHED")
        self.assertLess(self.host.queued, 4*1024*1024)

    def test_udp_multiple_local_clients(self):
        port = self.guest.listen(1, self.udp.server_address[1], True)
        self.start()
        for message in (b"registration-a", b"registration-b", b"x"*5000):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(4)
                sock.sendto(message, ("127.0.0.1", port))
                self.assertEqual(sock.recv(65535), message)

    def test_guest_udp_burst_does_not_wait_one_tick_per_packet(self):
        from services.steam_mux import DATAGRAM
        port = self.guest.listen(1, self.udp.server_address[1], True)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(b'register', ('127.0.0.1', port))
            self.guest.poll()
            stream = next(iter(self.guest.streams.values()))
            stream.ready = True
            while not self.qh.empty(): self.qh.get_nowait()
            for n in range(32): sock.sendto(bytes([n]), ('127.0.0.1', port))
            self.guest.poll()
            frames = []
            while not self.qh.empty():
                _, data, _ = self.qh.get_nowait()
                if HEADER.unpack_from(data)[2] == DATAGRAM: frames.append(data[HEADER.size:])
            self.assertEqual(frames, [bytes([n]) for n in range(32)])

    def test_host_udp_burst_does_not_wait_one_tick_per_packet(self):
        from services.steam_mux import DATAGRAM, OPEN_UDP
        self.host.receive(2, HEADER.pack(MAGIC, b's'*16, OPEN_UDP, 1, self.udp.server_address[1]), True)
        stream = self.host.streams[2, 1]
        for n in range(32): self.udp.socket.sendto(bytes([n]), stream.sock.getsockname())
        self.host.poll()
        frames = []
        while not self.qg.empty():
            _, data, _ = self.qg.get_nowait()
            if HEADER.unpack_from(data)[2] == DATAGRAM: frames.append(data[HEADER.size:])
        self.assertEqual(frames, [bytes([n]) for n in range(32)])

    def test_arbitrary_port_and_unknown_peer_rejected(self):
        self.host.receive(99, HEADER.pack(MAGIC, b"s"*16, OPEN, 1, 22), True)
        self.assertEqual(len(self.host.streams), 0)
        self.host.receive(2, HEADER.pack(MAGIC, b"s"*16, OPEN, 1, 22), True)
        self.assertEqual(len(self.host.streams), 0)
        self.assertEqual(self.host.stats["rejected"], 1)

    def test_udp_listener_survives_closed_java_port(self):
        from services.steam_mux import DATAGRAM
        port = self.guest.listen(1, self.udp.server_address[1], True)
        self.start()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(4)
            sock.sendto(b"old", ("127.0.0.1", port))
            self.assertEqual(sock.recv(100), b"old")
        stream_id = next(iter(self.guest.streams))[1]
        # A late server packet after Java closed that ephemeral UDP port.
        self.qg.put((1, HEADER.pack(MAGIC, b"s"*16, DATAGRAM, stream_id, 0)+b"late", False))
        time.sleep(.1)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(4)
            sock.sendto(b"new", ("127.0.0.1", port))
            self.assertEqual(sock.recv(100), b"new")


class GatewayTests(unittest.TestCase):
    def test_peer_bound_auth_and_restricted_endpoints(self):
        with tempfile.TemporaryDirectory() as temp:
            app = SimpleNamespace(storage=Storage(temp), lock=threading.RLock(), interface=threading.local())
            app.hub = SimpleNamespace(app=app, lock=app.lock, name="test")
            result = control(app, 42, "POST", "/login/auth", {"scopes": "admin", "username": "host"}, "")
            token = result["token"]
            self.assertNotIn("admin", result["scopes"])
            self.assertEqual(result["credential"], "anonymous:steam:42")
            control(app, 42, "POST", "/profile/profile/me", {"data": {"name": "Guest", "secret-admin": True}, "merge": False}, token)
            profile = control(app, 42, "GET", "/profile/profile/me", {}, token)
            self.assertEqual(profile, {"name": "Guest"})
            for peer, path in ((43, "/profile/profile/me"), (42, "/login/server-token"),
                               (42, "/profile/profile/1"), (42, "/hub/match"),
                               (42, "/profile/profile/me?access_token=x")):
                with self.assertRaises(HttpError):
                    control(app, peer, "GET", path, {}, token)


class ServiceTests(unittest.TestCase):
    def test_retry_after_starting_steam(self):
        attempts = []
        world = World()
        def factory(dll):
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError("Steam is not running")
            return world.factory(1)(dll)
        service = SteamHub(SimpleNamespace(log=logging.getLogger("retry")), factory=factory)
        try:
            with self.assertRaisesRegex(OSError, "Steam is not running"):
                service.call("state")
            service.thread.join(2)
            self.assertEqual(service.call("state")["mode"], "idle")
        finally:
            service.close()

    def test_room_lifecycle_and_control_gateway(self):
        from http.client import HTTPConnection
        with tempfile.TemporaryDirectory() as temp:
            world = World()
            def app(name):
                value = SimpleNamespace(storage=Storage(str(Path(temp)/name)), lock=threading.RLock(),
                    interface=threading.local(), log=logging.getLogger(name),
                    hub=SimpleNamespace(name=name, visits={}, info=lambda: {"id": name, "players": 1, "match": False}))
                value.hub.app = value
                value.hub.lock = value.lock
                return value
            host = SteamHub(app("host"), factory=world.factory(1))
            guest = SteamHub(app("guest"), factory=world.factory(2))
            try:
                state = host.call("publish")
                first_session = host.steam
                self.assertEqual(len(guest.call("browse")["rooms"]), 1)
                target = guest.call("join", state["lobby"])
                hostip, port = target["endpoint"].split(":")
                conn = HTTPConnection(hostip, int(port), timeout=5)
                conn.request("GET", "/hub/info")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["id"], "host")
                conn.close()
                guest.call("leave")
                self.assertEqual(host.call("state")["mode"], "host")
                guest.call("join", state["lobby"])
                previous_info=host.app.hub.info
                host.app.hub.info=lambda:None  # A room may disappear during graceful shutdown.
                host.next_metadata=0
                host.call("leave")
                host.app.hub.info=previous_info
                self.assertTrue(first_session.closed)
                self.assertIsNone(host.steam)
                self.assertFalse(host.call("state")["connected"])
                deadline = time.monotonic()+3
                while time.monotonic() < deadline and guest.call("state")["mode"] != "idle":
                    time.sleep(.05)
                self.assertEqual(guest.call("state")["mode"], "idle")
                host.call("publish")
                self.assertIsNot(host.steam, first_session)
                self.assertTrue(host.call("state")["connected"])
                host.call("leave")
                self.assertIsNone(host.steam)
            finally:
                guest.close()
                host.close()


if __name__ == "__main__":
    unittest.main()

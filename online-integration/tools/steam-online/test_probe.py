"""Protocol tests, including a complete two-peer exchange over an in-memory wire.
These are not a substitute for the two-account Steam test.
"""
import queue
import threading
import unittest

import probe


class Wire:
    def __init__(self):
        self.ready = threading.Event()
        self.mail = {1: queue.Queue(), 2: queue.Queue()}
        self.token = None


class Peer:
    def __init__(self, wire, me, drop_realtime=False):
        self.wire, self.me = wire, me
        self.failures = []
        self.drop_realtime = drop_realtime

    def create_room(self, session, name):
        self.wire.token = session
        self.wire.ready.set()
        return 123

    def join_room(self, room):
        assert self.wire.ready.wait(3)
        return 1, self.wire.token

    def pump(self):
        pass

    def members(self):
        return {1, 2}

    def send(self, peer, data, reliable=True):
        if not reliable and self.drop_realtime:
            parsed = probe.unpack(data, bytes.fromhex(self.wire.token))
            if parsed[1] % 10 == 0:
                return
        self.wire.mail[peer].put((self.me, data, reliable))

    def receive(self):
        for _ in range(64):
            try:
                yield self.wire.mail[self.me].get_nowait()
            except queue.Empty:
                return


class ProbeTests(unittest.TestCase):
    def test_bad_and_foreign_packets(self):
        session = bytes(range(16))
        good = probe.packet(session, probe.RELIABLE, 17, b"binary\x00data")
        self.assertEqual(probe.unpack(good, session), (probe.RELIABLE, 17, b"binary\x00data"))
        self.assertIsNone(probe.unpack(good[:-1]+b"X", session))
        self.assertIsNone(probe.unpack(good, b"\x00"*16))
        self.assertIsNone(probe.unpack(good[:20], session))

    def test_complete_exchange_with_realtime_loss(self):
        wire = Wire()
        host, guest = {}, {}
        errors = []
        def run_host():
            try:
                probe.exchange(Peer(wire, 1), "host", 25, host)
            except BaseException as exc:
                errors.append(exc)
        thread = threading.Thread(target=run_host)
        thread.start()
        try:
            probe.exchange(Peer(wire, 2, drop_realtime=True), "join", 25, guest, "123")
        finally:
            thread.join(26)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(host["passed"])
        self.assertTrue(guest["passed"])
        self.assertEqual(guest["received"], {"reliable": 200, "realtime": 360, "bulk": 128})
        self.assertEqual(host["received"], guest["received"])
        self.assertIn("reliable_echo_rtt_ms", guest)

    def test_no_peer_does_not_pass(self):
        report = {}
        with self.assertRaises(probe.SteamError):
            probe.exchange(Peer(Wire(), 1), "host", .03, report)
        self.assertFalse(report["passed"])
        self.assertEqual(report["stage"], "incomplete")


if __name__ == "__main__":
    unittest.main()

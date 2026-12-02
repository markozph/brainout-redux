"""Bounded TCP/UDP multiplexing over authenticated Steam messages.

Single-threaded reactor. TCP flow control acknowledges bytes only after the
destination socket accepts them. UDP is never retransmitted by this layer.
Only the guest creates streams; the host resolves destinations against an
explicit allowlist. No arbitrary IP addresses are accepted from the wire.
"""
from collections import deque
from dataclasses import dataclass, field
import errno
import select
import socket
import struct
import time

HEADER = struct.Struct("!4s16sBII")
MAGIC = b"BRDX"
OPEN, OPEN_UDP, ACCEPT, DATA, DATAGRAM, FIN, RESET, WINDOW = range(1, 9)
CREDIT = 65536
CHUNK = 8192
MAX_STREAMS = 192
MAX_PER_PEER = 32
MAX_QUEUED = 4 * 1024 * 1024
UDP_BATCH = 64


@dataclass
class Stream:
    sock: object
    peer: int
    ident: int
    udp: bool = False
    shared: bool = False
    address: object = None
    connecting: bool = False
    ready: bool = False
    credit: int = CREDIT
    pending: bytearray = field(default_factory=bytearray)
    datagrams: deque = field(default_factory=deque)
    eof: bool = False
    remote_eof: bool = False
    shutdown: bool = False
    touched: float = field(default_factory=time.monotonic)
    created: float = field(default_factory=time.monotonic)


class Mux:
    def __init__(self, send, session, host=False, resolve=None):
        self.send = send
        self.session = session
        self.host = host
        self.resolve = resolve
        self.allowed = set()
        self.streams = {}
        self.listeners = {}  # socket -> (peer, remote port, udp)
        self.mappings = {}  # (peer, remote port, udp) -> listener port
        self.udp_sources = {}
        self.outbox = deque()
        self.queued = 0
        self.next_id = 1
        self.closed = False
        self.stats = {"tcp_bytes": 0, "udp_packets": 0, "udp_dropped": 0, "rejected": 0}

    def emit(self, peer, kind, ident, arg=0, payload=b""):
        data = HEADER.pack(MAGIC, self.session, kind, ident, arg) + payload
        if kind == DATAGRAM:
            try:
                self.send(peer, data, False)
                self.stats["udp_packets"] += 1
            except Exception:
                self.stats["udp_dropped"] += 1
            return
        if self.queued + len(data) > MAX_QUEUED:
            raise OSError("Steam queue overflow")
        self.outbox.append((peer, data))
        self.queued += len(data)

    def capacity(self, peer):
        return (len(self.streams) < MAX_STREAMS and
                sum(s.peer == peer for s in self.streams.values()) < MAX_PER_PEER)

    def listen(self, peer, remote_port, udp=False):
        if self.host or peer not in self.allowed:
            raise OSError("No guest session")
        key = peer, remote_port, udp
        if key in self.mappings:
            return self.mappings[key]
        if len(self.listeners) >= 96:
            raise OSError("Too many local ports")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            sock.setblocking(False)
            if not udp:
                sock.listen(16)
            self.listeners[sock] = key
            self.mappings[key] = sock.getsockname()[1]
            return self.mappings[key]
        except BaseException:
            sock.close()
            raise

    def new_guest(self, sock, peer, port, udp=False, address=None):
        if not self.capacity(peer):
            return None
        ident = self.next_id
        self.next_id += 1
        if ident > 0xffffffff:
            raise OSError("Stream id exhausted")
        s = Stream(sock, peer, ident, udp=udp, shared=udp, address=address)
        self.streams[peer, ident] = s
        if udp:
            self.udp_sources[sock, address] = s
        self.emit(peer, OPEN_UDP if udp else OPEN, ident, port)
        return s

    def drop(self, s, notify=False):
        self.streams.pop((s.peer, s.ident), None)
        if s.shared:
            self.udp_sources.pop((s.sock, s.address), None)
        else:
            s.sock.close()
        if notify and s.peer in self.allowed:
            self.emit(s.peer, RESET, s.ident)

    def receive(self, peer, data, reliable):
        if peer not in self.allowed or len(data) < HEADER.size:
            return
        magic, session, kind, ident, arg = HEADER.unpack_from(data)
        body = data[HEADER.size:]
        if magic != MAGIC or session != self.session or not ident:
            return
        if (kind == DATAGRAM) == reliable:
            return
        s = self.streams.get((peer, ident))
        if kind in (OPEN, OPEN_UDP):
            if not self.host or s is not None or body or not self.capacity(peer):
                self.emit(peer, RESET, ident)
                return
            udp = kind == OPEN_UDP
            target = self.resolve(peer, arg, udp) if self.resolve else None
            if target is None:
                self.stats["rejected"] += 1
                self.emit(peer, RESET, ident)
                return
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM)
            sock.setblocking(False)
            if not udp:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            error = sock.connect_ex(("127.0.0.1", target))
            pending = {0, errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, 10035}
            if error not in pending:
                sock.close()
                self.emit(peer, RESET, ident)
                return
            s = Stream(sock, peer, ident, udp=udp, connecting=not udp and error != 0, ready=udp or error == 0)
            self.streams[peer, ident] = s
            if s.ready:
                self.emit(peer, ACCEPT, ident)
            return
        if s is None:
            # Late datagrams after a room has closed are harmless.
            return
        s.touched = time.monotonic()
        if kind == RESET:
            self.drop(s)
        elif kind == ACCEPT and not self.host and not body:
            s.ready = True
            while s.datagrams:
                self.emit(peer, DATAGRAM, ident, payload=s.datagrams.popleft())
        elif kind == DATA and not s.udp and not s.remote_eof and len(body) <= CHUNK:
            if len(s.pending) + len(body) > CREDIT:
                self.drop(s, True)
            else:
                s.pending.extend(body)
        elif kind == WINDOW and not s.udp and not body and 0 < arg <= CREDIT:
            if s.credit + arg > CREDIT:
                self.drop(s, True)
            else:
                s.credit += arg
        elif kind == FIN and not s.udp and not body:
            s.remote_eof = True
        elif kind == DATAGRAM and s.udp and s.ready and len(body) <= 65507:
            try:
                if s.shared:
                    s.sock.sendto(body, s.address)
                else:
                    s.sock.send(body)
            except (BlockingIOError, OSError):
                self.stats["udp_dropped"] += 1
        else:
            self.drop(s, True)

    def poll(self):
        if self.closed:
            return
        # Bound work per tick so one transfer cannot monopolize Steam callbacks.
        budget = 65536
        while self.outbox and budget > 0:
            peer, data = self.outbox[0]
            if peer in self.allowed:
                try:
                    self.send(peer, data, True)
                except Exception as exc:
                    if getattr(exc, "result", None) == 25:  # Steam queue full: retry
                        break
                    raise
            self.outbox.popleft()
            self.queued -= len(data)
            budget -= len(data)
        now = time.monotonic()
        for s in list(self.streams.values()):
            if s.peer not in self.allowed:
                self.drop(s)
            elif (not s.ready and now-s.created > 20) or now-s.touched > (60 if s.udp else 180):
                self.drop(s, True)
            elif not s.udp and s.remote_eof and not s.pending:
                if not s.shutdown:
                    try:
                        s.sock.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    s.shutdown = True
                if s.eof:
                    self.drop(s)
        by_socket = {s.sock: s for s in self.streams.values() if not s.shared}
        readers = list(self.listeners)
        readers += [s.sock for s in by_socket.values() if s.ready and not s.eof and (s.udp or s.credit > 0)]
        writers = [s.sock for s in by_socket.values() if s.connecting or s.pending]
        if not readers and not writers:
            return
        readable, writable, _ = select.select(readers, writers, [], 0)
        for sock in writable:
            s = by_socket[sock]
            try:
                if s.connecting:
                    if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                        self.drop(s, True)
                        continue
                    s.connecting, s.ready = False, True
                    self.emit(s.peer, ACCEPT, s.ident)
                if s.pending:
                    n = sock.send(s.pending)
                    if n:
                        del s.pending[:n]
                        self.emit(s.peer, WINDOW, s.ident, n)
                        s.touched = now
            except BlockingIOError:
                pass
            except OSError:
                self.drop(s, True)
        for sock in readable:
            if sock in self.listeners:
                peer, port, udp = self.listeners[sock]
                try:
                    if udp:
                        # A game tick can emit many position/effect packets.
                        # Reading just one per reactor tick builds stale queues.
                        for _ in range(UDP_BATCH):
                            body, address = sock.recvfrom(65507)
                            s = self.udp_sources.get((sock, address)) or self.new_guest(sock, peer, port, True, address)
                            if s is not None:
                                s.touched = now
                                if s.ready:
                                    self.emit(peer, DATAGRAM, s.ident, payload=body)
                                elif len(s.datagrams) < 8:
                                    s.datagrams.append(body)
                    else:
                        conn, _ = sock.accept()
                        conn.setblocking(False)
                        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        if not self.new_guest(conn, peer, port):
                            conn.close()
                except (BlockingIOError, ConnectionResetError, ConnectionRefusedError):
                    # Windows reports late ICMP errors here when the Java
                    # client closes its old UDP port during a room transition.
                    # The shared listener must survive for the next client.
                    pass
                continue
            s = by_socket[sock]
            if (s.peer, s.ident) not in self.streams:
                continue
            try:
                if s.udp:
                    for _ in range(UDP_BATCH):
                        body = sock.recv(65507)
                        s.touched = now
                        self.emit(s.peer, DATAGRAM, s.ident, payload=body)
                    continue
                body = sock.recv(min(CHUNK, s.credit))
                s.touched = now
                if body:
                    s.credit -= len(body)
                    self.stats["tcp_bytes"] += len(body)
                    self.emit(s.peer, DATA, s.ident, payload=body)
                else:
                    s.eof = True
                    self.emit(s.peer, FIN, s.ident)
            except BlockingIOError:
                pass
            except OSError:
                self.drop(s, True)

    def close(self):
        self.closed = True
        for s in list(self.streams.values()):
            self.drop(s)
        for sock in self.listeners:
            sock.close()
        self.listeners.clear()
        self.mappings.clear()
        self.outbox.clear()
        self.queued = 0

"""Keep Steam's tracked process separate from the local game and profile server.

Authenticated loopback JSON RPC, owned by SteamHub's single worker thread.
Only the child loads Steam API; closing it also removes Steam's playing status.
"""
import base64
import json
import os
from pathlib import Path
import secrets
import select
import socket
import struct
import subprocess
import sys
import time


def transmit(sock, value):
    raw = json.dumps(value, separators=(',', ':')).encode()
    sock.sendall(struct.pack('!I', len(raw))+raw)


class Wire:
    def __init__(self, sock):
        self.sock, self.buffer = sock, bytearray()

    def read(self, timeout=30):
        deadline = time.monotonic()+timeout
        while True:
            if len(self.buffer) >= 4:
                size = struct.unpack_from('!I', self.buffer)[0]
                if size > 16*1024*1024:
                    raise OSError('Steam IPC frame too large')
                if len(self.buffer) >= size+4:
                    raw = bytes(self.buffer[4:4+size])
                    del self.buffer[:4+size]
                    return json.loads(raw)
            remaining = deadline-time.monotonic()
            if remaining <= 0 or not select.select([self.sock], [], [], remaining)[0]:
                raise TimeoutError('Steam IPC timeout')
            data = self.sock.recv(65536)
            if not data:
                raise OSError('Steam network process disconnected')
            self.buffer.extend(data)


class ProcessSteam:
    def __init__(self, dll):
        self.lobby = self.mm = self.net = 0
        self.failed_peers = []
        self.on_wait = None
        self.sequence, self.responses = 0, {}
        self.process = self.sock = None
        token = secrets.token_hex(32)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(12)
        try:
            env = dict(os.environ, BRAINOUT_STEAM_PIPE_KEY=token)
            self.process = subprocess.Popen([sys.executable, '-u', str(Path(__file__).resolve()),
                str(listener.getsockname()[1]), str(Path(dll).resolve())], env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.sock, _ = listener.accept()
            self.sock.settimeout(30)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.wire = Wire(self.sock)
            hello = self.wire.read(12)
            if not secrets.compare_digest(hello.get('key', ''), token):
                raise OSError('Steam IPC authentication failed')
            ready = self.wire.read(12)
            if 'error' in ready:
                raise OSError(ready['error'])
            self.me = ready['me']
        except BaseException:
            self.close()
            raise
        finally:
            listener.close()

    def rpc(self, operation, *args):
        if not self.sock:
            raise OSError('Steam is disconnected')
        self.sequence += 1
        ident = self.sequence
        transmit(self.sock, dict(id=ident, operation=operation, args=args))
        deadline = time.monotonic()+30
        while ident not in self.responses:
            if time.monotonic() > deadline:
                raise OSError('Steam did not reply in time')
            try:
                result = self.wire.read(.01)
                self.responses[result['id']] = result
            except TimeoutError:
                # The child services nested requests while waiting for lobby APIs.
                if operation in ('create_room', 'join_room', 'list_rooms') and self.on_wait:
                    self.on_wait()
        result = self.responses.pop(ident)
        if 'error' in result:
            error = OSError(result['error'])
            error.result = result.get('code')
            raise error
        return result.get('value')

    def pump(self):
        self.failed_peers.extend(self.rpc('pump'))

    def create_room(self, session, name):
        self.lobby = self.rpc('create_room', session, name)
        return self.lobby

    def join_room(self, lobby):
        result = self.rpc('join_room', lobby)
        self.lobby = int(lobby)
        return result

    def list_rooms(self):
        return self.rpc('list_rooms')

    def members(self):
        return set(self.rpc('members'))

    def owner(self, mm, lobby):
        return self.rpc('owner', lobby)

    def get_data(self, mm, lobby, key):
        return self.rpc('get_data', lobby, key.decode()).encode()

    def set_data(self, mm, lobby, key, value):
        return self.rpc('set_data', lobby, key.decode(), value.decode())

    def leave(self, mm, lobby):
        self.rpc('leave', lobby)
        self.lobby = 0

    def close_peer(self, net, who):
        # ctypes byref is used by the direct adapter and the fake test interface.
        self.rpc('close_peer', who._obj.steam_id())

    def send(self, peer, data, reliable=True):
        self.rpc('send', peer, base64.b64encode(data).decode('ascii'), reliable)

    def probes(self, peers, hosting):
        self.rpc('probes', peers, hosting)

    def capacity(self, limit):
        self.rpc('capacity', limit)

    def receive(self):
        return [(peer, base64.b64decode(data), reliable) for peer, data, reliable in self.rpc('receive')]

    def close(self):
        if self.sock:
            try:
                self.rpc('shutdown')
            except OSError:
                pass
            self.sock.close()
            self.sock = None
        if self.process:
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=4)
            self.process = None


def worker(port, dll):
    # Script execution also works with the game's isolated embedded Python.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from services.steam_api import Steam, Identity, C
    key = os.environ.pop('BRAINOUT_STEAM_PIPE_KEY')
    sock = socket.create_connection(('127.0.0.1', int(port)), timeout=12)
    sock.settimeout(30)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    transmit(sock, {'key': key})
    steam = None
    running = True
    try:
        try:
            steam = Steam(dll)
            transmit(sock, {'me': steam.me})
        except Exception as exc:
            transmit(sock, {'error': str(exc)})
            return
        wire = Wire(sock)
        def execute(request):
            nonlocal running
            op, args = request['operation'], request['args']
            try:
                value = None
                if op == 'pump':
                    steam.pump()
                    value, steam.failed_peers = steam.failed_peers, []
                elif op == 'receive':
                    value = [(p, base64.b64encode(d).decode('ascii'), r) for p,d,r in steam.receive()]
                elif op == 'send':
                    steam.send(args[0], base64.b64decode(args[1]), args[2])
                elif op == 'members': value = list(steam.members())
                elif op == 'owner': value = steam.owner(steam.mm, args[0])
                elif op == 'get_data': value = (steam.get_data(steam.mm, args[0], args[1].encode()) or b'').decode('utf8', 'replace')
                elif op == 'set_data': value = steam.set_data(steam.mm, args[0], args[1].encode(), args[2].encode())
                elif op == 'close_peer':
                    who = Identity.steam(args[0])
                    steam.close_peer(steam.net, C.byref(who))
                elif op == 'leave':
                    steam.leave(steam.mm, args[0])
                    steam.lobby = 0
                elif op in ('create_room', 'join_room', 'list_rooms', 'probes', 'capacity'):
                    value = getattr(steam, op)(*args)
                elif op == 'shutdown':
                    steam.close()
                    running = False
                else: raise ValueError('Unknown Steam command')
                transmit(sock, {'id': request['id'], 'value': value})
            except Exception as exc:
                transmit(sock, {'id': request['id'], 'error': str(exc), 'code': getattr(exc, 'result', None)})
        def service_wait():
            if wire.buffer or select.select([sock], [], [], 0)[0]:
                execute(wire.read())
        steam.on_wait = service_wait
        while running:
            execute(wire.read(timeout=3600))
    finally:
        if steam:
            steam.close()
        sock.close()


if __name__ == '__main__':
    worker(*sys.argv[1:])

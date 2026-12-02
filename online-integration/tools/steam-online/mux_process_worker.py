"""Test-only Steam wire: host mux runs in the real IPC child process."""
import importlib.util
import os
from pathlib import Path
import sys
from collections import deque
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'mock-backend'))
from services import steam_api, steam_process

spec = importlib.util.spec_from_file_location('bench_mux', sys.argv[2])
mux = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mux
spec.loader.exec_module(mux)


class TestSteam:
    def __init__(self, dll):
        self.me, self.lobby = 1, 0
        self.failed_peers = []
        self.mail = deque()
        port = int(os.environ['BRAINOUT_TEST_UDP_PORT'])
        self.host = mux.Mux(lambda p,d,r: self.mail.append((1,d,r)), b's'*16,
                            host=True, resolve=lambda peer,p,udp: p if udp and p==port else None)
        self.host.allowed = {2}

    def pump(self):
        self.host.poll()

    def send(self, peer, data, reliable):
        self.host.receive(2, data, reliable)

    def receive(self):
        for _ in range(min(64, len(self.mail))):
            yield self.mail.popleft()

    def close(self):
        self.host.close()


steam_api.Steam = TestSteam
steam_process.worker(*sys.argv[1:])

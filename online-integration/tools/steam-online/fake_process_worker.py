"""Test-only worker: exercises real process RPC without a second Steam account."""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'mock-backend'))
from services import steam_api, steam_process
from fake_steam import World, FakeSteam


class TestSteam(FakeSteam):
    def __init__(self, dll):
        super().__init__(World(), 1)

    def create_room(self, session, name):
        deadline = time.monotonic()+.1
        while time.monotonic() < deadline:
            self.on_wait()
            time.sleep(.002)
        return super().create_room(session, name)


steam_api.Steam = TestSteam
steam_process.worker(*sys.argv[1:])

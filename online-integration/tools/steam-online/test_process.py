import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'mock-backend'))
from services.steam_process import ProcessSteam
import subprocess


class ProcessTests(unittest.TestCase):
    def test_child_rpc_bulk_nested_wait_and_clean_exit(self):
        original = subprocess.Popen
        def fake_child(args, **kwargs):
            args = list(args)
            args[2] = str(Path(__file__).with_name('fake_process_worker.py'))
            return original(args, **kwargs)
        with patch('services.steam_process.subprocess.Popen', fake_child):
            steam = ProcessSteam('unused-test-dll')
        process = steam.process
        try:
            calls = []
            def wait():
                calls.append(1)
                steam.pump()
                self.assertEqual(steam.receive(), [])
            steam.on_wait = wait
            steam.create_room('a'*32, 'Test')
            self.assertTrue(calls)
            self.assertEqual(steam.members(), {1})
            steam.set_data(0, steam.lobby, b'players', b'2')
            self.assertEqual(steam.get_data(0, steam.lobby, b'players'), b'2')
            started = time.monotonic()
            for index in range(256):
                data = os.urandom(8192)
                steam.send(1, data, index % 2 == 0)
                self.assertEqual(steam.receive(), [(1, data, index % 2 == 0)])
            self.assertLess(time.monotonic()-started, 10)
        finally:
            steam.close()
        self.assertEqual(process.poll(), 0)
        steam.close()


if __name__ == '__main__':
    unittest.main()

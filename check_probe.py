"""Two independent real ICE/DTLS/SCTP peers; never a mocked transport."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from direct_probe import PROTOCOL, read_signal, write_json, IceCounters
import logging


class SignalChecks(unittest.TestCase):
    def test_diagnostics_count_events_without_retaining_addresses(self):
        handler = IceCounters()
        handler.emit(logging.LogRecord("aioice.ice", logging.DEBUG, "", 0,
            "Connection(1) protocol(1) < ('192.0.2.1', 1234) Message(message_class=<Class.REQUEST: 0>)", (), None))
        self.assertEqual(handler.counts["inbound_peer_binding_requests"], 1)
        self.assertNotIn("192.0.2.1", json.dumps(dict(handler.counts)))

    def test_expired_wrong_session_and_relay_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "signal.json"
            valid = dict(protocol=PROTOCOL, session="a"*32, created=time.time(),
                         type="offer", test_mode="no-vpn", sdp="m=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n")
            write_json(path, valid)
            self.assertEqual(read_signal(path, "offer")["session"], "a"*32)
            with self.assertRaises(ValueError):
                read_signal(path, "offer", "b"*32)
            with self.assertRaises(ValueError):
                read_signal(path, "offer", test_mode="vpn")
            for changes in (dict(test_mode="unknown"), dict(created=time.time()-1000), dict(type="answer"),
                            dict(sdp=valid["sdp"]+"a=candidate:1 1 udp 1 1.2.3.4 1234 typ relay\r\n")):
                write_json(path, dict(valid, **changes))
                with self.assertRaises(ValueError):
                    read_signal(path, "offer")


def integration(folder, stun, mode, answer_delay=0):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    script = Path(__file__).with_name("direct_probe.py")
    common = ["--offer", str(folder/"offer.json"), "--answer", str(folder/"answer.json"), "--wait", "60", "--test-mode", mode]
    if not stun:
        common += ["--no-stun"]
    processes = []
    logs = []
    try:
        for role in ("host", "join"):
            if role == "join":
                deadline = time.monotonic()+25
                while not (folder/"offer.json").exists():
                    if processes[0].poll() is not None or time.monotonic()>deadline:
                        raise RuntimeError("Offer not created; inspect host.log")
                    time.sleep(.1)
            log = (folder/(role+".log")).open("w", encoding="utf-8")
            logs.append(log)
            selected = common.copy()
            if role == "join" and answer_delay:
                selected[selected.index("--answer")+1] = str(folder/"delayed-answer.json")
            processes.append(subprocess.Popen([sys.executable, str(script), role, *selected,
                "--report", str(folder/(role+"-report.json"))], stdout=log, stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        if answer_delay:
            deadline = time.monotonic()+25
            while not (folder/"delayed-answer.json").exists():
                if processes[1].poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError("Answer not created")
                time.sleep(.1)
            time.sleep(answer_delay)
            write_json(folder/"answer.json", json.loads((folder/"delayed-answer.json").read_text(encoding="utf-8")))
        for proc in processes:
            if proc.wait(timeout=240) != 0:
                raise RuntimeError("Peer failed; inspect logs in "+str(folder))
        for role in ("host", "join"):
            report = json.loads((folder/(role+"-report.json")).read_text(encoding="utf-8"))
            assert report["passed"], report
            assert report["test_mode"] == mode and report["role"] == role, report
            assert report["reliable"]["received"] == 80, report
            assert report["echoed_bytes"] > 1_000_000, report
            assert report["diagnostics"]["failure_stage"] == "none", report
            if stun and answer_delay >= 15:
                assert report["diagnostics"]["keepalive"].get("responses",0) > 0, report
            print(role, json.dumps(report, ensure_ascii=False))
        print("TWO_PROCESS_DIRECT_PASS", "STUN" if stun else "LOCAL")
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
        for log in logs:
            log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--test-mode", choices=("no-vpn", "vpn"), default="no-vpn")
    parser.add_argument("--answer-delay", type=int, default=0)
    parser.add_argument("--stun", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SignalChecks)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        sys.exit(1)
    integration(args.output, args.stun, args.test_mode, args.answer_delay)

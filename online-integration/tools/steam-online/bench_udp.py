"""Game-like UDP bursts through real sockets, production mux and child IPC.
Only the external Steam wire is substituted; no Steam account is used.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'mock-backend'))
from services.steam_process import ProcessSteam


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('bench_mux', args.source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(('127.0.0.1',0));server.settimeout(.1)
    stop = threading.Event()
    def echo():
        while not stop.is_set():
            try:
                data, peer = server.recvfrom(65535)
                server.sendto(data, peer)
            except socket.timeout: pass
    thread = threading.Thread(target=echo);thread.start()
    original = subprocess.Popen
    def child(argv, **kwargs):
        argv = list(argv);argv[2] = str(Path(__file__).with_name('mux_process_worker.py'))
        kwargs['env']['BRAINOUT_TEST_UDP_PORT'] = str(server.getsockname()[1])
        return original(argv, **kwargs)
    with patch('services.steam_process.subprocess.Popen', child):
        steam = ProcessSteam(args.source)
    guest = module.Mux(steam.send, b's'*16)
    guest.allowed = {1}
    port = guest.listen(1, server.getsockname()[1], True)
    app = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    app.bind(('127.0.0.1',0));app.setblocking(False)
    sent = []
    errors = []
    delays = []
    received = set()
    def network():
        try:
            while not stop.is_set():
                steam.pump()
                for peer,data,reliable in steam.receive(): guest.receive(peer,data,reliable)
                guest.poll()
                stop.wait(.005)
        except Exception as exc: errors.append(str(exc))
    reactor = threading.Thread(target=network);reactor.start()
    try:
        app.sendto(b'registration', ('127.0.0.1',port))
        time.sleep(.2)
        start = time.monotonic();next_burst=start;count=0
        while time.monotonic()-start < 7:
            now=time.monotonic()
            if now-start < 4 and now >= next_burst:
                # Twelve actor/effect updates per 60 Hz simulation frame.
                for _ in range(12):
                    payload=struct.pack('!Id',count,time.monotonic())+bytes(80)
                    app.sendto(payload,('127.0.0.1',port));sent.append(count);count+=1
                next_burst=max(next_burst+1/60,now)
            for _ in range(256):
                try: packet=app.recv(65535)
                except BlockingIOError:break
                if len(packet)==92:
                    number,created=struct.unpack_from('!Id',packet)
                    received.add(number);delays.append((time.monotonic()-created)*1000)
            time.sleep(.001)
        values=sorted(delays)
        result=dict(sent=len(sent),received=len(received),errors=errors,
            p50_ms=round(values[len(values)//2],2) if values else None,
            p95_ms=round(values[int(len(values)*.95)],2) if values else None,
            max_ms=round(max(values),2) if values else None)
        args.output.write_text(json.dumps(result,indent=2))
        print(json.dumps(result),flush=True)
    finally:
        stop.set();reactor.join(5);thread.join(2)
        guest.close();steam.close();app.close();server.close()


if __name__=='__main__': main()

"""Relay-free connectivity experiment. No game/profile access or port forwarding."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import statistics
import struct
import sys
import time

from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription

PROTOCOL = "brainout-direct-probe/2"
STUN = "stun:stun.cloudflare.com:3478"
MAX_SIGNAL = 64 * 1024


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def read_signal(path, kind, session=None, test_mode=None):
    path = Path(path)
    if path.stat().st_size > MAX_SIGNAL:
        raise ValueError("Файл подключения слишком большой")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("protocol") != PROTOCOL or data.get("type") != kind:
        raise ValueError("Неверный тип файла подключения")
    if not isinstance(data.get("session"), str) or len(data["session"]) != 32:
        raise ValueError("Неверный номер сеанса")
    if session and data["session"] != session:
        raise ValueError("Ответ относится к другому запуску. Нужен свежий файл")
    if not isinstance(data.get("created"), (int, float)) or not 0 <= time.time() - data["created"] <= 900:
        raise ValueError("Файл устарел или часы компьютеров отличаются. Создайте новый сеанс")
    if data.get("test_mode") not in ("no-vpn", "vpn") or (test_mode and data["test_mode"] != test_mode):
        raise ValueError("Вы выбрали разные тесты. Оба выберите «Без VPN» или оба «С VPN»")
    sdp = data.get("sdp", "")
    if not isinstance(sdp, str) or len(sdp) > MAX_SIGNAL or "m=application" not in sdp:
        raise ValueError("Нет канала данных")
    # No TURN configuration exists; also reject a relayed candidate supplied by a peer.
    if any(" typ relay" in line for line in sdp.splitlines() if line.startswith("a=candidate:")):
        raise ValueError("Промежуточный ретранслятор запрещён в этом тесте")
    return data


async def wait_file(path, timeout):
    deadline = time.monotonic() + timeout
    while not Path(path).exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Не дождались файла ответа")
        await asyncio.sleep(.2)


class Probe:
    def __init__(self, no_stun=False, test_mode="no-vpn"):
        self.test_mode = test_mode
        self.was_connected = False
        self.pc = RTCPeerConnection(RTCConfiguration(
            iceServers=[] if no_stun else [RTCIceServer(urls=STUN)]))
        self.channels = {}
        self.pending = {}
        self.errors = []
        self.remote_done = asyncio.Event()
        self.disconnected = asyncio.Event()
        self.echoed = 0

        @self.pc.on("connectionstatechange")
        def state():
            print("Соединение:", self.pc.connectionState, flush=True)
            if self.pc.connectionState == "connected":
                self.was_connected = True
            if self.pc.connectionState in ("failed", "closed"):
                self.disconnected.set()

        @self.pc.on("datachannel")
        def channel(value):
            self.attach(value)

    def attach(self, channel):
        if channel.label not in ("reliable", "realtime") or channel.label in self.channels:
            channel.close()
            return
        self.channels[channel.label] = channel

        @channel.on("message")
        def message(value):
            if not isinstance(value, bytes) or len(value) > 20000:
                self.errors.append("invalid packet")
                return
            if value == b"DONE":
                self.remote_done.set()
            elif value.startswith(b"Q") and len(value) >= 5:
                if channel.readyState == "open":
                    channel.send(b"A" + value[1:])
                    self.echoed += len(value)
            elif value.startswith(b"A") and len(value) >= 5:
                sequence = struct.unpack("!I", value[1:5])[0]
                entry = self.pending.get((channel.label, sequence))
                if entry:
                    payload, sent, future = entry
                    if value[5:] != payload:
                        self.errors.append("payload mismatch")
                    elif not future.done():
                        future.set_result((time.perf_counter() - sent) * 1000)

    async def description(self, kind, session, path):
        description = await (self.pc.createOffer() if kind == "offer" else self.pc.createAnswer())
        await asyncio.wait_for(self.pc.setLocalDescription(description), 20)
        local = self.pc.localDescription
        write_json(path, dict(protocol=PROTOCOL, session=session, created=time.time(),
                              type=local.type, sdp=local.sdp, test_mode=self.test_mode))
        kinds = [line.split(" typ ")[-1].split()[0] for line in local.sdp.splitlines()
                 if line.startswith("a=candidate:")]
        print("Найдены пути:", ", ".join(sorted(set(kinds))) or "нет", flush=True)

    async def remote(self, data):
        await self.pc.setRemoteDescription(RTCSessionDescription(sdp=data["sdp"], type=data["type"]))

    async def ready(self):
        deadline = time.monotonic() + 120
        while not (len(self.channels) == 2 and all(c.readyState == "open" for c in self.channels.values())):
            if self.disconnected.is_set() or time.monotonic() >= deadline:
                raise TimeoutError("Прямое соединение не установлено. Попробуйте поменяться ролями")
            await asyncio.sleep(.05)

    async def exchange(self, label, count, size):
        results = []
        channel = self.channels[label]
        for i in range(count):
            if self.disconnected.is_set():
                raise ConnectionError("Соединение оборвалось")
            deadline = time.monotonic() + 45
            while channel.bufferedAmount > 128 * 1024:
                if time.monotonic() > deadline:
                    raise TimeoutError("Отправка данных зависла")
                await asyncio.sleep(.01)
            payload = os.urandom(size)
            future = asyncio.get_running_loop().create_future()
            self.pending[label, i] = payload, time.perf_counter(), future
            channel.send(b"Q" + struct.pack("!I", i) + payload)
            results.append(future)
            await asyncio.sleep(.02)
        done, missing = await asyncio.wait(results, timeout=90)
        rtts = sorted(f.result() for f in done)
        for f in missing:
            f.cancel()
        for i in range(count):
            self.pending.pop((label, i), None)
        return dict(sent=count, received=len(done), missing=len(missing), payload_bytes=size * len(done),
                    rtt_median_ms=round(statistics.median(rtts), 2) if rtts else None,
                    rtt_p95_ms=round(rtts[min(len(rtts)-1, int(len(rtts)*.95))], 2) if rtts else None)

    def route(self):
        # Version-pinned diagnostic only; transport does not depend on these private fields.
        connection = self.pc.sctp.transport.transport._connection
        return [dict(local_type=p.local_candidate.type, remote_type=p.remote_candidate.type,
                     protocol=p.local_candidate.transport)
                for p in connection._nominated.values()]

    async def run(self):
        await self.ready()
        print("Прямой защищённый канал открыт. Проверяем данные в обе стороны…", flush=True)
        reliable, realtime = await asyncio.gather(self.exchange("reliable", 80, 16384),
                                                  self.exchange("realtime", 100, 256))
        self.channels["reliable"].send(b"DONE")
        await asyncio.wait_for(self.remote_done.wait(), 120)
        # Leave time for the peer's final reliable acknowledgement to arrive.
        await asyncio.sleep(.5)
        routes = self.route()
        passed = (reliable["missing"] == 0 and realtime["received"] > 0 and not self.errors
                  and bool(routes) and all(p["local_type"] != "relay" and p["remote_type"] != "relay" for p in routes))
        return dict(protocol=PROTOCOL, passed=passed, connected=True, quality="stable" if passed else "degraded", scope="connectivity-only-not-gameplay",
                    route=routes, reliable=reliable, realtime=realtime,
                    echoed_bytes=self.echoed, errors=self.errors)


async def main_async(args):
    probe = Probe(args.no_stun, args.test_mode)
    report = dict(passed=False, scope="connectivity-only-not-gameplay")
    try:
        if args.role == "host":
            if Path(args.offer).exists() or Path(args.answer).exists():
                raise ValueError("Папка уже содержит файлы подключения. Для нового теста выберите новую папку")
            session = secrets.token_hex(16)
            probe.attach(probe.pc.createDataChannel("reliable", ordered=True))
            probe.attach(probe.pc.createDataChannel("realtime", ordered=False, maxRetransmits=0))
            await probe.description("offer", session, args.offer)
            print("Отправь другу файл:", str(Path(args.offer).resolve()), flush=True)
            print("Его answer.json положи сюда:", str(Path(args.answer).resolve()), flush=True)
            await wait_file(args.answer, args.wait)
            await probe.remote(read_signal(args.answer, "answer", session, args.test_mode))
        else:
            offer = read_signal(args.offer, "offer", test_mode=args.test_mode)
            if Path(args.answer).exists():
                raise ValueError("Файл ответа уже существует. Выберите новую папку для ответа")
            await probe.remote(offer)
            await probe.description("answer", offer["session"], args.answer)
            print("Отправь хозяину файл:", str(Path(args.answer).resolve()), flush=True)
        report = await probe.run()
        print("ТЕСТ ПРОЙДЕН" if report["passed"] else "СОЕДИНИЛИСЬ, НО СВЯЗЬ МЕДЛЕННАЯ ИЛИ НЕСТАБИЛЬНАЯ", flush=True)
        for name in ("reliable", "realtime"):
            r = report[name]
            print(f"{name}: {r['received']}/{r['sent']}, пинг {r['rtt_median_ms']} мс", flush=True)
    except (TimeoutError, ValueError, OSError, ConnectionError) as exc:
        report["connected"] = probe.was_connected
        report["error"] = str(exc)
        print("ТЕСТ НЕ ПРОЙДЕН:", str(exc), flush=True)
    finally:
        await probe.pc.close()
        report.update(test_mode=args.test_mode, role=args.role, network_mode_source="user-selected-not-automatically-verified")
        write_json(args.report, report)
    return 0 if report["passed"] else 1


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="BrainOut: тест прямой связи, без relay")
    parser.add_argument("role", choices=("host", "join"))
    parser.add_argument("--offer", default="offer.json")
    parser.add_argument("--answer", default="answer.json")
    parser.add_argument("--report", default="report.json")
    parser.add_argument("--wait", type=int, default=600)
    parser.add_argument("--test-mode", choices=("no-vpn", "vpn"), default="no-vpn")
    parser.add_argument("--no-stun", action="store_true", help="Только для локальной проверки")
    args = parser.parse_args()
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

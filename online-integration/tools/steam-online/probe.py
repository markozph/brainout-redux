"""Two-account Steam transport test. Does not launch or modify the game."""
import argparse
import json
import secrets
import statistics
import struct
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path

from steam_transport import Steam, SteamError

HEADER = struct.Struct("!4s16sBII")
MAGIC = b"BRSP"
HELLO, READY, RELIABLE, REALTIME, BULK, DONE, FINISH = range(1, 8)
COUNTS = {RELIABLE: 200, REALTIME: 400, BULK: 128}
SIZES = {RELIABLE: 128, REALTIME: 256, BULK: 16384}
LABELS = {RELIABLE: "reliable", REALTIME: "realtime", BULK: "bulk"}


def packet(session, kind, seq, payload=b""):
    return HEADER.pack(MAGIC, session, kind, seq, zlib.crc32(payload)) + payload


def unpack(data, session):
    if len(data) < HEADER.size:
        return None
    magic, sid, kind, seq, checksum = HEADER.unpack_from(data)
    payload = data[HEADER.size:]
    if magic != MAGIC or sid != session or zlib.crc32(payload) != checksum:
        return None
    return kind, seq, payload


def payload_for(kind, seq):
    return (struct.pack("!II", kind, seq) * ((SIZES[kind]+7)//8))[:SIZES[kind]]


def counts(seen):
    return {LABELS[k]: len(seen[k]) for k in COUNTS}


def exchange(s, role, timeout, report, room=None):
    peer = None
    if role == "host":
        session = secrets.token_bytes(16)
        code = s.create_room(session.hex(), "BrainOut Steam test")
        print("\nКОМНАТА СОЗДАНА. Код:", code, flush=True)
        print("Передайте код другу. Не закрывайте окно. Ожидаю до %d секунд…" % timeout, flush=True)
    else:
        peer, token = s.join_room(room)
        session = bytes.fromhex(token)
        if len(session) != 16:
            raise SteamError("Некорректная версия комнаты.")
        s.send(peer, packet(session, HELLO, 0))
        print("Вошли в Steam-комнату. Проверяю передачу данных…", flush=True)
    seen = {k: set() for k in COUNTS}
    report.update(role=role, stage="waiting_peer", route="steam_selected_not_measured")
    begin = time.monotonic()
    active = None
    sent = {}
    rtts = []
    next_seq = {k: 0 for k in COUNTS}
    finish_at = None
    completed = False
    next_hello = begin + 2
    done_at = None
    while time.monotonic()-begin < timeout:
        now = time.monotonic()
        s.pump()
        members = s.members()
        if peer and peer not in members:
            if completed:
                break
            raise SteamError("Друг покинул Steam-комнату.")
        for remote, data, reliable in s.receive():
            if remote not in members or remote == s.me or (peer and remote != peer):
                continue
            parsed = unpack(data, session)
            if parsed is None:
                continue
            kind, seq, payload = parsed
            if role == "host":
                if kind == HELLO:
                    peer = remote
                    if active is None:
                        active = now
                        report["stage"] = "exchanging"
                        print("Друг подключился. Идёт проверка…", flush=True)
                    s.send(peer, packet(session, READY, 0))
                elif active is not None and kind in COUNTS and seq < COUNTS[kind]:
                    if payload != payload_for(kind, seq) or reliable != (kind != REALTIME):
                        raise SteamError("Повреждённые данные или неверный тип доставки.")
                    seen[kind].add(seq)
                    s.send(peer, packet(session, kind | 128, seq, payload), kind != REALTIME)
                elif active is not None and kind == DONE:
                    s.send(peer, packet(session, DONE | 128, 0, json.dumps(counts(seen)).encode()))
                elif active is not None and kind == FINISH:
                    result = json.loads(payload)
                    report["peer_result"] = result
                    completed = result.get("pass") is True
                    finish_at = now + 1
                    s.send(peer, packet(session, FINISH | 128, 0))
            else:
                if kind == READY and active is None:
                    active = now
                    report["stage"] = "exchanging"
                    print("Канал открыт. Проверяю надёжные пакеты, быстрые пакеты и 2 МиБ данных…", flush=True)
                elif kind & 128 and (kind & 127) in COUNTS:
                    original = kind & 127
                    if (original, seq) not in sent or payload != payload_for(original, seq):
                        raise SteamError("Ответ не совпадает с отправленными данными.")
                    if seq not in seen[original] and original == RELIABLE:
                        rtts.append((now-sent[original, seq])*1000)
                    seen[original].add(seq)
                elif kind == (DONE | 128):
                    report["host_received"] = json.loads(payload)
                    completed = (len(seen[RELIABLE]) == COUNTS[RELIABLE]
                                 and len(seen[BULK]) == COUNTS[BULK]
                                 and len(seen[REALTIME]) > 0)
                    s.send(peer, packet(session, FINISH, 0, json.dumps({"pass": completed, "echoed": counts(seen)}).encode()))
                    finish_at = now + 5
                elif kind == (FINISH | 128):
                    finish_at = now
        if s.failures:
            raise SteamError("Steam сообщил об обрыве сетевой сессии.")
        if role == "join":
            if active is None and now >= next_hello:
                s.send(peer, packet(session, HELLO, 0))
                next_hello = now + 2
            if active is not None and done_at is None:
                # Pace all three classes over ten seconds; do not dump megabytes
                # into Steam's reliable queue and distort realtime measurements.
                elapsed = now-active
                for kind, total in COUNTS.items():
                    target = min(total, int(elapsed * total / 10) + 1)
                    while next_seq[kind] < target:
                        seq = next_seq[kind]
                        s.send(peer, packet(session, kind, seq, payload_for(kind, seq)), kind != REALTIME)
                        sent[kind, seq] = now
                        next_seq[kind] += 1
                reliable_complete = len(seen[RELIABLE]) == COUNTS[RELIABLE] and len(seen[BULK]) == COUNTS[BULK]
                if elapsed >= 12 and reliable_complete or elapsed >= 35:
                    done_at = now
                    s.send(peer, packet(session, DONE, 0))
            if done_at and finish_at is None and now-done_at > 15:
                raise SteamError("Не получен итоговый ответ хоста.")
        if finish_at is not None and now >= finish_at:
            break
        time.sleep(.005)
    report.update(received=counts(seen), expected={LABELS[k]: v for k, v in COUNTS.items()},
                  elapsed_seconds=round(time.monotonic()-begin, 2), passed=completed,
                  stage="complete" if completed else "incomplete")
    if rtts:
        report["reliable_echo_rtt_ms"] = {"median": round(statistics.median(rtts), 1),
                                        "p95": round(sorted(rtts)[int((len(rtts)-1)*.95)], 1)}
    if not completed:
        raise SteamError("Проверка не завершена: друг не подключился или не все данные дошли.")
    print("\nSTEAM_TRANSPORT_PASS — тест обмена пройден.", flush=True)
    print("Это проверка связи, ещё не проверка игрового матча.", flush=True)


def self_test(s, report):
    session = secrets.token_bytes(16)
    s.create_room(session.hex(), "Local verification", public=False)
    assert s.members() == {s.me}, "lobby membership"
    assert s.get_data(s.mm, s.lobby, b"session") == session.hex().encode(), "lobby metadata"
    s.allowed.add(s.me)
    # Steam's self-connection is only an ABI/payload sanity check. It cannot
    # reproduce a two-user route, and unreliable sends while that pipe is
    # connecting may be rejected by the Steam client.
    s.send(s.me, packet(session, RELIABLE, 0, payload_for(RELIABLE, 0)), True)
    seen = set()
    end = time.monotonic()+10
    while time.monotonic() < end and len(seen) < 1:
        s.pump()
        for who, data, reliable in s.receive():
            p = unpack(data, session)
            assert who == s.me and p and p[2] == payload_for(p[0], 0), "payload roundtrip"
            assert reliable == (p[0] != REALTIME), "delivery mode"
            seen.add(p[0])
        time.sleep(.01)
    assert seen == {RELIABLE}, "self messages timeout"
    report.update(stage="local_self_test", passed=True, external_connection_verified=False)
    print("STEAM_LOCAL_SELF_TEST_PASS (не внешний тест)", flush=True)
    # Allow Steam's local pipe to settle before shutdown.
    for _ in range(25):
        s.pump()
        time.sleep(.01)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", choices=["host", "join", "list", "self-test"])
    parser.add_argument("room", nargs="?")
    parser.add_argument("--dll", default=str(Path(__file__).with_name("steam_api64.dll")))
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--reports", default=str(Path(__file__).with_name("reports")))
    args = parser.parse_args()
    report = {"build": "20261202-steam-1", "passed": False, "stage": "initializing",
              "external_connection_verified": False}
    steam = None
    exit_code = 1
    try:
        print("BrainOut — проверка связи через Steam\nОба игрока: Steam запущен, разные аккаунты, BRAIN / OUT в библиотеке.\nRadmin не нужен. Саму игру запускать не надо.", flush=True)
        steam = Steam(args.dll)
        if args.mode is None:
            print("\n1 — Создать комнату\n2 — Войти по коду\n3 — Список тестовых комнат")
            selected = input("Выберите: ").strip()
            args.mode = {"1": "host", "2": "join", "3": "list"}.get(selected)
            if args.mode is None:
                raise SteamError("Неизвестный пункт меню.")
        if args.mode == "self-test":
            self_test(steam, report)
        else:
            if args.mode == "list":
                rooms = steam.list_rooms()
                for r in rooms:
                    print(r["code"], "—", r["name"])
                if not rooms:
                    raise SteamError("Тестовых комнат не найдено. Пусть друг сначала создаст комнату.")
                args.mode = "join"
            if args.mode == "join" and not args.room:
                args.room = input("Код комнаты от друга: ").strip()
            if args.mode == "join" and (not args.room.isdigit() or not 0 < int(args.room) < 2**64):
                raise SteamError("Нужен цифровой код комнаты.")
            exchange(steam, args.mode, args.timeout, report, args.room)
            report["two_account_connection_verified"] = True
        exit_code = 0
    except KeyboardInterrupt:
        report["error"] = "cancelled"
        print("Проверка остановлена.")
    except (SteamError, OSError, ValueError, AssertionError) as exc:
        report["error"] = str(exc)
        print("\nОШИБКА:", exc, flush=True)
    finally:
        if steam:
            report["steam_failures"] = steam.failures
            steam.close()
        folder = Path(args.reports)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ("steam-report-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".json")
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print("Отчёт:", target, flush=True)
    return exit_code


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
        sys.stderr.reconfigure(encoding="utf8")
    sys.exit(main())

"""Small portable console entry point for a two-computer experiment."""
import argparse
import json
import asyncio
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from direct_probe import BUILD
from signal_client import run_online


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("BRAINOUT — ПРОВЕРКА ПРЯМОГО ПОДКЛЮЧЕНИЯ\n")
    print("Версия:", BUILD)
    print("Это отдельный тест связи. Игра и сохранения не меняются.")
    mode = "vpn"
    print("ТЕСТ С SOTA VPN. Включите VPN и оставьте его включённым до конца.")
    print("Radmin должен быть выключен. Проверяем один сеанс с VPN.")
    print("Программа не включает VPN и не проверяет его состояние автоматически.")
    print("1 — Создать комнату\n2 — Подключиться по коду друга\n")
    role = input("Выбери 1 или 2: ").strip()
    if role not in ("1", "2"):
        return 1
    folder = Path(__file__).resolve().parent / "sessions" / mode / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    room = ""
    if role == "2":
        room = input("Введи код комнаты друга: ").strip()
    endpoint = json.loads((Path(__file__).with_name("signaling.json")).read_text(encoding="utf-8"))["server"]
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", str(folder)])
    args = argparse.Namespace(role="host" if role == "1" else "join", room=room,server=endpoint,
        report=str(folder/(mode+"-"+("host" if role=="1" else "join")+"-report.json")),no_stun=False)
    result = asyncio.run(run_online(args))
    print("\nРезультат сохранён:", args.report)
    print("Пришли два отчёта: vpn-host-report.json и vpn-join-report.json.")
    return result


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)

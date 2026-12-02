"""Small portable console entry point for a two-computer experiment."""
import argparse
import asyncio
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from direct_probe import main_async


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("BRAINOUT — ПРОВЕРКА ПРЯМОГО ПОДКЛЮЧЕНИЯ\n")
    print("Это отдельный тест связи. Игра и сохранения не меняются.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-mode", choices=("no-vpn", "vpn"))
    mode = parser.parse_args().test_mode
    if mode is None:
        print("1 — Тест БЕЗ VPN\n2 — Тест С VPN")
        choice = input("Выбери тест 1 или 2: ").strip()
        if choice not in ("1", "2"):
            return 1
        mode = "no-vpn" if choice == "1" else "vpn"
    if mode == "no-vpn":
        print("ТЕСТ БЕЗ VPN. Оба отключите VPN и Radmin; используйте разные сети.")
    else:
        print("ТЕСТ С VPN. Включите нужный VPN и оставьте его включённым до конца.")
        print("Если VPN нужен только одному игроку, второй может остаться без него.")
        print("Оба всё равно выбирают тест С VPN. Если проверяете обычный VPN, отключите Radmin.")
        print("Если проверяете именно Radmin, оставьте его включённым и сообщите об этом.")
    print("Программа не включает VPN и не проверяет его состояние автоматически.")
    print("1 — Создать подключение\n2 — Ответить на файл друга\n")
    role = input("Выбери 1 или 2: ").strip()
    if role not in ("1", "2"):
        return 1
    folder = Path(__file__).resolve().parent / "sessions" / mode / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    offer = folder / "offer.json"
    answer = folder / "answer.json"
    if role == "2":
        offer = Path(input("Перетащи сюда offer.json от друга и нажми Enter: ").strip().strip('"'))
        if not offer.is_file():
            print("Файл не найден")
            return 1
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", str(folder)])
    args = argparse.Namespace(role="host" if role == "1" else "join", offer=str(offer),
        answer=str(answer), report=str(folder/(mode+"-"+("host" if role=="1" else "join")+"-report.json")), no_stun=False, wait=600, test_mode=mode)
    result = asyncio.run(main_async(args))
    print("\nРезультат сохранён:", args.report)
    print("После обоих тестов пришли четыре отчёта: по два от каждого компьютера.")
    return result


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)

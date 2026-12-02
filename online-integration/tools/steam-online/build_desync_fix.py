"""Small verified hotfix for the UDP backlog in Redux 0.2."""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT.parent/'BrainOut-Redux-Steam-Desync-Fix-20261202'
OUT.mkdir(exist_ok=True)
source = ROOT/'tools/mock-backend/services/steam_mux.py'
baseline = ROOT/'build/release-v0.2-corrected/game/backend/services/steam_mux.py'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
shutil.copy2(source, OUT/'steam_mux.py')
(OUT/'manifest.json').write_text(json.dumps({'before': sha(baseline), 'after': sha(source)}, indent=2))
(OUT/'install.py').write_text('''import hashlib, json, os, shutil, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
def install(game):
    game = Path(game).resolve()
    if not (game/'BrainOut.exe').is_file(): raise ValueError('Select the game folder containing BrainOut.exe')
    manifest = json.loads((here/'manifest.json').read_text())
    source = here/'steam_mux.py'
    target = game/'backend/services/steam_mux.py'
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    if sha(source) != manifest['after']: raise ValueError('Damaged hotfix')
    if sha(target) == manifest['after']:
        print('Hotfix already installed. Restart the game.'); return
    if sha(target) != manifest['before']: raise ValueError('Different game version; nothing changed')
    backup = game/'steam-update-backups'/('udp-fix-'+time.strftime('%Y%m%d-%H%M%S'))/'steam_mux.py'
    backup.parent.mkdir(parents=True, exist_ok=False)
    shutil.copy2(target, backup)
    tmp = target.with_name(target.name+'.udp-fix-tmp')
    try:
        shutil.copy2(source, tmp)
        if sha(tmp) != manifest['after']: raise ValueError('Copy verification failed')
        os.replace(tmp, target)
    finally: tmp.unlink(missing_ok=True)
    print('Steam UDP hotfix installed. Restart the game. Backup: '+str(backup))
if __name__ == '__main__':
    try: install(sys.argv[1] if len(sys.argv)>1 else here.parent)
    except Exception as exc:
        print('Install failed: '+str(exc), file=sys.stderr);sys.exit(1)
''', encoding='utf8')
(OUT/'INSTALL.bat').write_bytes(b'@echo off\r\ncd /d "%~dp0"\r\nif not exist "..\\python\\python.exe" (\r\n echo Extract this folder INSIDE the game folder, next to BrainOut.exe.\r\n pause\r\n exit /b 1\r\n)\r\n"..\\python\\python.exe" install.py ".."\r\npause\r\n')
(OUT/'README.txt').write_text('BrainOut Redux 0.2 — исправление задержки Steam\n\n'
    'Установить ОБОИМ игрокам, хозяину и гостю.\n'
    '1. Закройте игру.\n2. Распакуйте папку из архива внутрь папки игры, рядом с BrainOut.exe.\n'
    '3. Откройте INSTALL.bat из этой папки.\n4. Снова запустите BrainOut.exe.\n\n'
    'Заменяется только backend/services/steam_mux.py, резервная копия — steam-update-backups.\n'
    'Радио, игровые файлы, настройки и сохранения не меняются.\n'
    'Исправлено накопление UDP-пакетов при активной игре. Вместо одного пакета за проход\n'
    'адаптер обрабатывает ограниченную пачку в обоих направлениях.\n'
    'Локальный нагрузочный тест с реальными сокетами и отдельным процессом: до исправления\n'
    'задержка до 6360 мс, после — 31–32 мс, 2880/2880 пакетов. Интернет добавляет свою задержку.\n'
    'Полный результат в вашей сети нужно проверить повторной игрой.\n\n'
    'BrainOut Redux — markozph. Исправление подготовлено при помощи OpenAI Codex.\n', encoding='utf8')
archive = OUT.with_suffix('.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for name in ['steam_mux.py','manifest.json','install.py','INSTALL.bat','README.txt']:
        z.write(OUT/name,OUT.name+'/'+name)
archive.with_suffix('.zip.sha256').write_text(sha(archive)+' *'+archive.name+'\n')
print(archive,archive.stat().st_size)

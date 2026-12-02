"""Build only the Steam/LAN overlay; never rebuild unrelated game changes."""
from pathlib import Path
import importlib.util
import json
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT.parent
spec = importlib.util.spec_from_file_location('installer', Path(__file__).with_name('install_update.py'))
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def main():
    output = WORK/'BrainOut-Redux-Steam-Update-20261202'
    output.mkdir(exist_ok=True)
    previous_path = output/'manifest.json'
    previous = json.loads(previous_path.read_text(encoding='utf8')) if previous_path.exists() else {}
    classes = ROOT/'build/steam-game-lab/classes'
    roots = ['com/desertkun/brainout/menu/impl/'+name for name in
             ['HomeHub', 'HubPanel', 'SteamHubMenu', 'LobbyMenu']]
    roots += ['com/desertkun/brainout/client/states/'+name for name in ['CSConnecting', 'CSReconnect']]
    for root in roots:
        if not (classes/(root+'.class')).is_file():
            raise FileNotFoundError('Compile all game classes first: '+root)
    manifest = {'roots': roots, 'files': {}}
    with zipfile.ZipFile(output/'classes.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(classes.rglob('*.class')):
            name = path.relative_to(classes).as_posix()
            if installer.family(name, roots):
                archive.write(path, name)
    manifest['classes_sha256'] = installer.sha((output/'classes.zip').read_bytes())
    new_digest = installer.jar_digest(output/'classes.zip', roots)
    baseline = previous.get('jar_accepted', []) + [installer.jar_digest(WORK/'BrainOut-dev/client/brainout-desktop.jar', roots)]
    manifest['jar_accepted'] = list(dict.fromkeys(d for d in baseline if d != new_digest)) + [new_digest]
    files = {'support/home.py': ROOT/'launcher/home.py', 'README.txt': ROOT/'launcher/README.txt'}
    for name in ['hub', 'lan_visit', 'steam_api', 'steam_mux', 'steam_gateway', 'steam_hub', 'steam_process']:
        files['backend/services/'+name+'.py'] = ROOT/'tools/mock-backend/services'/(name+'.py')
    for rel, source in files.items():
        target = output/'payload'/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        old = WORK/'BrainOut-dev'/rel
        checksum = installer.sha(target.read_bytes())
        prior = previous.get('files', {}).get(rel, {})
        manifest['files'][rel] = {'sha256': checksum, 'required': prior.get('required', old.exists()),
            'accepted': list(dict.fromkeys([checksum]+prior.get('accepted', [])+([installer.sha(old.read_bytes())] if old.exists() else [])))}
    rel = 'python/steam_api64.dll'
    with zipfile.ZipFile(ROOT/'steam/libs/steamworks4j-1.10.0-SNAPSHOT.jar') as archive:
        data = archive.read('steam_api64.dll')
    (output/'payload'/rel).parent.mkdir(parents=True, exist_ok=True)
    (output/'payload'/rel).write_bytes(data)
    manifest['files'][rel] = {'sha256': installer.sha(data), 'required': False, 'accepted': [installer.sha(data)]}
    (output/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf8')
    shutil.copy2(Path(__file__).with_name('install_update.py'), output/'install_update.py')
    shutil.copy2(ROOT/'launcher/README.txt', output/'README.txt')
    (output/'INSTALL.txt').write_text('Обновление Steam + LAN для BrainOut Redux\n\n'
        'Закройте игру. Распакуйте эту папку целиком ВНУТРЬ папки игры (рядом с BrainOut.exe),\n'
        'затем откройте INSTALL.bat из распакованной папки. Ничего устанавливать в Windows не нужно.\n'
        'Обоим игрокам нужна одна версия обновления. Если установщик сообщает Different game version,\n'
        'не заменяйте файлы вручную: нужна сборка, совместимая с вашей версией.\n'
        'После установки запускайте обычный BrainOut.exe. Инструкция по игре — в README.txt.\n\n'
        'Резервная копия: steam-update-backups внутри игры. Для отката при закрытой игре\n'
        'скопируйте из неё client, backend, support и README.txt обратно с заменой.\n'
        'solo-data и настройки не изменяются. Обновление не содержит игровых assets и сохранений.\n', encoding='utf8')
    (output/'INSTALL.bat').write_bytes(b'@echo off\r\ncd /d "%~dp0"\r\nif not exist "..\\python\\python.exe" (\r\n echo Extract this update folder inside the game folder, next to BrainOut.exe.\r\n pause\r\n exit /b 1\r\n)\r\n"..\\python\\python.exe" install_update.py ".."\r\npause\r\n')
    archive = str(output)+'.zip'
    names = ['classes.zip', 'manifest.json', 'install_update.py', 'README.txt', 'INSTALL.txt', 'INSTALL.bat']
    names += ['payload/'+rel for rel in manifest['files']]
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        for name in names:
            package.write(output/name, output.name+'/'+name)
    print(archive)


if __name__ == '__main__':
    main()

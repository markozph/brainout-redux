"""Redux v0.2: verified v0.1 distribution plus only the online integration."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'build/release-v0.2'
BASE = ROOT/'build/release-v0.1/BrainOut-v0.1-Windows.zip'
GAME = OUT/'game'
EXPECTED = 'c5f0c8874b525d95de4ee7e8bb2135fab8b4d3950de5dd9adaaf5f88278788d3'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage():
    assert sha(BASE) == EXPECTED, 'Unexpected v0.1 baseline'
    if GAME.exists():
        raise FileExistsError('Staging already exists; preserve it and use --archive after testing.')
    GAME.mkdir(parents=True)
    with zipfile.ZipFile(BASE) as archive:
        archive.extractall(GAME)
    replacements = {'README.txt': ROOT/'launcher/README.txt', 'support/home.py': ROOT/'launcher/home.py'}
    for name in ['hub', 'lan_visit', 'steam_api', 'steam_mux', 'steam_gateway', 'steam_hub', 'steam_process']:
        replacements['backend/services/'+name+'.py'] = ROOT/'tools/mock-backend/services'/(name+'.py')
    for rel, source in replacements.items():
        shutil.copy2(source, GAME/rel)
    with zipfile.ZipFile(ROOT/'steam/libs/steamworks4j-1.10.0-SNAPSHOT.jar') as archive:
        (GAME/'python/steam_api64.dll').write_bytes(archive.read('steam_api64.dll'))
    (GAME/'.brainout-release').write_text('v0.2', encoding='ascii')
    roots = json.loads((ROOT.parent/'BrainOut-Redux-Steam-Update-20261202/manifest.json').read_text())['roots']
    def replaced(name):
        return any(name==r+'.class' or name.startswith(r+'$') and name.endswith('.class') for r in roots)
    target = GAME/'client/brainout-desktop.jar'
    tmp = target.with_suffix('.new')
    with zipfile.ZipFile(target) as src, zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            if not replaced(info.filename): dst.writestr(info, src.read(info))
        for path in (OUT/'classes').rglob('*.class'):
            rel = path.relative_to(OUT/'classes').as_posix()
            assert replaced(rel), rel
            dst.write(path, rel)
        for name in ['icon-dummy-add.png', 'icon-dummy-remove.png', 'icon-update.png']:
            dst.write(ROOT/'client/src/main/resources/hub-icons'/name, 'hub-icons/'+name)
    tmp.replace(target)
    print('RELEASE_STAGED', GAME, flush=True)


def archive():
    # Stage contains only distribution files from v0.1 and this explicit overlay.
    expected = set(zipfile.ZipFile(BASE).namelist()) | {'python/steam_api64.dll'}
    expected |= {'backend/services/'+n+'.py' for n in ['steam_api','steam_mux','steam_gateway','steam_hub','steam_process']}
    actual = {p.relative_to(GAME).as_posix() for p in GAME.rglob('*') if p.is_file()}
    # Ignore Python's disposable import cache created by package verification.
    actual = {n for n in actual if '__pycache__' not in n.split('/')}
    assert actual == expected, (actual-expected, expected-actual)
    path = OUT/'BrainOut-v0.2-Windows.zip'
    changed = []
    with zipfile.ZipFile(BASE) as before, zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as result:
        for rel in sorted(actual):
            data = (GAME/rel).read_bytes()
            if rel not in before.namelist() or data != before.read(rel): changed.append(rel)
            result.writestr(rel, data)
    allowed = {'README.txt','.brainout-release','support/home.py','client/brainout-desktop.jar', 'python/steam_api64.dll'}
    allowed |= {'backend/services/'+n+'.py' for n in ['hub','lan_visit','steam_api','steam_mux','steam_gateway','steam_hub','steam_process']}
    assert set(changed)==allowed, changed
    with zipfile.ZipFile(path) as result:
        assert result.testzip() is None
        assert result.read('README.txt') == (ROOT/'launcher/README.txt').read_bytes()
        assert 'markozph/brainout-redux' in result.read('support/release_update.py').decode()
        assert not any(n.startswith(('solo-data/', 'logs/')) or n.endswith(('.log', '.env', '.pyc')) for n in result.namelist())
    (OUT/'SHA256SUMS.txt').write_text(sha(path)+' *'+path.name+'\n', encoding='ascii')
    (OUT/'manifest.json').write_text(json.dumps({'baseline_sha256': EXPECTED, 'changed': changed,
        'sha256': sha(path), 'size': path.stat().st_size}, indent=2), encoding='utf8')
    print('RELEASE_ARCHIVE_VERIFIED', path, path.stat().st_size, flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--archive', action='store_true')
    args = p.parse_args()
    archive() if args.archive else stage()

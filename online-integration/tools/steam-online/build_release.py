"""Package the complete current Redux runtime, not the old release binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[2]
VERSION = 'v1.2.2'
OUT = ROOT/('build/release-'+VERSION)
BASE = ROOT/'build/release-v0.1/BrainOut-v0.1-Windows.zip'
LIVE = ROOT.parent/'BrainOut-dev'
GAME = OUT/'game'
EXPECTED = 'c5f0c8874b525d95de4ee7e8bb2135fab8b4d3950de5dd9adaaf5f88278788d3'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage():
    assert sha(BASE) == EXPECTED, 'Unexpected distribution layout'
    if GAME.exists():
        raise FileExistsError('Staging already exists; preserve it and use --archive after testing.')
    GAME.mkdir(parents=True)
    with zipfile.ZipFile(BASE) as archive:
        names = {n for n in archive.namelist() if not n.endswith('/')}
    # Only game distribution locations; never profiles, settings, logs or backups.
    for folder, pattern in [('backend', '*.py'), ('backend/services', '*.py'),
                            ('support', '*.py'), ('server/maps', '*.map'),
                            ('server', '*.json'), ('server', '*.xml'), ('server', '*.shuffle'),
                            ('client/packages', '*.zip'), ('server/packages', '*.zip')]:
        names.update(p.relative_to(LIVE).as_posix() for p in (LIVE/folder).glob(pattern))
    names.add('python/steam_api64.dll')
    files = {}
    for rel in sorted(names):
        source = LIVE/rel
        if rel == 'README.txt': source = ROOT/'launcher/README.txt'
        if rel == 'client/brainout-desktop.jar' and (LIVE/(rel+'.radio-update')).exists():
            source = LIVE/(rel+'.radio-update')
        dest = GAME/rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel == '.brainout-release':
            dest.write_text(VERSION, encoding='ascii')
        else:
            assert source.is_file(), 'Missing current runtime file: '+rel
            shutil.copy2(source, dest)
            assert sha(source) == sha(dest), 'Runtime changed during snapshot: '+rel
        files[rel] = sha(dest)
    # Evidence from the last radio installation in the requested chat.
    radio = json.loads((ROOT/'build/radio-home-installed.json').read_text())
    prior = ROOT.parent/'gameplay-backup-20261115/radio-home-v24/client/brainout-desktop.jar'
    assert sha(prior) == radio['client/brainout-desktop.jar']
    with zipfile.ZipFile(prior) as before, zipfile.ZipFile(GAME/'client/brainout-desktop.jar') as after:
        radio_names = [n for n in before.namelist() if any(part in n for part in
            ['/HubRadio', '/Radio', '/MusicManager', '/MusicListEffectData'])]
        assert radio_names
        assert all(before.read(n)==after.read(n) for n in radio_names), 'Latest radio classes were lost'
    assert files['backend/services/radio.py'] == radio['backend/services/radio.py']
    assert files['server/maps/lobby.map'] == radio['server/maps/lobby.map']
    (OUT/'runtime-snapshot.json').write_text(json.dumps({'files': files, 'radio_entries_verified': radio_names,
        'source': 'current installed Redux; latest radio verified against radio-home-installed.json'}, indent=2), encoding='utf8')
    print('CURRENT_RUNTIME_AND_LATEST_RADIO_STAGED', len(files), len(radio_names), flush=True)


def archive():
    files = json.loads((OUT/'runtime-snapshot.json').read_text())['files']
    path = OUT/('BrainOut-'+VERSION+'-Windows.zip')
    changed = []
    with zipfile.ZipFile(BASE) as before, zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as result:
        for rel, digest in sorted(files.items()):
            assert sha(GAME/rel) == digest, 'Tested runtime changed: '+rel
            data = (GAME/rel).read_bytes()
            if rel not in before.namelist() or data != before.read(rel): changed.append(rel)
            result.writestr(rel, data)
    with zipfile.ZipFile(path) as result:
        assert result.testzip() is None
        assert set(result.namelist()) == set(files)
        assert result.read('README.txt') == (ROOT/'launcher/README.txt').read_bytes()
        assert 'markozph/brainout-redux' in result.read('support/release_update.py').decode()
        assert not any(n.startswith(('solo-data/', 'logs/')) or n.endswith(('.log', '.env', '.pyc')) for n in result.namelist())
        for name, digest in files.items():
            assert hashlib.sha256(result.read(name)).hexdigest() == digest, name
    (OUT/'SHA256SUMS.txt').write_text(sha(path)+' *'+path.name+'\n', encoding='ascii')
    (OUT/'manifest.json').write_text(json.dumps({'layout_baseline_sha256': EXPECTED, 'changed': changed,
        'runtime_snapshot': 'runtime-snapshot.json', 'sha256': sha(path), 'size': path.stat().st_size}, indent=2), encoding='utf8')
    print('COMPLETE_CURRENT_RUNTIME_ARCHIVED', path, path.stat().st_size, flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--archive', action='store_true')
    p.add_argument('--source', type=Path, help='Actual current installed game; required when staging')
    p.add_argument('--version', default=VERSION)
    args = p.parse_args()
    VERSION=args.version
    OUT=ROOT/('build/release-'+VERSION)
    GAME=OUT/'game'
    if not args.archive and args.source is None:p.error('--source must point to the current installed game')
    if args.source:LIVE=args.source.resolve()
    archive() if args.archive else stage()

"""Apply a narrow, verified overlay to an existing Redux folder; keep backups."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import zipfile

PACKAGE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def family(name, roots):
    return any(name == root+'.class' or name.startswith(root+'$') and name.endswith('.class') for root in roots)


def jar_digest(path, roots):
    with zipfile.ZipFile(path) as archive:
        parts = [name.encode()+b'\0'+archive.read(name) for name in sorted(archive.namelist()) if family(name, roots)]
    return sha(b'\0'.join(parts))


def install(game):
    game = Path(game).resolve()
    manifest = json.loads((PACKAGE/'manifest.json').read_text(encoding='utf8'))
    if not (game/'BrainOut.exe').is_file():
        raise ValueError('Select the game folder containing BrainOut.exe.')
    targets = {}
    for rel, item in manifest['files'].items():
        source, target = PACKAGE/'payload'/rel, game/rel
        if sha(source.read_bytes()) != item['sha256']:
            raise ValueError('Damaged update: '+rel)
        if target.exists() and sha(target.read_bytes()) not in item['accepted']:
            raise ValueError('Different game version or modified file: '+rel+'; nothing changed.')
        if not target.exists() and item['required']:
            raise ValueError('Missing game file: '+rel)
        targets[rel] = source
    jars = ['client/brainout-desktop.jar']
    if (game/(jars[0]+'.radio-update')).exists():
        jars.append(jars[0]+'.radio-update')
    for rel in jars:
        if jar_digest(game/rel, manifest['roots']) not in manifest['jar_accepted']:
            raise ValueError('Different client version: '+rel+'; nothing changed.')
    with zipfile.ZipFile(PACKAGE/'classes.zip') as archive:
        overlay = {item.filename: archive.read(item) for item in archive.infolist()}
    if sha((PACKAGE/'classes.zip').read_bytes()) != manifest['classes_sha256']:
        raise ValueError('Damaged class archive.')
    backup = game/'steam-update-backups'/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns())[-6:])
    backup.mkdir(parents=True, exist_ok=False)
    changed = []
    new_files = []
    try:
        for rel in [*jars, *targets]:
            target = game/rel
            old = backup/rel
            if target.exists():
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, old)
            else:
                new_files.append(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name+'.steam-tmp')
            try:
                if rel in jars:
                    with zipfile.ZipFile(target) as src, zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED) as dst:
                        for item in src.infolist():
                            if not family(item.filename, manifest['roots']):
                                dst.writestr(item, src.read(item))
                        for name, data in overlay.items():
                            dst.writestr(name, data)
                    if jar_digest(tmp, manifest['roots']) != manifest['jar_accepted'][-1]:
                        raise ValueError('Client verification failed.')
                else:
                    shutil.copy2(targets[rel], tmp)
                os.replace(tmp, target)
                changed.append(rel)
            finally:
                tmp.unlink(missing_ok=True)
        (backup/'new-files.json').write_text(json.dumps(new_files, indent=2), encoding='utf8')
    except Exception:
        for rel in reversed(changed):
            if rel in new_files:
                (game/rel).unlink(missing_ok=True)
            else:
                shutil.copy2(backup/rel, game/rel)
        raise
    print('Steam + LAN update installed. Backup: '+str(backup))
    return backup


if __name__ == '__main__':
    try:
        install(sys.argv[1] if len(sys.argv)>1 else PACKAGE.parent)
    except Exception as exc:
        print('Update failed: '+str(exc), file=sys.stderr)
        sys.exit(1)

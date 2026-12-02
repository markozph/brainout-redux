"""Install the verified narrow overlay, with per-file guards and rollback."""
from pathlib import Path
import json
import os
import shutil
import time

from build import OUT, ROOT, sha


def main():
    report=json.loads((OUT/'overlay.json').read_text(encoding='utf8'))
    game=Path(report['game']).resolve();stage=OUT/'game'
    if not (OUT/'verified.json').is_file():raise RuntimeError('Run the game checks before installation.')
    verified=json.loads((OUT/'verified.json').read_text(encoding='utf8'))
    if verified['overlay_sha256'] != sha(OUT/'overlay.json'):raise RuntimeError('Overlay changed since verification.')
    for rel,item in report['files'].items():
        target=game/rel
        if (sha(target) if target.exists() else None)!=item['before']:raise RuntimeError('Game changed since build: '+rel)
        if sha(stage/rel)!=item['after']:raise RuntimeError('Build changed since verification: '+rel)
    for rel in ('client/brainout-desktop.jar.radio-update','server/brainout-server.jar.radio-update'):
        if (game/rel).exists():raise RuntimeError('Pending update: restart and rebuild first.')
    baseline=json.loads((ROOT/'build/release-v1.2.1/runtime-snapshot.json').read_text(encoding='utf8'))['files']
    unchanged={rel:sha(game/rel) for rel in baseline if rel not in report['files'] and (game/rel).exists()}
    backup=game/'server-lobby-backups'/time.strftime('%Y%m%d-%H%M%S')
    backup.mkdir(parents=True,exist_ok=False)
    changed=[]
    try:
        for rel,item in report['files'].items():
            target=game/rel;old=backup/rel
            if target.exists():old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,old)
            target.parent.mkdir(parents=True,exist_ok=True)
            tmp=target.with_suffix('.lobby-tmp')
            shutil.copy2(stage/rel,tmp);os.replace(tmp,target);changed.append(rel)
        assert all(sha(game/rel)==item['after'] for rel,item in report['files'].items())
        assert all(sha(game/rel)==digest for rel,digest in unchanged.items())
    except Exception:
        for rel in reversed(changed):
            if (backup/rel).exists():shutil.copy2(backup/rel,game/rel)
            else:(game/rel).unlink(missing_ok=True)
        raise
    result=dict(game=str(game),backup=str(backup),files=report['files'],unchanged_runtime=len(unchanged))
    (backup/'installation.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    (OUT/'installed.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print('INSTALLED',game,'UNCHANGED_RUNTIME',len(unchanged),'BACKUP',backup)


if __name__=='__main__':main()

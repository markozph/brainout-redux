"""Compile a narrow overlay against the user's current game; preserve other entries."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/server-browser'
JAVA=ROOT.parent/'tools/jdk-17.0.21+9/bin'
CLIENT=['menu/impl/'+n for n in ('HomeHub','SteamHubMenu','ServerLobbyMenu','LobbyMenu','ExitMenu')]
CLIENT+=['client/ClientController','client/states/CSGame','client/states/CSReconnect','client/states/CSConnecting',
         'components/my/MyPlayerComponent','data/AimCursorCollision','data/WorldVisibility',
         'data/components/ActiveStatsComponentData','data/components/PlayerStatsComponentData']
SERVER=['server/http/ReduxAdminHandler','server/http/ContentHttpServer','client/ClientList','client/PlayerHandlers']
SERVER+=['data/components/ServerPlayerColliderComponentData']
PREFIX='com/desertkun/brainout/'
BACKEND=['game','hub','server_lobby','steam_api','steam_hub','steam_gateway','steam_process']


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def family(name,roots):return any(name==r+'.class' or name.startswith(r+'$') and name.endswith('.class') for r in roots)


def overlay(source,target,roots):
    roots=[PREFIX+r for r in roots]
    classes={p.relative_to(OUT/'classes').as_posix():p.read_bytes() for p in (OUT/'classes').rglob('*.class')
             if family(p.relative_to(OUT/'classes').as_posix(),roots)}
    temporary=target.with_suffix('.lobby-tmp')
    with zipfile.ZipFile(source) as src,zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            if not family(info.filename,roots):dst.writestr(info,src.read(info))
        for name,data in classes.items():dst.writestr(name,data)
    with zipfile.ZipFile(source) as old,zipfile.ZipFile(temporary) as new:
        assert new.testzip() is None
        old_names={n for n in old.namelist() if not family(n,roots)}
        assert {n for n in new.namelist() if not family(n,roots)}==old_names
        assert all(old.read(n)==new.read(n) for n in old_names)
    os.replace(temporary,target)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('game',type=Path);args=parser.parse_args()
    game=args.game.resolve();OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'classes').mkdir(exist_ok=True)
    for old in (OUT/'classes').rglob('*.class'): old.unlink()
    for kind,jar,roots in [('client','client/brainout-desktop.jar',CLIENT),('server','server/brainout-server.jar',SERVER)]:
        subprocess.run([str(JAVA/'javac.exe'),'-encoding','UTF-8','-cp',str(game/jar),'-sourcepath',str(OUT/'empty'),
                        '-d',str(OUT/'classes')]+[str(ROOT/kind/'src'/(PREFIX+r+'.java')) for r in roots],check=True)
    harness=OUT/'harness';harness.mkdir(exist_ok=True)
    subprocess.run([str(JAVA/'javac.exe'),'-encoding','UTF-8','-cp',str(OUT/'classes')+';'+str(game/'client/brainout-desktop.jar'),
                    '-d',str(harness),str(ROOT/'tools/steam-online/SteamGameSmoke.java'),str(ROOT/'tools/steam-online/ActionFixChecks.java')],check=True)
    stage=OUT/'game';stage.mkdir(exist_ok=True)
    def link(source,target):
        try:os.link(source,target)
        except OSError:shutil.copy2(source,target)
    for directory in ('client','server','python'):
        if (stage/directory).exists():
            # Rebuilds refresh only overlay files; use a unique lab on the first invocation.
            pass
        else:shutil.copytree(game/directory,stage/directory,copy_function=link,
                            ignore=shutil.ignore_patterns('profiles','__pycache__','*.log','*.radio-update','settings.json'))
    for source in (game/'backend').rglob('*'):
        if source.is_file() and '__pycache__' not in source.parts and source.suffix not in ('.log','.pyc'):
            target=stage/source.relative_to(game)
            if not target.exists():
                target.parent.mkdir(parents=True,exist_ok=True);link(source,target)
    payload={}
    for rel,roots in [('client/brainout-desktop.jar',CLIENT),('server/brainout-server.jar',SERVER)]:
        overlay(game/rel,stage/rel,roots);payload[rel]=dict(before=sha(game/rel),after=sha(stage/rel))
    for name in BACKEND:
        rel='backend/services/'+name+'.py';source=ROOT/'tools/mock-backend/services'/(name+'.py')
        target=stage/rel;target.parent.mkdir(parents=True,exist_ok=True)
        temporary=target.with_suffix('.tmp');shutil.copy2(source,temporary);os.replace(temporary,target)
        payload[rel]=dict(before=sha(game/rel) if (game/rel).exists() else None,after=sha(target))
    (OUT/'overlay.json').write_text(json.dumps(dict(game=str(game),files=payload),indent=2),encoding='utf8')
    print('OVERLAY_PRESERVES_ALL_OTHER_JAR_ENTRIES',flush=True)
    print(stage)


if __name__=='__main__':main()

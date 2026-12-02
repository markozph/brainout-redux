"""Exercise the shipped 1.2.1 updater against the complete 1.2.2 archive."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/release-v1.2.2'
OLD=ROOT/'build/release-v1.2.1/game'
ARCHIVE=OUT/'BrainOut-v1.2.2-Windows.zip'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def link(source,target):
    try:os.link(source,target)
    except OSError:shutil.copy2(source,target)


def main():
    sys.stdout.reconfigure(encoding='utf8')
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf8'))
    files=json.loads((OUT/'runtime-snapshot.json').read_text(encoding='utf8'))['files']
    assert sha(ARCHIVE)==manifest['sha256']
    spec=importlib.util.spec_from_file_location('v121_updater',OLD/'support/release_update.py')
    updater=importlib.util.module_from_spec(spec);spec.loader.exec_module(updater)
    assert updater.REPO=='markozph/brainout-redux'
    updater.release_info=lambda current:dict(tag_name='v1.2.2',assets=[dict(name=ARCHIVE.name,
        digest='sha256:'+manifest['sha256'],size=manifest['size'],browser_download_url='https://github.com/markozph/brainout-redux/releases/download/v1.2.2/'+ARCHIVE.name)])
    updater.download_asset=lambda asset,target:shutil.copy2(ARCHIVE,target)
    for variant in ('normal','local-jar-change'):
        target=(OUT/'updater-check'/variant).resolve()
        assert target.is_relative_to(OUT.resolve()) and not target.exists()
        shutil.copytree(OLD,target,copy_function=link)
        saved={'solo-data/TestPlayer/profile.json':b'{"name":"TestPlayer","test_progress":123}',
               'client/settings.json':b'{"volume":0.37,"test_setting":true}',
               'server/profiles/test.json':b'{"keep":true}'}
        for rel,data in saved.items():
            path=target/rel;assert not path.exists();path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        if variant=='local-jar-change':
            previous=target/'.brainout-local-base/client/brainout-desktop.jar'
            previous.parent.mkdir(parents=True);shutil.copy2(OLD/'client/brainout-desktop.jar',previous)
            jar=target/'client/brainout-desktop.jar';temp=jar.with_suffix('.local-test')
            with zipfile.ZipFile(jar) as src,zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as dst:
                for info in src.infolist():dst.writestr(info,src.read(info))
                dst.writestr('redux-local-preservation-check.txt',b'local edit must survive')
            os.replace(temp,jar)
        assert updater.prepare(target)==2
        updater.apply(target)
        assert (target/'.brainout-release').read_text()=='v1.2.2'
        for rel,digest in files.items():
            if variant=='local-jar-change' and rel=='client/brainout-desktop.jar':
                with zipfile.ZipFile(target/rel) as actual,zipfile.ZipFile(OUT/'game'/rel) as expected:
                    assert set(actual.namelist())==set(expected.namelist())|{'redux-local-preservation-check.txt'}
                    assert all(actual.read(n)==expected.read(n) for n in expected.namelist())
                    assert actual.read('redux-local-preservation-check.txt')==b'local edit must survive'
            else:assert sha(target/rel)==digest,rel
        assert all((target/rel).read_bytes()==data for rel,data in saved.items())
        print('V121_TO_V122_UPDATER_PASS',variant,len(files),flush=True)
    (OUT/'updater-verified.json').write_text(json.dumps(dict(old_version='v1.2.1',new_version='v1.2.2',
        files=len(files),sha256=manifest['sha256'],profile_and_settings_preserved=True,local_jar_edit_preserved=True),indent=2),encoding='utf8')


if __name__=='__main__':main()

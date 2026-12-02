"""Update the existing release ID to 1.2.1 with the integrated full archive."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from publish_release import ProgressFile

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/release-v1.2.1'
REPO='markozph/brainout-redux'
RELEASE=466287288
VERSION='v1.2.1'


def git(*args,data=None,env=None):
    return subprocess.run(['git',*args],cwd=ROOT,input=data,capture_output=True,check=True,env=env).stdout.decode().strip()


def main():
    assert 'V02_TO_V121_FULL_UPDATER_APPLY_AND_PROFILE_PRESERVATION_PASS' in (OUT/'updater-check.log').read_text()
    manifest=json.loads((OUT/'manifest.json').read_text())
    snapshot=json.loads((OUT/'runtime-snapshot.json').read_text())['files']
    previous=json.loads((ROOT/'build/release-v0.2-corrected/runtime-snapshot.json').read_text())['files']
    assert {n for n in set(snapshot)|set(previous) if snapshot.get(n)!=previous.get(n)}=={'.brainout-release','README.txt','backend/services/steam_mux.py'}
    archive=OUT/'BrainOut-v1.2.1-Windows.zip'
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==manifest['sha256']
    assert snapshot['backend/services/steam_mux.py']==hashlib.sha256((ROOT/'tools/mock-backend/services/steam_mux.py').read_bytes()).hexdigest()
    token=dict(l.split('=',1) for l in git('credential','fill',data=b'protocol=https\nhost=github.com\n\n').splitlines() if '=' in l)['password']
    def api(path,method='GET',value=None):
        url=path if path.startswith('https://') else 'https://api.github.com/repos/'+REPO+path
        headers={'Authorization':'Bearer '+token,'User-Agent':'Redux-Integrated-Hotfix','Accept':'application/vnd.github+json'}
        if isinstance(value,Path):
            data=ProgressFile(value);headers.update({'Content-Type':'application/octet-stream','Content-Length':str(data.size)})
        else:
            data=json.dumps(value).encode() if value is not None else None;headers['Content-Type']='application/json'
        try:
            with urllib.request.urlopen(urllib.request.Request(url,data=data,method=method,headers=headers),timeout=600) as response:
                raw=response.read();return json.loads(raw) if raw else None
        finally:
            if isinstance(data,ProgressFile):data.file.close()

    before=api('/releases/'+str(RELEASE));assert before['tag_name']=='v0.2'
    ids_before={r['id'] for r in api('/releases')}
    stable=api('/releases/tags/v0.1');stable_tag=api('/git/ref/tags/v0.1')
    (OUT/'release-before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2),encoding='utf8')
    for path in ['/releases/tags/'+VERSION,'/git/ref/tags/'+VERSION]:
        try:api(path)
        except urllib.error.HTTPError as error:
            if error.code!=404:raise
        else:raise RuntimeError('Version already exists: '+path)
    # Verify a local backup of every obsolete asset before replacing the list.
    for asset in before['assets']:
        if asset['name'] in ['BrainOut-v0.2-Windows.zip','SHA256SUMS.txt']:
            local=ROOT/'build/release-v0.2-corrected'/asset['name']
        else:local=ROOT.parent/asset['name']
        assert local.is_file(),asset['name']
        assert 'sha256:'+hashlib.sha256(local.read_bytes()).hexdigest()==asset['digest'],asset['name']
    parent=api('/git/ref/heads/fix/steam-udp-backlog-20261202')['object']['sha']
    env=dict(os.environ,GIT_INDEX_FILE=str(OUT/'publish.index'),GIT_AUTHOR_NAME='markozph',
        GIT_AUTHOR_EMAIL='349534636+markozph@users.noreply.github.com',GIT_COMMITTER_NAME='markozph',
        GIT_COMMITTER_EMAIL='349534636+markozph@users.noreply.github.com')
    git('read-tree',parent,env=env)
    content={}
    for path in ['launcher/README.txt','tools/steam-online/build_release.py','tools/steam-online/RELEASE-v1.2.1.md']:
        content['online-integration/'+path]=(ROOT/path).read_bytes()
    content['online-integration/runtime-v1.2.1.json']=(OUT/'runtime-snapshot.json').read_bytes()
    content['README.md']=('# BrainOut Redux\n\n'
        'Полная версия **1.2.1** включает исправление рассинхрона Steam, актуальное радио, багфиксы и карты. Отдельный хотфикс не нужен.\n\n'
        '## Установка и обновление\n\n'
        'Скачайте `BrainOut-v1.2.1-Windows.zip` из [текущего релиза](https://github.com/markozph/brainout-redux/releases/tag/v1.2.1), распакуйте и запустите `BrainOut.exe`. '
        'Java и Python уже входят в архив. С версии 0.2 можно обновиться кнопкой в хабе; `solo-data` сохраняется. Обновиться должны хозяин и гости.\n\n'
        '«LAN-подключение» — прежний LAN/Radmin. «Серверы Steam» — хозяин открывает свой хаб, друг выбирает комнату в списке. '
        'После закрытия комнаты Steam-процесс завершается и статус «В игре» снимается.\n\n'
        'Подробности: [1.2.1](online-integration/tools/steam-online/RELEASE-v1.2.1.md). '
        'Исходники изменённых компонентов и тестов находятся в `online-integration` (это не полный исходный проект игры). '
        'Состав runtime проверен по [манифесту](online-integration/runtime-v1.2.1.json).\n\n'
        '## Автор\n\nmarkozph. Разработка при помощи OpenAI Codex. Исходная игра — desertkun, [MIT](LICENSE).\n').encode('utf8')
    for name,data in content.items():
        blob=git('hash-object','-w','--stdin',data=data)
        git('update-index','--add','--cacheinfo','100644,'+blob+','+name,env=env)
    tree=git('write-tree',env=env)
    commit=git('commit-tree',tree,'-p',parent,data=b'Bundle the Steam UDP hotfix into complete Redux 1.2.1\n',env=env)
    uploaded=[]
    for path,name in [(archive,archive.name),(OUT/'SHA256SUMS.txt','SHA256SUMS-v1.2.1.txt')]:
        asset=api(before['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(name),'POST',path)
        assert asset['digest']=='sha256:'+hashlib.sha256(path.read_bytes()).hexdigest()
        uploaded.append(asset)
        (OUT/'uploaded.json').write_text(json.dumps({'commit':commit,'assets':uploaded},indent=2))
        print('ASSET_VERIFIED',name,flush=True)
    git('push','--atomic','https://github.com/'+REPO+'.git',commit+':refs/heads/release/'+VERSION,commit+':refs/tags/'+VERSION)
    # PATCH the same release; never POST /releases.
    updated=api('/releases/'+str(RELEASE),'PATCH',dict(tag_name=VERSION,target_commitish=commit,
        name='BrainOut Redux 1.2.1 — исправление рассинхрона Steam',
        body=(ROOT/'tools/steam-online/RELEASE-v1.2.1.md').read_text(encoding='utf8'),make_latest='true'))
    assert updated['id']==RELEASE and updated['tag_name']==VERSION
    # The new full archive is uploaded and verified before old attachments leave.
    for asset in before['assets']:api('/releases/assets/'+str(asset['id']),'DELETE')
    api('/releases/assets/'+str(uploaded[1]['id']),'PATCH',{'name':'SHA256SUMS.txt'})
    final=api('/releases/'+str(RELEASE))
    assert {a['name'] for a in final['assets']}=={archive.name,'SHA256SUMS.txt'}
    assert {r['id'] for r in api('/releases')}==ids_before
    assert api('/releases/latest')['id']==RELEASE
    after=api('/releases/tags/v0.1')
    assert stable['body']==after['body'] and stable['id']==after['id']
    assert [(a['id'],a['digest']) for a in stable['assets']]==[(a['id'],a['digest']) for a in after['assets']]
    assert stable_tag['object']==api('/git/ref/tags/v0.1')['object']
    result=dict(url=final['html_url'],id=RELEASE,tag=VERSION,commit=commit,
        sha256=manifest['sha256'],size=manifest['size'],same_release=True,release_count_unchanged=True)
    (OUT/'published.json').write_text(json.dumps(result,indent=2))
    print('EXISTING_RELEASE_UPDATED',json.dumps(result),flush=True)


if __name__=='__main__':main()

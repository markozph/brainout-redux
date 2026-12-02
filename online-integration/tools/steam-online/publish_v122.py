"""Replace the existing 1.2.1 release, preserving its ID and all other releases."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from publish_release import ProgressFile

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/release-v1.2.2'
REPO='markozph/brainout-redux'
TAG='v1.2.2'
RELEASE=466287288


def git(*args,data=None,env=None):
    return subprocess.run(['git',*args],cwd=ROOT,input=data,capture_output=True,check=True,env=env).stdout.decode().strip()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    verification=json.loads((OUT/'updater-verified.json').read_text(encoding='utf8'))
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf8'))
    assert verification['sha256']==manifest['sha256'] and verification['local_jar_edit_preserved']
    archive=OUT/'BrainOut-v1.2.2-Windows.zip';assert sha(archive)==manifest['sha256']
    token=dict(line.split('=',1) for line in git('credential','fill',data=b'protocol=https\nhost=github.com\n\n').splitlines() if '=' in line)['password']
    def api(path,method='GET',value=None):
        url=path if path.startswith('https://') else 'https://api.github.com/repos/'+REPO+path
        headers={'Authorization':'Bearer '+token,'User-Agent':'BrainOut-Redux-1.2.2','Accept':'application/vnd.github+json'}
        if isinstance(value,Path):
            data=ProgressFile(value);headers.update({'Content-Type':'application/octet-stream','Content-Length':str(data.size)})
        else:
            data=json.dumps(value).encode() if value is not None else None;headers['Content-Type']='application/json'
        try:
            with urllib.request.urlopen(urllib.request.Request(url,data=data,method=method,headers=headers),timeout=600) as response:
                raw=response.read();return json.loads(raw) if raw else None
        finally:
            if isinstance(data,ProgressFile):data.file.close()
    before=json.loads((OUT/'remote-before.json').read_text(encoding='utf8'))
    release=api('/releases/'+str(RELEASE))
    assert release['tag_name']=='v1.2.1' and not release['draft'] and not release['prerelease']
    assert [(a['id'],a['digest']) for a in release['assets']]==[(a['id'],a['digest']) for a in before['release']['assets']]
    stable=api('/releases/tags/v0.1');stable_tag=api('/git/ref/tags/v0.1')
    release_ids={r['id'] for r in api('/releases')}
    parent=api('/git/ref/tags/v1.2.1')['object']['sha']
    assert parent==before['old_tag']['object']['sha']
    main_ref=before['default_branch'];main_head=api('/git/ref/heads/'+main_ref)['object']['sha']
    assert main_head==before['main']['object']['sha']
    for path in ['/releases/tags/'+TAG,'/git/ref/tags/'+TAG,'/git/ref/heads/release/'+TAG]:
        try:api(path)
        except urllib.error.HTTPError as error:
            if error.code!=404:raise
        else:raise RuntimeError('Target already exists: '+path)
    for asset in release['assets']:
        local=ROOT/'build/release-v1.2.1'/asset['name']
        assert local.is_file() and 'sha256:'+sha(local)==asset['digest'],asset['name']
    git('fetch','--no-tags','https://github.com/'+REPO+'.git','refs/heads/'+main_ref)
    git('cat-file','-e',parent)
    author=dict(os.environ,GIT_AUTHOR_NAME='markozph',GIT_AUTHOR_EMAIL='349534636+markozph@users.noreply.github.com',
                GIT_COMMITTER_NAME='markozph',GIT_COMMITTER_EMAIL='349534636+markozph@users.noreply.github.com')
    def commit_files(parent,files,index,message):
        env=dict(author,GIT_INDEX_FILE=str(OUT/index));git('read-tree',parent,env=env)
        for name,data in files.items():
            blob=git('hash-object','-w','--stdin',data=data)
            git('update-index','--add','--cacheinfo','100644,'+blob+','+name,env=env)
        tree=git('write-tree',env=env)
        return git('commit-tree',tree,'-p',parent,data=message.encode(),env=env)
    readme=('''# BrainOut Redux 1.2.2

Собственные хабы и матчи BRAIN / OUT: браузер серверов Steam, LAN/Radmin, управление командами и ботами, радио и игровые исправления.

## Установка

Скачайте **BrainOut-v1.2.2-Windows.zip** из [последнего релиза](https://github.com/markozph/brainout-redux/releases/latest), распакуйте в отдельную папку и запустите `BrainOut.exe`. Java и Python уже входят в архив.

С версии 1.2.1 можно обновиться кнопкой в хабе. Профили и настройки в `solo-data` сохраняются. Обновиться должны хозяин и все гости.

## Онлайн

У каждого должен работать Steam со своим аккаунтом и BRAIN / OUT в библиотеке. Хозяин: **Серверы Steam → Создать сервер → Открыть сервер**. Друг выбирает сервер и нажимает **Войти**. Режим, карту с превью, пресет и состав настраивают в **Лобби сервера**; там же доступны кик, бан, команды и боты. Матч запускается отдельно и обрабатывается на ПК хозяина. Steam выбирает маршрут, включая возможный relay Valve. LAN/Radmin остаётся отдельным способом подключения.

## Что нового

Новый браузер с пингом и сортировкой по столбцам, полноценное лобби и управление сервером. Исправлен возврат гостей при закрытии хоста. Убрано замедление за серии убийств, исправлены ники союзников и ограничения прицела. Сохранены актуальные радио, карты и прежние изменения.

[Полное описание 1.2.2](https://github.com/markozph/brainout-redux/releases/tag/v1.2.2).

Изменённые компоненты и проверки доступны в [снимке исходников выпуска](https://github.com/markozph/brainout-redux/tree/release/v1.2.2/online-integration); это не полный исходный проект игры.

## Автор

**markozph**. Разработка при помощи OpenAI Codex. Исходная игра — desertkun, [MIT](LICENSE).
''').encode('utf8')
    spec=importlib.util.spec_from_file_location('lobby_builder',ROOT/'tools/server-lobby/build.py')
    builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
    paths=['launcher/README.txt','launcher/release_update.py','launcher/local_changes.py',
           'tools/steam-online/build_release.py','tools/steam-online/RELEASE-v1.2.2.md']
    paths += ['client/src/'+builder.PREFIX+p+'.java' for p in builder.CLIENT]
    paths += ['server/src/'+builder.PREFIX+p+'.java' for p in builder.SERVER]
    paths += ['tools/mock-backend/services/'+name+'.py' for name in builder.BACKEND]
    paths += [p.relative_to(ROOT).as_posix() for folder in ('tools/server-lobby','tools/steam-online') for p in (ROOT/folder).glob('*.py')]
    paths += ['tools/steam-online/SteamGameSmoke.java','tools/steam-online/ActionFixChecks.java']
    files={'online-integration/'+p:(ROOT/p).read_bytes() for p in dict.fromkeys(paths)}
    files['online-integration/runtime-v1.2.2.json']=(OUT/'runtime-snapshot.json').read_bytes()
    files['online-integration/docs/server-browser.png']=(ROOT/'build/steam-game-lab/steam-220026/SteamLabGuest/browser-populated.png').read_bytes()
    files['online-integration/docs/server-settings.png']=(ROOT/'build/steam-game-lab/steam-220026/SteamLabHost/server-settings.png').read_bytes()
    files['README.md']=readme
    commit=commit_files(parent,files,'publish.index','Release Redux 1.2.2 with server lobby and gameplay fixes\n')
    main_commit=commit_files(main_head,{'README.md':readme},'publish-main.index','Document Redux 1.2.2 server browser and installation\n')
    uploaded=[]
    for path,name in [(archive,archive.name),(OUT/'SHA256SUMS.txt','SHA256SUMS-v1.2.2.txt')]:
        asset=api(release['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(name),'POST',path)
        assert asset['size']==path.stat().st_size and asset['digest']=='sha256:'+sha(path)
        uploaded.append(asset)
        (OUT/'uploaded.json').write_text(json.dumps(dict(commit=commit,main_commit=main_commit,assets=uploaded),indent=2),encoding='utf8')
        print('VERIFIED_UPLOAD',name,flush=True)
    git('push','--atomic','https://github.com/'+REPO+'.git',commit+':refs/heads/release/'+TAG,
        commit+':refs/tags/'+TAG,main_commit+':refs/heads/'+main_ref)
    updated=api('/releases/'+str(RELEASE),'PATCH',dict(tag_name=TAG,target_commitish=commit,
        name='BrainOut Redux 1.2.2 — серверы, лобби и исправления',
        body=(ROOT/'tools/steam-online/RELEASE-v1.2.2.md').read_text(encoding='utf8'),make_latest='true'))
    assert updated['id']==RELEASE and updated['tag_name']==TAG
    for asset in release['assets']:api('/releases/assets/'+str(asset['id']),'DELETE')
    api('/releases/assets/'+str(uploaded[1]['id']),'PATCH',dict(name='SHA256SUMS.txt'))
    final=api('/releases/'+str(RELEASE))
    assert {a['name'] for a in final['assets']}=={archive.name,'SHA256SUMS.txt'}
    assert {r['id'] for r in api('/releases')}==release_ids
    assert api('/releases/latest')['id']==RELEASE
    after=api('/releases/tags/v0.1')
    for field in ('id','tag_name','target_commitish','name','body'):assert stable[field]==after[field]
    assert [(a['id'],a['digest']) for a in stable['assets']]==[(a['id'],a['digest']) for a in after['assets']]
    assert stable_tag['object']==api('/git/ref/tags/v0.1')['object']
    result=dict(url=final['html_url'],id=RELEASE,tag=TAG,commit=commit,main_commit=main_commit,
        sha256=manifest['sha256'],size=manifest['size'],same_release=True,v01_unchanged=True)
    (OUT/'published.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print('EXISTING_RELEASE_REPLACED',json.dumps(result),flush=True)


if __name__=='__main__':main()

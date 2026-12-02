"""Attach the tested small UDP hotfix to the existing Redux 0.2 release."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.request
import urllib.parse

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/steam-game-lab'
REPO='markozph/brainout-redux'

def git(*args,data=None,env=None):
    return subprocess.run(['git',*args],cwd=ROOT,input=data,capture_output=True,check=True,env=env).stdout.decode().strip()

def main():
    assert 'REAL_GAME_STEAM_FLOW_PASS' in (OUT/'desync-game-check.log').read_text(errors='replace')
    assert 'LATEST_RADIO_AND_LADDER_FIX_PASS' in (OUT/'desync-game-check.log').read_text(errors='replace')
    result=json.loads((OUT/'udp-load-after.json').read_text())
    assert result['sent']==result['received'] and result['p95_ms']<100 and not result['errors']
    token=dict(l.split('=',1) for l in git('credential','fill',data=b'protocol=https\nhost=github.com\n\n').splitlines() if '=' in l)['password']
    def api(path,method='GET',data=None,ctype='application/json'):
        url=path if path.startswith('https://') else 'https://api.github.com/repos/'+REPO+path
        body=json.dumps(data).encode() if isinstance(data,dict) else data
        req=urllib.request.Request(url,data=body,method=method,headers={'Authorization':'Bearer '+token,'User-Agent':'Redux-UDP-Hotfix','Content-Type':ctype})
        with urllib.request.urlopen(req,timeout=120) as r:return json.load(r)
    release=api('/releases/tags/v0.2');assert release['id']==466287288
    old=[(a['id'],a['name'],a.get('digest')) for a in release['assets']]
    stable=api('/releases/tags/v0.1')
    parent=api('/git/ref/heads/release/v0.2')['object']['sha']
    paths=['tools/mock-backend/services/steam_mux.py','tools/steam-online/test_integration.py',
        'tools/steam-online/bench_udp.py','tools/steam-online/mux_process_worker.py',
        'tools/steam-online/build_desync_fix.py','tools/steam-online/RELEASE-v0.2.md']
    env=dict(os.environ,GIT_INDEX_FILE=str(OUT/'udp-fix.index'),GIT_AUTHOR_NAME='markozph',
        GIT_AUTHOR_EMAIL='349534636+markozph@users.noreply.github.com',GIT_COMMITTER_NAME='markozph',
        GIT_COMMITTER_EMAIL='349534636+markozph@users.noreply.github.com')
    git('read-tree',parent,env=env)
    for path in paths:
        blob=git('hash-object','-w','--stdin',data=(ROOT/path).read_bytes())
        git('update-index','--add','--cacheinfo','100644,'+blob+',online-integration/'+path,env=env)
    tree=git('write-tree',env=env)
    commit=git('commit-tree',tree,'-p',parent,data=b'Drain UDP bursts without building a stale game packet backlog\n',env=env)
    git('push','https://github.com/'+REPO+'.git',commit+':refs/heads/fix/steam-udp-backlog-20261202')
    package=ROOT.parent/'BrainOut-Redux-Steam-Desync-Fix-20261202.zip'
    urls=[]
    for path in [package,package.with_suffix('.zip.sha256')]:
        assert not any(a['name']==path.name for a in release['assets'])
        data=path.read_bytes()
        a=api(release['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(path.name),'POST',data,'application/octet-stream')
        assert a['digest']=='sha256:'+hashlib.sha256(data).hexdigest()
        urls.append(a['browser_download_url'])
    api('/releases/'+str(release['id']),'PATCH',{'body':(ROOT/'tools/steam-online/RELEASE-v0.2.md').read_text(encoding='utf8'),'make_latest':'true'})
    after=api('/releases/tags/v0.2')
    assert all(item in [(a['id'],a['name'],a.get('digest')) for a in after['assets']] for item in old)
    stable_after=api('/releases/tags/v0.1');assert stable_after['body']==stable['body']
    assert [(a['id'],a.get('digest')) for a in stable_after['assets']]==[(a['id'],a.get('digest')) for a in stable['assets']]
    with urllib.request.urlopen(urls[0],timeout=60) as r:assert hashlib.sha256(r.read()).digest()==hashlib.sha256(package.read_bytes()).digest()
    record=dict(url=urls[0],commit=commit,sha256=hashlib.sha256(package.read_bytes()).hexdigest(),public_verified=True)
    (OUT/'udp-hotfix-published.json').write_text(json.dumps(record,indent=2))
    print(json.dumps(record),flush=True)

if __name__=='__main__':main()

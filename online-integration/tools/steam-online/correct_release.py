"""Replace our incorrect v0.2 archive with the validated current runtime."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.parse
import urllib.request
from publish_release import ProgressFile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'build/release-v0.2-corrected'
REPO = 'markozph/brainout-redux'
OLD_COMMIT = '9a26c180e162fceb45a1f898ff2463f3217e0202'
OLD_DIGEST = '17ca3c2d533359889c8ff4705e25b819e5149aed0f1fd85ef2f5dd7a8f6abf65'


def git(*args, data=None, env=None):
    result = subprocess.run(['git', *args], cwd=ROOT, input=data, capture_output=True, check=True, env=env)
    return result.stdout.decode().strip()


def main():
    for mode in ['steam', 'lan']:
        log = (OUT/(mode+'-radio-check.log')).read_text(encoding='utf8', errors='replace')
        assert 'REAL_GAME_'+mode.upper()+'_FLOW_PASS' in log
        assert 'LATEST_RADIO_AND_LADDER_FIX_PASS' in log
    archive = OUT/'BrainOut-v0.2-Windows.zip'
    manifest = json.loads((OUT/'manifest.json').read_text())
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == manifest['sha256']
    old_archive = ROOT/'build/release-v0.2/BrainOut-v0.2-Windows.zip'
    assert hashlib.sha256(old_archive.read_bytes()).hexdigest() == OLD_DIGEST
    token = dict(line.split('=',1) for line in git('credential','fill',data=b'protocol=https\nhost=github.com\n\n').splitlines() if '=' in line)['password']

    def api(path, method='GET', value=None):
        url = path if path.startswith('https://') else 'https://api.github.com/repos/'+REPO+path
        headers = {'Authorization': 'Bearer '+token, 'User-Agent': 'Redux-Release-Correction', 'Accept': 'application/vnd.github+json'}
        if isinstance(value, Path):
            body = ProgressFile(value)
            headers.update({'Content-Type': 'application/octet-stream', 'Content-Length': str(body.size)})
        else:
            body = json.dumps(value).encode() if value is not None else None
            headers['Content-Type'] = 'application/json'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=600) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        finally:
            if isinstance(body, ProgressFile): body.file.close()

    release = api('/releases/tags/v0.2')
    assert release['id'] == 466287288
    old_assets = {a['name']: a for a in release['assets']}
    assert old_assets[archive.name]['digest'] == 'sha256:'+OLD_DIGEST
    assert api('/git/ref/tags/v0.2')['object']['sha'] == OLD_COMMIT
    assert api('/git/ref/heads/release/v0.2')['object']['sha'] == OLD_COMMIT
    stable_old = api('/releases/tags/v0.1')
    tag_old = api('/git/ref/tags/v0.1')
    (OUT/'v0.2-before.json').write_text(json.dumps(release, ensure_ascii=False, indent=2), encoding='utf8')

    # Keep a versioned correction in the existing source branch; the old commit
    # remains its parent. The user's working index is never touched.
    paths = (OUT/'changed-java-sources.txt').read_text().splitlines()
    paths += ['launcher/README.txt', 'tools/mock-backend/services/radio.py',
        'tools/steam-online/build_release.py', 'tools/steam-online/run_game.py',
        'tools/steam-online/SteamGameSmoke.java', 'tools/steam-online/RELEASE-v0.2.md',
        'tools/mock-backend/test_radio.py', 'tools/mock-backend/test_radio_personal.py',
        'tools/mock-backend/test_radio_stream.py']
    content = {'online-integration/'+p: (ROOT/p).read_bytes() for p in paths}
    content['online-integration/runtime-v0.2.json'] = (OUT/'runtime-snapshot.json').read_bytes()
    readme = git('show', OLD_COMMIT+':README.md')
    readme = readme.replace('Они компилируются и проверяются на дистрибутиве Redux 0.1.',
        'Исправленная сборка 0.2 сохраняет полный актуальный игровой набор основной разработки; контрольные суммы файлов приведены в `online-integration/runtime-v0.2.json`.')
    readme += '\n\n## Исправление архива 0.2\n\nПервоначальный архив ошибочно использовал старую основу. 02.12.2026 он заменён актуальной сборкой с последними изменениями радио и багфиксами. Если уже установили прежнюю 0.2, скачайте архив заново: номер версии остался прежним.\n'
    content['README.md'] = readme.encode('utf8')
    env = dict(os.environ, GIT_INDEX_FILE=str(OUT/'publish.index'),
        GIT_AUTHOR_NAME='markozph', GIT_AUTHOR_EMAIL='349534636+markozph@users.noreply.github.com',
        GIT_COMMITTER_NAME='markozph', GIT_COMMITTER_EMAIL='349534636+markozph@users.noreply.github.com')
    git('read-tree', OLD_COMMIT, env=env)
    for name, data in content.items():
        blob = git('hash-object', '-w', '--stdin', data=data)
        git('update-index', '--add', '--cacheinfo', '100644,'+blob+','+name, env=env)
    tree = git('write-tree', env=env)
    commit = git('commit-tree', tree, '-p', OLD_COMMIT, data=b'Preserve current Redux radio and gameplay fixes in v0.2\n', env=env)

    uploaded = []
    for path in [archive, OUT/'SHA256SUMS.txt']:
        temporary = path.name+'.replacement'
        assert temporary not in old_assets
        asset = api(release['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(temporary), 'POST', path)
        assert asset['size'] == path.stat().st_size
        assert asset['digest'] == 'sha256:'+hashlib.sha256(path.read_bytes()).hexdigest()
        uploaded.append({'name': path.name, 'new': asset['id'], 'old': old_assets[path.name]['id']})
        (OUT/'uploaded.json').write_text(json.dumps({'commit': commit, 'assets': uploaded}, indent=2))
        print('CORRECTED_ASSET_UPLOADED_AND_VERIFIED', path.name, flush=True)
    git('push', 'https://github.com/'+REPO+'.git', commit+':refs/heads/release/v0.2')
    # Replace only the tag created by this task, with an exact expected-old lease.
    git('push', '--force-with-lease=refs/tags/v0.2:'+OLD_COMMIT,
        'https://github.com/'+REPO+'.git', commit+':refs/tags/v0.2')
    for item in uploaded:
        api('/releases/assets/'+str(item['old']), 'PATCH', {'name': item['name']+'.superseded'})
        api('/releases/assets/'+str(item['new']), 'PATCH', {'name': item['name']})
    api('/releases/'+str(release['id']), 'PATCH', {'target_commitish': commit,
        'body': (ROOT/'tools/steam-online/RELEASE-v0.2.md').read_text(encoding='utf8'), 'make_latest': 'true'})
    final = api('/releases/tags/v0.2')
    for item in uploaded:
        assert next(a for a in final['assets'] if a['name']==item['name'])['id'] == item['new']
    # The incorrect original archive is retained locally with its verified hash.
    for item in uploaded:
        api('/releases/assets/'+str(item['old']), 'DELETE')
    after = api('/releases/tags/v0.1')
    for field in ['id','tag_name','target_commitish','name','body']:
        assert stable_old[field] == after[field]
    assert [(a['id'],a.get('digest')) for a in stable_old['assets']] == [(a['id'],a.get('digest')) for a in after['assets']]
    assert tag_old['object'] == api('/git/ref/tags/v0.1')['object']
    result = {'url': final['html_url'], 'commit': commit, 'sha256': manifest['sha256'],
        'size': manifest['size'], 'v0.1_unchanged': True, 'corrected': True}
    (OUT/'published.json').write_text(json.dumps(result, indent=2))
    print('CORRECTED_RELEASE_PUBLISHED', json.dumps(result), flush=True)


if __name__ == '__main__':
    main()

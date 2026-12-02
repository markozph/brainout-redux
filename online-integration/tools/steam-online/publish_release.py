"""Publish the verified Redux v0.2 artifact without modifying v0.1 or local index."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'build/release-v0.2'
REPO = 'markozph/brainout-redux'
TAG = 'v0.2'
BRANCH = 'release/v0.2'


def git(*args, data=None, env=None):
    result = subprocess.run(['git', *args], cwd=ROOT, input=data, capture_output=True, check=True, env=env)
    return result.stdout.decode().strip()


class ProgressFile:
    def __init__(self, path):
        self.file = path.open('rb')
        self.sent, self.next = 0, 16*1024*1024
        self.size = path.stat().st_size

    def read(self, size):
        data = self.file.read(size)
        self.sent += len(data)
        if self.sent >= self.next:
            print('UPLOAD', self.sent, '/', self.size, flush=True)
            self.next += 16*1024*1024
        return data


def main():
    for file, markers in {
        'steam-flow-2.log': ['REAL_GAME_STEAM_FLOW_PASS', 'PROFILE_CHECKPOINT_SYNC_PASS'],
        'native-final.log': ['REAL_STEAM_GAME_UI_PASS', 'STEAM_REMOVED_GAME_FROM_RUNNING_LIST', 'STEAM_REOPENED_WITHOUT_GAME_RESTART'],
        'lan-final.log': ['REAL_GAME_LAN_FLOW_PASS'],
        'updater-check.log': ['V01_UPDATER_INSTALLS_STEAM_DLL_PASS'],
    }.items():
        text = (OUT/file).read_text(encoding='utf8', errors='replace')
        assert all(marker in text for marker in markers), file
    archive = OUT/'BrainOut-v0.2-Windows.zip'
    manifest = json.loads((OUT/'manifest.json').read_text())
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == manifest['sha256']
    credentials = dict(line.split('=', 1) for line in git('credential', 'fill',
        data=b'protocol=https\nhost=github.com\n\n').splitlines() if '=' in line)
    token = credentials['password']

    def api(path, method='GET', value=None):
        url = path if path.startswith('https://') else 'https://api.github.com/repos/'+REPO+path
        headers = {'Authorization': 'Bearer '+token, 'User-Agent': 'BrainOut-Redux-Release', 'Accept': 'application/vnd.github+json'}
        if isinstance(value, Path):
            body = ProgressFile(value)
            headers.update({'Content-Type': 'application/octet-stream', 'Content-Length': str(body.size)})
        else:
            body = json.dumps(value).encode() if value is not None else None
            headers['Content-Type'] = 'application/json'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=600) as response:
                return json.load(response)
        finally:
            if isinstance(body, ProgressFile): body.file.close()

    old = api('/releases/tags/v0.1')
    old_tag = api('/git/ref/tags/v0.1')
    (OUT/'v0.1-before.json').write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding='utf8')
    try:
        api('/releases/tags/'+TAG)
    except urllib.error.HTTPError as error:
        if error.code != 404: raise
    else:
        raise RuntimeError('v0.2 already exists; inspect it before attempting any mutation.')

    # Build a focused source snapshot over the current Redux repository. Do not
    # stage or commit unrelated edits in the user's working tree.
    paths = ['launcher/README.txt', 'launcher/home.py', 'launcher/make_game_folder.py']
    paths += ['client/src/com/desertkun/brainout/menu/impl/'+n+'.java' for n in ['HomeHub','HubPanel','SteamHubMenu','LobbyMenu']]
    paths += ['client/src/com/desertkun/brainout/client/states/'+n+'.java' for n in ['CSConnecting','CSReconnect']]
    paths += ['client/src/main/resources/hub-icons/'+n+'.png' for n in ['icon-dummy-add','icon-dummy-remove','icon-update']]
    paths += ['tools/mock-backend/services/'+n+'.py' for n in ['hub','lan_visit','steam_api','steam_mux','steam_gateway','steam_hub','steam_process']]
    paths += ['tools/steam-online/'+n for n in ['SteamGameSmoke.java','run_game.py','fake_steam.py','fake_process_worker.py',
        'test_process.py','test_integration.py','build_release.py','build_update.py','install_update.py','check_update.py','RELEASE-v0.2.md']]
    content = {'online-integration/'+p: (ROOT/p).read_bytes() for p in paths}
    content['README.md'] = ('# BrainOut Redux\n\n'
        'Сборка BRAIN / OUT для LAN/Radmin и игры через Steam: свой хаб, матчи с ботами и друзьями.\n\n'
        '## Установка\n\nСкачайте `BrainOut-v0.2-Windows.zip` из [релиза 0.2](https://github.com/markozph/brainout-redux/releases/tag/v0.2), '
        'распакуйте и запустите `BrainOut.exe`. Java и Python входят в архив. '
        'Обновление с 0.1 доступно кнопкой в хабе и сохраняет `solo-data`.\n\n'
        '## Подключение\n\n«LAN-подключение» — прежний LAN/Radmin. «Серверы Steam» — хозяин открывает свой хаб, друг обновляет список и выбирает комнату. '
        'У обоих должны работать Steam и версия 0.2. «Закрыть свою комнату» отключает Steam и снимает статус «В игре», оставляя Redux запущенной.\n\n'
        'Подробности и проверки: [описание 0.2](online-integration/tools/steam-online/RELEASE-v0.2.md). '
        '`online-integration` содержит исходники изменённых компонентов и тестов, а не полный исходный проект игры. '
        'Они компилируются и проверяются на дистрибутиве Redux 0.1.\n\n'
        '## Автор\n\nmarkozph. Разработка при помощи OpenAI Codex. Исходная игра — desertkun; [лицензия MIT](LICENSE).\n').encode('utf8')
    for path, data in content.items():
        assert not re.search(rb'(?:gh[pousr]_[A-Za-z0-9]{25,}|sk-proj-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16})', data), path
    env = dict(os.environ, GIT_INDEX_FILE=str(OUT/'publish.index'),
        GIT_AUTHOR_NAME='markozph', GIT_AUTHOR_EMAIL='349534636+markozph@users.noreply.github.com',
        GIT_COMMITTER_NAME='markozph', GIT_COMMITTER_EMAIL='349534636+markozph@users.noreply.github.com')
    parent = git('rev-parse', 'refs/remotes/redux/main')
    git('read-tree', parent, env=env)
    for path, data in content.items():
        blob = git('hash-object', '-w', '--stdin', data=data)
        git('update-index', '--add', '--cacheinfo', '100644,'+blob+','+path, env=env)
    tree = git('write-tree', env=env)
    commit = git('commit-tree', tree, '-p', parent, data=b'BrainOut Redux v0.2: Steam online and LAN connections\n', env=env)
    git('push', 'https://github.com/'+REPO+'.git', commit+':refs/heads/'+BRANCH)
    print('SOURCE_BRANCH_PUSHED', commit, flush=True)
    release = api('/releases', 'POST', dict(tag_name=TAG, target_commitish=commit,
        name='BrainOut Redux 0.2 — переработка онлайн-подключения',
        body=(ROOT/'tools/steam-online/RELEASE-v0.2.md').read_text(encoding='utf8'),
        draft=True, prerelease=False, make_latest='false'))
    (OUT/'draft.json').write_text(json.dumps({'id': release['id'], 'commit': commit, 'sha256': manifest['sha256']}), encoding='utf8')
    print('DRAFT_CREATED', release['id'], flush=True)
    for path in [archive, OUT/'SHA256SUMS.txt']:
        asset = api(release['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(path.name), 'POST', path)
        assert asset['size'] == path.stat().st_size
        assert asset['digest'] == 'sha256:'+hashlib.sha256(path.read_bytes()).hexdigest()
        print('ASSET_VERIFIED', asset['name'], flush=True)
    release = api('/releases/'+str(release['id']), 'PATCH', dict(draft=False, prerelease=False, make_latest='true'))
    after = api('/releases/tags/v0.1')
    for field in ['id','tag_name','target_commitish','name','body','draft','prerelease']:
        assert old[field] == after[field], field
    assert [(a['id'],a['name'],a.get('digest')) for a in old['assets']] == [(a['id'],a['name'],a.get('digest')) for a in after['assets']]
    assert old_tag['object'] == api('/git/ref/tags/v0.1')['object']
    assert api('/releases/latest')['tag_name'] == TAG
    result = {'url': release['html_url'], 'commit': commit, 'v0.1_unchanged': True,
              'sha256': manifest['sha256'], 'assets': [a['browser_download_url'] for a in release['assets']]}
    (OUT/'published.json').write_text(json.dumps(result, indent=2), encoding='utf8')
    print('PUBLISHED', json.dumps(result), flush=True)


if __name__ == '__main__':
    main()

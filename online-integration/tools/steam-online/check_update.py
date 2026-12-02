"""Verify install, unchanged ZIP entries, pending update, rollback and re-install."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

WORK = Path(__file__).resolve().parents[3]
PACKAGE = WORK/'BrainOut-Redux-Steam-Update-20261202'
spec = importlib.util.spec_from_file_location('installer', PACKAGE/'install_update.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
manifest = json.loads((PACKAGE/'manifest.json').read_text(encoding='utf8'))


def main():
    with tempfile.TemporaryDirectory(prefix='steam-update-', dir=WORK/'brainout-gameplay/build') as temp:
        game = Path(temp)
        (game/'BrainOut.exe').touch()
        jars = ['client/brainout-desktop.jar', 'client/brainout-desktop.jar.radio-update']
        for rel in [*jars, *manifest['files']]:
            source = WORK/'BrainOut-dev'/rel
            if source.exists():
                target = game/rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        initial = {p.relative_to(game).as_posix(): module.sha(p.read_bytes()) for p in game.rglob('*') if p.is_file()}
        real_replace = module.os.replace
        def fail(source, target):
            if str(target).endswith('home.py'):
                raise OSError('simulated locked file')
            return real_replace(source, target)
        module.os.replace = fail
        try:
            try:
                module.install(game)
                raise AssertionError('Expected locked-file failure')
            except OSError as exc:
                assert 'simulated' in str(exc)
        finally:
            module.os.replace = real_replace
        for rel, digest in initial.items():
            assert module.sha((game/rel).read_bytes()) == digest, rel
        print('ROLLBACK_PASS')
        module.install(game)
        for rel in jars:
            with zipfile.ZipFile(WORK/'BrainOut-dev'/rel) as old, zipfile.ZipFile(game/rel) as new:
                untouched = [name for name in old.namelist() if not module.family(name, manifest['roots'])]
                assert set(new.namelist()) == set(untouched) | set(zipfile.ZipFile(PACKAGE/'classes.zip').namelist())
                for name in untouched:
                    assert old.read(name) == new.read(name), name
                assert 'SteamGameSmoke.class' not in new.namelist()
        print('UNCHANGED_GAME_CONTENT_AND_PENDING_UPDATE_PASS')
        module.install(game)
        print('REINSTALL_PASS')
        (game/'backend/services/hub.py').write_text('# unrelated modification', encoding='utf8')
        before = module.sha((game/jars[0]).read_bytes())
        try:
            module.install(game)
            raise AssertionError('Expected incompatible version rejection')
        except ValueError as exc:
            assert 'Different game version' in str(exc)
        assert before == module.sha((game/jars[0]).read_bytes())
        print('INCOMPATIBLE_VERSION_REJECTED_PASS')


if __name__ == '__main__':
    main()

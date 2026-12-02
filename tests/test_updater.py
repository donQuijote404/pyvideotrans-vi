"""In-app updates from patch zips (videotrans/util/updater.py, packaging/windows/make_update.py)."""
import json
import shutil
from pathlib import Path

import pytest

from videotrans.util import updater as up


def _tree(root, files):
    for rel, text in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')


V1 = {'sp.exe': 'exe1', '_internal/videotrans/a.py': 'a1', '_internal/videotrans/b.py': 'b1',
      'videotrans/language/vi_VN.json': '{"x": 1}', '_internal/torch/big.dll': 'torch1', 'old.txt': 'gone soon'}
V2 = dict(V1, **{'_internal/videotrans/a.py': 'a2', 'new.txt': 'new in 2'})
V2.pop('old.txt')
V3 = dict(V2, **{'_internal/videotrans/b.py': 'b3', 'videotrans/language/vi_VN.json': '{"x": 3}'})


class FakeGitHub:
    """Releases newest first, like the GitHub API."""

    def __init__(self, tmp):
        self.tmp, self.rels, self.blobs = Path(tmp), [], {}

    def publish(self, tag, dist, prev_manifest=None, patch=True):
        files = up.build_manifest(dist)
        assets = []
        out = self.tmp / f'out-{tag}'
        out.mkdir()
        (out / 'm.json').write_text(json.dumps({'files': files}))
        assets.append(self._asset(up.asset_name('gpu', 'manifest.json'), out / 'm.json'))
        if prev_manifest is not None and patch:
            up.make_patch(dist, files, prev_manifest, out / 'p.zip', out / 'p.json')
            assets.append(self._asset(up.asset_name('gpu', 'patch.zip'), out / 'p.zip'))
            assets.append(self._asset(up.asset_name('gpu', 'patch.json'), out / 'p.json'))
        self.rels.insert(0, {'tag_name': tag, 'assets': assets, 'body': f'notes {tag}\n---\ninstall help',
                             'html_url': f'https://example/{tag}', 'created_at': f'2026-12-0{len(self.rels) + 1}T00:00:00Z'})
        return files

    def _asset(self, name, path):
        url = f'mem://{path}'
        self.blobs[url] = path
        return {'name': name, 'url': url, 'size': path.stat().st_size}

    def releases(self):
        return list(self.rels)

    def json(self, asset):
        return json.loads(self.blobs[asset['url']].read_text())

    def download(self, asset, dest, progress=None, stop=None):
        shutil.copy2(self.blobs[asset['url']], dest)
        if progress:
            progress(asset['size'], asset['size'])


def _install(root, files, tag, manifest):
    _tree(root, files)
    _tree(root, {'videotrans/params.json': '{"mine": true}', 'models/m.bin': 'model', 'logs/a.log': 'log'})
    (Path(root) / up.INFO_FILE).write_text(json.dumps({'tag': tag, 'variant': 'gpu', 'built': '2026-12-01T00:00:00Z'}))
    (Path(root) / up.MANIFEST_FILE).write_text(json.dumps({'files': manifest}))


def _apply_like_the_script(root):
    """What apply.ps1 does, in Python."""
    root = Path(root)
    staging, meta = root / 'update' / 'staging', root / 'update' / 'meta'
    for p in staging.rglob('*'):
        if p.is_file():
            dest = root / p.relative_to(staging)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), dest)
    for rel in (meta / 'delete.txt').read_text(encoding='utf-8').splitlines():
        if rel:
            (root / rel).unlink(missing_ok=True)
    shutil.copy2(meta / up.MANIFEST_FILE, root)
    shutil.copy2(meta / up.INFO_FILE, root)
    shutil.rmtree(root / 'update')


@pytest.fixture
def builds(tmp_path):
    gh = FakeGitHub(tmp_path)
    for tag, files in (('build-1', V1), ('build-2', V2), ('build-3', V3)):
        _tree(tmp_path / tag, files)
    m1 = gh.publish('build-1', tmp_path / 'build-1')
    m2 = gh.publish('build-2', tmp_path / 'build-2', m1)
    gh.publish('build-3', tmp_path / 'build-3', m2)
    return gh, m1


def test_manifest_leaves_out_user_files(tmp_path):
    _tree(tmp_path, {'sp.exe': 'x', 'videotrans/params.json': '{}', 'videotrans/cfg.json.bak': '{}',
                     'models/x.bin': 'm', 'logs/a.log': 'l', '_internal/videotrans/__pycache__/a.pyc': 'c',
                     'update/staging/sp.exe': 'y'})
    assert list(up.build_manifest(tmp_path)) == ['sp.exe']


def test_update_over_two_builds_uses_both_patches(tmp_path, builds):
    gh, m1 = builds
    root = tmp_path / 'app'
    _install(root, V1, 'build-1', m1)
    plan = up.check(root, gh)
    assert plan.target == 'build-3' and not plan.full
    assert sorted(plan.fetch) == ['_internal/videotrans/a.py', '_internal/videotrans/b.py', 'new.txt',
                                  'videotrans/language/vi_VN.json']
    assert plan.delete == ['old.txt']
    # a.py and new.txt only changed in build-2: taken from its patch
    taken = {f: a['url'] for a, fs in plan.patches for f in fs}
    assert 'out-build-2' in taken['_internal/videotrans/a.py'] and 'out-build-3' in taken['_internal/videotrans/b.py']
    up.stage(root, plan, gh)
    assert up.pending(root)
    _apply_like_the_script(root)
    after = {p.relative_to(root).as_posix(): p.read_text(encoding='utf-8') for p in root.rglob('*') if p.is_file()}
    for rel, text in V3.items():
        assert after[rel] == text
    assert 'old.txt' not in after
    assert after['videotrans/params.json'] == '{"mine": true}' and after['models/m.bin'] == 'model'
    assert json.loads(after[up.INFO_FILE])['tag'] == 'build-3'
    assert up.check(root, gh).available is False  # up to date now


def test_missing_patch_means_full_download(tmp_path):
    gh = FakeGitHub(tmp_path)
    _tree(tmp_path / 'b1', V1)
    _tree(tmp_path / 'b2', V2)
    m1 = gh.publish('build-1', tmp_path / 'b1')
    gh.publish('build-2', tmp_path / 'b2', m1, patch=False)
    root = tmp_path / 'app'
    _install(root, V1, 'build-1', m1)
    plan = up.check(root, gh)
    assert plan.target == 'build-2' and plan.full
    with pytest.raises(up.UpdateError):
        up.stage(root, plan, gh)


def test_build_without_update_info_cannot_update(tmp_path, builds):
    gh, _ = builds
    with pytest.raises(up.UpdateError, match='not_updatable'):
        up.check(tmp_path / 'nothing', gh)


def test_bad_download_is_refused(tmp_path, builds):
    gh, m1 = builds
    root = tmp_path / 'app'
    _install(root, V1, 'build-1', m1)
    plan = up.check(root, gh)
    plan.manifest['new.txt'][0] = '0' * 64
    with pytest.raises(up.UpdateError, match='checksum'):
        up.stage(root, plan, gh)


def test_apply_script_has_the_root_and_a_bom(tmp_path):
    root = tmp_path / "Thư mục O'Neil"
    root.mkdir()
    path = up.write_apply_script(root)
    raw = path.read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    assert str(root.resolve()).replace("'", "''") in text and 'robocopy' in text and 'sp.exe' in text


def test_notes_of_every_skipped_build_without_the_install_help(tmp_path, builds):
    gh, m1 = builds
    root = tmp_path / 'app'
    _install(root, V1, 'build-1', m1)
    notes = up.check(root, gh).notes
    assert notes.index('### build-3') < notes.index('### build-2')
    assert 'notes build-2' in notes and 'install help' not in notes


def test_not_enough_disk_space(tmp_path, builds, monkeypatch):
    gh, m1 = builds
    root = tmp_path / 'app'
    _install(root, V1, 'build-1', m1)
    plan = up.check(root, gh)
    monkeypatch.setattr(up.shutil, 'disk_usage', lambda p: type('U', (), {'free': 10})())
    with pytest.raises(up.UpdateError, match='disk_full'):
        up.stage(root, plan, gh)


def test_rollback_stages_the_kept_files(tmp_path):
    root = tmp_path / 'app'
    _tree(root, {'sp.exe': 'new', 'added.txt': 'only in the new build'})
    bak = root / up.BACKUP_DIR
    _tree(bak / 'files', {'sp.exe': 'old', 'removed.txt': 'deleted by the update'})
    _tree(bak / 'meta', {up.MANIFEST_FILE: '{"files": {}}', up.INFO_FILE: '{"tag": "build-1"}', 'delete.txt': 'added.txt'})
    assert up.backup_info(root)['tag'] == 'build-1'
    up.prepare_rollback(root)
    assert up.pending(root)
    upd = root / up.UPDATE_DIR
    assert (upd / 'staging' / 'sp.exe').read_text() == 'old' and (upd / 'staging' / 'removed.txt').exists()
    assert (upd / 'meta' / 'delete.txt').read_text() == 'added.txt'
    assert (upd / 'meta' / 'rollback.flag').exists()


def test_no_backup_no_rollback(tmp_path):
    with pytest.raises(up.UpdateError, match='no_backup'):
        up.prepare_rollback(tmp_path)


def test_release_body_takes_the_newest_changelog_section(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location('mk', Path(__file__).parents[1] / 'packaging/windows/make_update.py')
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    log = tmp_path / 'CHANGELOG_VI.md'
    log.write_text('# Title\nintro\n\n## build-9\n- new thing\n\n## build-8\n- old thing\n', encoding='utf-8')
    assert mk.whats_new(log) == '- new thing'
    body = mk.release_body()
    assert up.release_notes(body) and 'Kiểm tra cập nhật' in body.split('\n---\n', 1)[1]


@pytest.mark.skipif(not __import__('sys').platform.startswith('win'), reason='the apply script is PowerShell (Windows)')
def test_apply_script_updates_and_goes_back(tmp_path):
    """Runs the real apply.ps1 (on the Windows CI runner): update, then go back."""
    import subprocess
    root = tmp_path / 'app ứng dụng'
    _tree(root, {'sp.exe': 'old exe', 'keep.txt': 'same', 'old.txt': 'removed by the update',
                 up.INFO_FILE: '{"tag": "build-1"}', up.MANIFEST_FILE: '{"files": {"m": 1}}'})
    upd = root / up.UPDATE_DIR
    _tree(upd / 'staging', {'sp.exe': 'new exe', 'sub/new.txt': 'added'})
    _tree(upd / 'meta', {up.INFO_FILE: '{"tag": "build-2"}', up.MANIFEST_FILE: '{"files": {"m": 2}}',
                         'delete.txt': 'old.txt'})

    def run():
        script = up.write_apply_script(root, restart=False)
        subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                       check=True, timeout=120)

    run()
    assert (root / 'sp.exe').read_text() == 'new exe' and (root / 'sub/new.txt').read_text() == 'added'
    assert not (root / 'old.txt').exists() and (root / 'keep.txt').read_text() == 'same'
    assert up.local_info(root)['tag'] == 'build-2' and not upd.exists()
    assert up.backup_info(root)['tag'] == 'build-1'

    up.prepare_rollback(root)
    run()
    assert (root / 'sp.exe').read_text() == 'old exe' and (root / 'old.txt').exists()
    assert not (root / 'sub/new.txt').exists() and up.local_info(root)['tag'] == 'build-1'
    assert not (root / up.BACKUP_DIR).exists()


def test_releases_are_sorted_newest_first(monkeypatch):
    import sys
    import types
    data = [{'tag_name': 'build-9', 'published_at': '2026-12-01T08:00:00Z'},
            {'tag_name': 'build-11', 'published_at': '2026-12-02T14:00:00Z'},
            {'tag_name': 'build-10', 'published_at': '2026-12-01T09:30:00Z'},
            {'tag_name': 'draft', 'draft': True}]
    fake = types.SimpleNamespace(get=lambda *a, **k: types.SimpleNamespace(
        status_code=200, raise_for_status=lambda: None, json=lambda: data))
    monkeypatch.setitem(sys.modules, 'requests', fake)
    assert [r['tag_name'] for r in up.GitHub('o/r', 't').releases()] == ['build-11', 'build-10', 'build-9']

"""Resuming a stopped or crashed video task (videotrans/task/_resume.py)."""
import os
import time

from videotrans.task import _resume


def test_mark_and_drop(tmp_path):
    done, half = tmp_path / 'novoice.mp4', tmp_path / 'en.wav'
    done.write_bytes(b'x' * 100)
    half.write_bytes(b'y' * 50)
    _resume.mark_done(done)
    kept = _resume.drop_unfinished([done, half, tmp_path / 'missing.wav', None])
    assert kept == ['novoice.mp4'] and done.exists() and not half.exists()
    # a file rewritten after it was marked is not trusted
    done.write_bytes(b'x' * 10)
    assert not _resume.is_done(done)


def test_unfinished_task_folder(tmp_path):
    assert not _resume.is_unfinished(tmp_path / 'none')
    assert not _resume.is_unfinished(tmp_path)
    _resume.touch(tmp_path)
    assert _resume.is_unfinished(tmp_path)


def test_prune(tmp_path, monkeypatch):
    monkeypatch.setattr(_resume, 'TASKS_DIR', str(tmp_path))
    old, new = tmp_path / 'aaa', tmp_path / 'bbb'
    old.mkdir()
    new.mkdir()
    _resume.touch(old)
    _resume.touch(new)
    past = time.time() - 10 * 86400
    os.utime(old / '.last_used', (past, past))
    assert _resume.prune(7) == 1
    assert not old.exists() and new.exists()
    assert _resume.prune(0) == 0


def test_lines_without_a_cache_copy_are_redone(tmp_path):
    cache = tmp_path / 'cache'
    cache.mkdir()
    (tmp_path / '0-aaa.wav').write_bytes(b'1')
    (tmp_path / '1-bbb.wav').write_bytes(b'2')
    (cache / 'aaa.wav').write_bytes(b'1')
    q = [{'filename': str(tmp_path / '0-aaa.wav')}, {'filename': str(tmp_path / '1-bbb.wav')},
         {'filename': str(tmp_path / '2-ccc.wav')}]
    assert _resume.drop_unconfirmed_lines(q, cache) == 1
    assert (tmp_path / '0-aaa.wav').exists() and not (tmp_path / '1-bbb.wav').exists()


def test_watcher_copies_finished_lines(tmp_path):
    cache = tmp_path / 'cache'
    cache.mkdir()
    f = tmp_path / '3-key.wav'
    f.write_bytes(b'abc')
    old = time.time() - 30
    os.utime(f, (old, old))
    w = _resume.DubbingCacheWatcher([{'filename': str(f)}, {'filename': str(tmp_path / '4-none.wav')}],
                                    cache_dir=cache)
    assert w.scan() == 0                      # first sight: size noted
    assert w.scan() == 1                      # unchanged: copied
    assert (cache / 'key.wav').read_bytes() == b'abc'
    fresh = tmp_path / '5-new.wav'
    fresh.write_bytes(b'x')
    w.files.append(str(fresh))
    w.scan()
    assert w.scan() == 0                      # still being written (too recent)


def test_watcher_thread_stops(tmp_path):
    with _resume.DubbingCacheWatcher([], interval=0.05, cache_dir=tmp_path) as w:
        time.sleep(0.12)
    assert not w._thread.is_alive()

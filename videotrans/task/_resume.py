# -*- coding: utf-8 -*-
"""Pick a video task up where it stopped (after an error, Stop, a crash or a power cut).

Work files of a video task used to live in tmp/<pid>/<uuid>, which is deleted
when the app quits, so a long film started again from zero.  They now live in
tmp/tasks/<uuid>.  The uuid comes from the file path, size and modification
time, so the same input file finds its folder again.  The folder is removed
when the task succeeds, and folders unused for some days are pruned at start.

What a rerun reuses:
- the silent video, the extracted audio and the vocals/background split,
  but only files marked complete (a file cut short by a crash is redone);
- recognised and translated subtitles (already kept in the output folder)
  and translated batches (translate_cache);
- dubbed lines: each finished line is copied to the dubbing cache while
  dubbing runs (DubbingCacheWatcher), lines without a copy are redone;
- speaker detection, the film cast and the burned-in subtitle detection.
"""
import shutil
import threading
import time
from pathlib import Path
from typing import Iterable, List

from videotrans.configure._paths import TEMP_ROOT, DUBBING_CACHE
from videotrans.configure.config import logger

TASKS_DIR = f'{TEMP_ROOT}/tasks'
_DONE = '.done'
_LAST_USED = '.last_used'


def task_folder(uuid: str) -> str:
    return f'{TASKS_DIR}/{uuid}'


def mark_done(path) -> None:
    """Record that path is complete (its size, so a later rewrite is noticed)."""
    p = Path(path)
    if p.is_file() and p.stat().st_size > 0:
        Path(f'{p}{_DONE}').write_text(str(p.stat().st_size), encoding='utf-8')


def is_done(path) -> bool:
    p = Path(path)
    m = Path(f'{p}{_DONE}')
    if not p.is_file() or not m.is_file():
        return False
    try:
        return int(m.read_text(encoding='utf-8').strip()) == p.stat().st_size > 0
    except (OSError, ValueError):
        return False


def drop_unfinished(paths: Iterable) -> List[str]:
    """Delete files left by an earlier run that were not marked complete; return the complete ones."""
    kept = []
    for path in paths:
        if not path:
            continue
        p = Path(path)
        if is_done(p):
            kept.append(p.name)
            continue
        if p.exists():
            logger.debug(f'[resume] {p.name} was not finished, it will be redone')
            try:
                p.unlink()
            except OSError:
                pass
        Path(f'{p}{_DONE}').unlink(missing_ok=True)
    return kept


def is_unfinished(folder) -> bool:
    """True when an earlier run of the task started but did not succeed (its folder is removed on success)."""
    return bool(folder) and Path(folder, _LAST_USED).is_file()


def touch(folder) -> None:
    """Mark the task folder as used now (pruning looks at this)."""
    try:
        Path(folder, _LAST_USED).write_text(str(int(time.time())), encoding='utf-8')
    except OSError:
        pass


def prune(days: float = 7, now: float = None) -> int:
    """Delete task folders not used for more than days; return how many were removed."""
    root = Path(TASKS_DIR)
    if days <= 0 or not root.is_dir():
        return 0
    now = now or time.time()
    removed = 0
    for d in root.iterdir():
        if not d.is_dir():
            continue
        stamp = d / _LAST_USED
        try:
            last = stamp.stat().st_mtime if stamp.exists() else d.stat().st_mtime
        except OSError:
            continue
        if now - last > days * 86400:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    if removed:
        logger.debug(f'[resume] removed {removed} task folders unused for {days} days')
    return removed


def dubbing_cache_name(filename, cache_dir=None) -> str:
    """Dubbing cache file of a line file named '<index>-<key>.wav'."""
    return f'{cache_dir or DUBBING_CACHE}/' + Path(filename).name.split('-')[-1]


def drop_unconfirmed_lines(queue_tts, cache_dir=None) -> int:
    """Delete line files of an earlier run that never reached the dubbing cache; return how many are reusable."""
    reusable = 0
    for it in queue_tts:
        f = Path(it['filename'])
        if not f.exists():
            continue
        if Path(dubbing_cache_name(f, cache_dir)).exists():
            reusable += 1
            continue
        try:
            f.unlink()
        except OSError:
            pass
    return reusable


class DubbingCacheWatcher:
    """Copies each dubbed line to the dubbing cache as soon as it is finished.

    Lines used to reach the cache only after all of them were done, so a
    crash in the middle of a film lost every line.  A file counts as finished
    when its size has not changed for a few seconds.
    """

    def __init__(self, queue_tts, interval: float = 3.0, cache_dir=None):
        self.files = [it['filename'] for it in queue_tts if it.get('filename')]
        self.cache_dir = cache_dir
        self.interval = interval
        self._sizes = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=self.interval + 1)
        return False

    def _loop(self):
        while not self._stop.wait(self.interval):
            self.scan()

    def scan(self, min_age: float = None) -> int:
        """One pass; returns how many files were copied."""
        min_age = self.interval if min_age is None else min_age
        copied = 0
        now = time.time()
        for f in self.files:
            dst = dubbing_cache_name(f, self.cache_dir)
            p = Path(f)
            try:
                if Path(dst).exists() or not p.is_file():
                    continue
                st = p.stat()
            except OSError:
                continue
            if st.st_size == 0 or now - st.st_mtime < min_age:
                continue
            if self._sizes.get(f) != st.st_size:
                self._sizes[f] = st.st_size
                continue
            try:
                shutil.copy2(f, dst + '.part')
                Path(dst + '.part').replace(dst)
                copied += 1
            except OSError:
                pass
        return copied

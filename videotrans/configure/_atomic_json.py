# -*- coding: utf-8 -*-
"""Safe saving of the small JSON config files (params.json, cfg.json, ass.json).

Before this, the files were rewritten in place from several threads and from
worker processes (each one loads the config and saves it right away).  A
reader could then see a half-written file, fall back to the defaults and
later save those defaults over the user's settings.

- Writes go to a temporary file that then replaces the target in one step,
  so a reader sees either the old or the new file, never a partial one.
- Writers in one process take a lock per file.
- A write that would not change the file is skipped, so processes that only
  load the config do not touch it.
- The last good content is kept in "<file>.bak"; loading falls back to it
  when the main file is missing, empty or broken.
"""
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

_logger = logging.getLogger('VideoTrans')
_locks = {}
_locks_guard = threading.Lock()


def path_lock(path) -> threading.RLock:
    key = os.path.normcase(os.path.abspath(str(path)))
    with _locks_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = _locks[key] = threading.RLock()
        return lock


def _replace(src: str, dst: str, retries: int) -> None:
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            # Windows: the target is open in another process (antivirus,
            # an editor, a reader in the middle of read_text).
            if attempt == retries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _write_new(path: str, content: str, retries: int) -> None:
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, path, retries)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def atomic_write_text(path, content: str, backup: bool = True, retries: int = 10) -> bool:
    """Replace the file with content in one step. Returns False on failure (logged)."""
    path = str(path)
    with path_lock(path):
        try:
            if os.path.isfile(path) and Path(path).read_text(encoding='utf-8') == content:
                return True
        except (OSError, UnicodeDecodeError):
            pass
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            _write_new(path, content, retries)
        except Exception as e:
            _logger.exception(f'写入文件失败 / cannot write {path}: {e}', exc_info=True)
            return False
        if backup:
            try:
                _write_new(path + '.bak', content, retries)
            except Exception as e:  # the main file is saved; a missing backup is not fatal
                _logger.warning(f'cannot write backup {path}.bak: {e}')
        return True


def read_json_dict(path) -> Optional[dict]:
    """Load a JSON object from path, or from path.bak when path is unusable.

    Returns None when neither holds a JSON object.
    """
    path = str(path)
    with path_lock(path):
        for p in (path, path + '.bak'):
            try:
                text = Path(p).read_text(encoding='utf-8-sig')
            except FileNotFoundError:
                continue
            except OSError as e:
                _logger.warning(f'cannot read {p}: {e}')
                continue
            try:
                data = json.loads(text)
            except ValueError:
                _logger.warning(f'{p} is not valid JSON, trying the backup')
                continue
            if isinstance(data, dict):
                if p != path:
                    _logger.warning(f'{path} was broken, loaded {p} instead')
                return data
    return None

# -*- coding: utf-8 -*-
"""Make the Stop button stop work that is already running.

A task is stopped by adding its uuid to app_cfg.stoped_uuid_set.  Long ffmpeg
commands and model jobs in the process pool used to run on until they
finished; the helpers here let their waiting loops notice the stop and kill
the process.

Every file of a task lives in its cache folder, whose name contains the task
uuid, so a command line (plus its working directory) tells which task an
ffmpeg run belongs to, even when the caller does not pass the uuid.
"""
import os
import platform
import subprocess
from typing import Optional

from videotrans.configure.config import app_cfg, logger

_os = platform.system()


def task_stopped(text: str = '', uuid: Optional[str] = None) -> bool:
    """True when the app is quitting or the task (by uuid, or named in text) was stopped."""
    if app_cfg.exit_soft:
        return True
    stopped = app_cfg.stoped_uuid_set
    if not stopped:
        return False
    if uuid:
        return uuid in stopped
    if not text:
        return False
    return any(u and len(str(u)) >= 8 and str(u) in text for u in list(stopped))


def kill_tree(pid: int) -> None:
    """Kill a process and its children (a model job may start helpers)."""
    try:
        import psutil
        try:
            parent = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return
        procs = parent.children(recursive=True) + [parent]
        for p in procs:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(procs, timeout=5)
        return
    except ImportError:
        pass
    try:
        if _os == 'Windows':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.kill(pid, 9)
    except Exception as e:
        logger.warning(f'kill {pid} failed: {e}')


def kill_popen(proc: subprocess.Popen) -> None:
    """Kill a running Popen and reap it."""
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.communicate(timeout=10)
    except Exception:
        pass

"""The Stop button kills running ffmpeg and model jobs (videotrans/util/_task_stop.py)."""
import sys
import threading
import time

import pytest

from videotrans.configure.config import app_cfg
from videotrans.configure.excepts import StopTask
from videotrans.util import _task_stop
from videotrans.util._ffmpeg_runner import _run_stoppable


@pytest.fixture
def stopped(monkeypatch):
    monkeypatch.setattr(app_cfg, 'stoped_uuid_set', set())
    monkeypatch.setattr(app_cfg, 'exit_soft', False)
    return app_cfg.stoped_uuid_set


def test_task_stopped(stopped):
    assert not _task_stopped_text('x', None)
    stopped.add('ab12cd34ef')
    assert _task_stop.task_stopped('-i /tmp/tasks/ab12cd34ef/novoice.mp4')
    assert not _task_stop.task_stopped('-i /tmp/tasks/other/novoice.mp4')
    assert _task_stop.task_stopped(uuid='ab12cd34ef')
    stopped.add('x')  # too short to search for in a command line
    assert not _task_stop.task_stopped('x x x')


def _task_stopped_text(text, uuid):
    return _task_stop.task_stopped(text, uuid)


def test_running_command_is_killed(stopped):
    def stop_soon():
        time.sleep(0.6)
        stopped.add('feedc0ffee')
    threading.Thread(target=stop_soon, daemon=True).start()
    t0 = time.time()
    with pytest.raises(StopTask):
        _run_stoppable([sys.executable, '-c', 'import time; time.sleep(30)', '/tmp/tasks/feedc0ffee/x'])
    assert time.time() - t0 < 10


def test_finished_command_returns(stopped):
    assert _run_stoppable([sys.executable, '-c', 'print("ok")']).strip() == 'ok'


def test_queued_model_job_is_cancelled(tmp_path):
    from videotrans.configure.base import BaseCon
    from videotrans.process.signelobj import _task_worker_wrapper
    pid_file = str(tmp_path / 'job.pid')
    BaseCon._kill_job(pid_file)  # not started: leaves a cancel mark
    assert _task_worker_wrapper(lambda **kw: (True, None), {'_pid_file': pid_file}) == (None, 'Task stopped')
    other = str(tmp_path / 'other.pid')
    assert _task_worker_wrapper(lambda **kw: (kw, None), {'_pid_file': other, 'a': 1}) == ({'a': 1}, None)
    assert (tmp_path / 'other.pid').read_text().strip().isdigit()


def test_nvenc_is_tried_without_cuda_torch(monkeypatch):
    from videotrans.util import _ffmpeg_hwcodec as hw
    monkeypatch.setattr(app_cfg, 'NVIDIA_COUNT', 0)
    monkeypatch.setitem(sys.modules, 'torch', None)
    monkeypatch.setattr(hw.shutil, 'which', lambda name: 'C:/Windows/System32/nvidia-smi.exe')
    assert hw._has_nvidia()
    monkeypatch.setattr(hw.shutil, 'which', lambda name: None)
    assert not hw._has_nvidia()
    monkeypatch.setattr(app_cfg, 'NVIDIA_COUNT', 1)
    assert hw._has_nvidia()

"""The task cache moved to tmp/tasks/<uuid> (resume); channels still write their temporary files
(logs of model processes, audio lists) in TEMP_DIR/<uuid>, which must therefore exist."""
from pathlib import Path


def test_recogniser_creates_its_temp_folder(tmp_path, monkeypatch):
    from videotrans.configure import config
    monkeypatch.setattr(config, 'TEMP_DIR', str(tmp_path / 'tmp' / '21660'))
    from videotrans.recognition._base import BaseRecogn

    class Fake(BaseRecogn):
        def _exec(self):
            return []

    Fake(uuid='70e19ace31', detect_language='zh')
    assert (tmp_path / 'tmp' / '21660' / '70e19ace31').is_dir()


def test_model_process_log_folder_is_created(tmp_path):
    """_new_process creates the folder of its log file before touching it."""
    import inspect
    from videotrans.configure.base import BaseCon
    src = inspect.getsource(BaseCon._new_process)
    assert src.index('parent.mkdir') < src.index('Path(logs_file).touch()')

"""Models removed from the HF repo come from their publisher (videotrans/util/model_fallback.py)."""
import io
import tarfile
from pathlib import Path

import pytest

from videotrans.util import model_fallback as mf


def _tar(path):
    with tarfile.open(path, 'w:bz2') as t:
        for name, data in (('vocals.fp16.onnx', b'V' * 10), ('accompaniment.fp16.onnx', b'A' * 12)):
            info = tarfile.TarInfo(f'{mf.SPLEETER_DIR}/{name}')
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


def test_both_spleeter_files_come_from_the_archive(tmp_path, monkeypatch):
    src = tmp_path / 'src.tar.bz2'
    _tar(src)
    monkeypatch.setattr(mf, '_download', lambda url, dest, *a, **k: Path(dest).write_bytes(src.read_bytes()))
    out = tmp_path / 'onnx'
    assert mf.fetch('accompaniment.fp16.onnx', out)
    assert (out / 'accompaniment.fp16.onnx').read_bytes() == b'A' * 12
    assert (out / 'vocals.fp16.onnx').read_bytes() == b'V' * 10
    assert sorted(p.name for p in out.iterdir()) == ['accompaniment.fp16.onnx', 'vocals.fp16.onnx']


def test_unknown_file_has_no_fallback(tmp_path):
    assert not mf.has_fallback('UVR-MDX-NET-Inst_HQ_4.onnx')
    assert mf.fetch('UVR-MDX-NET-Inst_HQ_4.onnx', tmp_path) is False


def test_download_falls_back_after_a_404(tmp_path, monkeypatch):
    requests = pytest.importorskip('requests')
    import sys
    if type(sys.modules['requests']).__name__ == 'MagicMock':
        pytest.skip('requests is mocked')
    from videotrans.util import help_down

    class Resp:
        status_code = 404

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            err = requests.HTTPError('404 Not Found')
            err.response = self
            raise err

    monkeypatch.setattr(requests.Session, 'get', lambda self, *a, **k: Resp())
    got = []

    def fake_fetch(filename, local_dir, callback=None, proxies=None):
        got.append(filename)
        (Path(local_dir) / filename).write_bytes(b'x')
        return True

    monkeypatch.setattr(mf, 'fetch', fake_fetch)
    url = 'https://huggingface.co/mortimerme/repocollect/resolve/main/onnx/' + mf.ERES2NET + '?download=true'
    assert help_down.down_file_from_hf(str(tmp_path), [url])
    assert got == [mf.ERES2NET] and (tmp_path / mf.ERES2NET).exists()

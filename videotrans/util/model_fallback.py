# -*- coding: utf-8 -*-
"""Second source for model files that vanished from the HF repo the app downloads from.

At the end of November 2026 accompaniment.fp16.onnx (spleeter, the default
voice/music separation) and the 3D-Speaker embedding model (built-in speaker
diarization for Chinese) were removed from mortimerme/repocollect while the
code still asks for them, so separation and diarization failed with 404.
Both are published by sherpa-onnx on GitHub; down_file_from_hf falls back to
these when the HF file is missing or cannot be downloaded.
"""
import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from typing import Callable, Optional

SPLEETER_TAR = ('https://github.com/k2-fsa/sherpa-onnx/releases/download/source-separation-models/'
                'sherpa-onnx-spleeter-2stems-fp16.tar.bz2')
SPLEETER_DIR = 'sherpa-onnx-spleeter-2stems-fp16'
ERES2NET = '3dspeaker_speech_eres2net_large_sv_zh-cn_3dspeaker_16k.onnx'

# file name -> (url, member of the tar archive or None for a plain file)
FALLBACKS = {
    'vocals.fp16.onnx': (SPLEETER_TAR, f'{SPLEETER_DIR}/vocals.fp16.onnx'),
    'accompaniment.fp16.onnx': (SPLEETER_TAR, f'{SPLEETER_DIR}/accompaniment.fp16.onnx'),
    ERES2NET: ('https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/'
               f'{ERES2NET}', None),
}


def has_fallback(filename: str) -> bool:
    return filename in FALLBACKS


def _download(url: str, dest: Path, proxies=None, callback: Optional[Callable[[str], None]] = None,
              label: str = '') -> None:
    import requests
    with requests.get(url, stream=True, timeout=(15, 60), proxies=proxies) as r:
        r.raise_for_status()
        total = int(r.headers.get('content-length') or 0)
        done = 0
        with open(dest, 'wb') as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if callback and total:
                    callback(f'{label}:{done * 100 / total:.2f}%')
        if total and done < total:
            raise ConnectionError(f'{label}: got {done} of {total} bytes')


def fetch(filename: str, local_dir, callback: Optional[Callable[[str], None]] = None, proxies=None) -> bool:
    """Put filename into local_dir from the second source. True when it is there."""
    if filename not in FALLBACKS:
        return False
    url, member = FALLBACKS[filename]
    local_dir = Path(local_dir)
    local_dir.mkdir(parents=True, exist_ok=True)
    final = local_dir / filename
    with tempfile.TemporaryDirectory(dir=str(local_dir)) as tmp:
        tmp = Path(tmp)
        if member is None:
            part = tmp / filename
            _download(url, part, proxies, callback, filename)
            os.replace(part, final)
            return final.is_file()
        archive = tmp / 'archive.tar.bz2'
        _download(url, archive, proxies, callback, filename)
        with tarfile.open(archive, 'r:bz2') as tar:
            wanted = {m: n for n, (u, m) in FALLBACKS.items() if u == url and m}
            for info in tar.getmembers():
                name = wanted.get(info.name)
                if not name or not info.isfile():
                    continue
                if name != filename and (local_dir / name).is_file():
                    continue  # do not replace a file that is already there
                src = tar.extractfile(info)
                part = tmp / name
                with open(part, 'wb') as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                os.replace(part, local_dir / name)
    return final.is_file()

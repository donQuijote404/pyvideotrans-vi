"""Config files are saved atomically, with a backup to fall back on (videotrans/configure/_atomic_json.py)."""
import json
import os
import threading

from videotrans.configure import _atomic_json as aj
from videotrans.configure._logging import _write_with_retry


def test_write_creates_file_and_backup(tmp_path):
    p = tmp_path / 'cfg.json'
    assert aj.atomic_write_text(p, '{"a": 1}')
    assert p.read_text(encoding='utf-8') == '{"a": 1}'
    assert (tmp_path / 'cfg.json.bak').read_text(encoding='utf-8') == '{"a": 1}'
    assert not [f for f in os.listdir(tmp_path) if f.endswith('.tmp')]


def test_unchanged_content_is_not_rewritten(tmp_path):
    p = tmp_path / 'cfg.json'
    aj.atomic_write_text(p, '{"a": 1}')
    os.utime(p, (1_000_000, 1_000_000))
    aj.atomic_write_text(p, '{"a": 1}')
    assert os.stat(p).st_mtime == 1_000_000


def test_read_falls_back_to_backup(tmp_path):
    p = tmp_path / 'params.json'
    aj.atomic_write_text(p, json.dumps({'voice_role': 'vi-VN-HoaiMyNeural'}))
    p.write_text('{"voice_role": "vi-VN-Ho', encoding='utf-8')  # torn write
    assert aj.read_json_dict(p) == {'voice_role': 'vi-VN-HoaiMyNeural'}
    p.write_text('', encoding='utf-8')
    assert aj.read_json_dict(p) == {'voice_role': 'vi-VN-HoaiMyNeural'}
    os.remove(p)
    assert aj.read_json_dict(p) == {'voice_role': 'vi-VN-HoaiMyNeural'}


def test_read_returns_none_without_usable_file(tmp_path):
    assert aj.read_json_dict(tmp_path / 'none.json') is None
    (tmp_path / 'list.json').write_text('[1, 2]', encoding='utf-8')
    assert aj.read_json_dict(tmp_path / 'list.json') is None


def test_concurrent_writers_leave_a_valid_file(tmp_path):
    p = tmp_path / 'cfg.json'
    errors = []

    def writer(n):
        for i in range(50):
            if not aj.atomic_write_text(p, json.dumps({'writer': n, 'i': i, 'pad': 'x' * 2000})):
                errors.append(n)

    def reader():
        for _ in range(200):
            data = aj.read_json_dict(p)
            if data is not None and 'writer' not in data:
                errors.append('bad')

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)] + [threading.Thread(target=reader)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert json.loads(p.read_text(encoding='utf-8'))['i'] == 49


def test_write_with_retry_keeps_its_contract(tmp_path):
    p = tmp_path / 'x.json'
    assert _write_with_retry(str(p), '{}') is True
    assert p.read_text(encoding='utf-8') == '{}'


def test_app_settings_survive_a_broken_file(tmp_path):
    from videotrans.configure._app_settings import AppSettings
    path = str(tmp_path / 'cfg.json')
    AppSettings(_json_path=path).parse_init({'crf': 30})
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{"crf": 3')  # half-written by another process
    assert AppSettings(_json_path=path).get('crf') == 30


def test_app_params_survive_a_broken_file(tmp_path):
    from videotrans.configure._app_params import AppParams
    path = str(tmp_path / 'params.json')
    AppParams(_json_path=path).getset_params({'voice_role': 'vi-VN-NamMinhNeural'})
    with open(path, 'w', encoding='utf-8') as f:
        f.write('')
    assert AppParams(_json_path=path).get('voice_role') == 'vi-VN-NamMinhNeural'

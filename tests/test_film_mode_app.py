"""App wiring of film dubbing: task options, prompt, per-line voices, original audio track."""
import json
from types import SimpleNamespace

import pytest

from videotrans.task._stage_assemble import AssembleMixin
from videotrans.task._stage_film import FilmMixin
from videotrans.task.taskcfg import TaskCfgVTT
from videotrans.translator._base import BaseTrans
from videotrans.tts._base import BaseTTS


def test_film_mode_turns_on_separation_and_speakers():
    task = SimpleNamespace(cfg=TaskCfgVTT(film_mode=True), do_diarize=False)
    FilmMixin._apply_film_mode(task)
    assert task.cfg.is_separate and task.cfg.embed_bgm and task.cfg.enable_diariz and task.do_diarize
    off = SimpleNamespace(cfg=TaskCfgVTT(), do_diarize=False)
    FilmMixin._apply_film_mode(off)
    assert not off.cfg.is_separate and not off.do_diarize


class _Task(FilmMixin):
    def __init__(self, tmp_path, voice_role='HoaiMy(Female/VN)', tts_type=0, cast_file=''):
        self.cfg = TaskCfgVTT(film_mode=True, cache_folder=str(tmp_path), target_dir=str(tmp_path / 'out'),
                              voice_role=voice_role, pitch='+0Hz', tts_type=tts_type, target_language_code='vi',
                              film_cast_file=cast_file)
        self.should_dubbing = True
        self.messages = []

    def signal(self, text='', **kw):
        self.messages.append(text)


def test_film_cast_from_saved_stats(tmp_path):
    (tmp_path / 'out').mkdir()
    (tmp_path / 'speaker.json').write_text(json.dumps(['spk0', 'spk1', 'spk0', 'spk2']), encoding='utf-8')
    (tmp_path / 'film_cast.json').write_text(json.dumps({
        'spk0': {'gender': 'male', 'f0': 120, 'lines': 2},
        'spk1': {'gender': 'female', 'f0': 210, 'lines': 1},
        'spk2': {'gender': 'male', 'f0': 110, 'lines': 1}}), encoding='utf-8')
    task = _Task(tmp_path)
    task._film_voice_list = lambda: ['No', 'HoaiMy(Female/VN)', 'NamMinh(Male/VN)']
    assert task._film_line_voice(0) == {'voice': 'NamMinh(Male/VN)', 'pitch': '+0Hz'}
    assert task._film_line_voice(1) == {'voice': 'HoaiMy(Female/VN)', 'pitch': '+0Hz'}
    assert task._film_line_voice(3) == {'voice': 'NamMinh(Male/VN)', 'pitch': '-8Hz'}  # second male shares the voice
    assert task._film_line_voice(9) is None
    assert (tmp_path / 'out' / 'film_cast.json').exists()
    cast = task._film_translation_cast([{'line': i + 1} for i in range(4)])
    assert '1 spk0; 2 spk1; 3 spk0; 4 spk2' in cast['srt'] and 'block index' not in cast['text']


def test_film_cast_needs_speakers(tmp_path):
    task = _Task(tmp_path)
    assert task._film_cast() is None and task._film_line_voice(0) is None
    (tmp_path / 'speaker.json').write_text(json.dumps(['spk0', 'spk0']), encoding='utf-8')
    task2 = _Task(tmp_path)
    assert task2._film_cast() is None


def test_clone_voice_is_left_alone(tmp_path):
    (tmp_path / 'out').mkdir()
    (tmp_path / 'speaker.json').write_text(json.dumps(['spk0', 'spk1']), encoding='utf-8')
    (tmp_path / 'film_cast.json').write_text(json.dumps({
        'spk0': {'gender': 'male', 'lines': 1}, 'spk1': {'gender': 'female', 'lines': 1}}), encoding='utf-8')
    task = _Task(tmp_path, voice_role='clone')
    assert task._film_line_voice(0) is None


def _trans(cast_info, aisendsrt):
    t = BaseTrans.__new__(BaseTrans)
    t.text_list = [{'line': 1, 'time': '00:00:01,000 --> 00:00:02,000', 'text': 'hi'}]
    t.common_target_code = 'vi'
    t.target_code = 'Vietnamese'
    t.ainame = 'chatgpt'
    t.aisendsrt = aisendsrt
    t.cast_info = cast_info
    t.translate_type, t.api_url, t.model_name, t.source_code = 0, '', '', 'en'
    return t


@pytest.mark.parametrize('aisendsrt', [True, False])
def test_cast_goes_into_prompt_and_cache_key(aisendsrt):
    cast = {'srt': '## CHARACTERS srt', 'text': '## CHARACTERS text'}
    with_cast, without = _trans(cast, aisendsrt), _trans(None, aisendsrt)
    want = '## CHARACTERS srt' if aisendsrt else '## CHARACTERS text'
    assert want in with_cast._set_context()
    assert '## CHARACTERS' not in without._set_context()
    assert with_cast._get_key(['hi']) != without._get_key(['hi'])


def test_item_pitch():
    tts = SimpleNamespace(pitch='+0Hz')
    assert BaseTTS._item_pitch(tts, {'pitch': '-8Hz'}) == '-8Hz'
    assert BaseTTS._item_pitch(tts, {'pitch': '15hz'}) == '+15Hz'
    assert BaseTTS._item_pitch(tts, {}) == '+0Hz'
    assert BaseTTS._item_pitch(tts, {'pitch': 'loud'}) == '+0Hz'


def _asm(film=True, autorate=False, audio=1):
    return SimpleNamespace(
        cfg=TaskCfgVTT(film_mode=film, video_autorate=autorate, name='D:/movies/a b.mkv',
                       target_language='vi', source_language='en'),
        should_dubbing=True, video_info={'streams_audio': audio})


def test_original_audio_track_args():
    cmd_in = ['-i', 'novoice.mp4', '-i', 'dub.m4a', '-i', 'end.srt', '-map', '0:v', '-map', '1:a', '-map', '2:s']
    AssembleMixin._add_original_audio(_asm(), cmd_in, cmd_in, '-map', '.mp4')
    assert cmd_in[6:8] == ['-i', 'D:/movies/a b.mkv']
    i = cmd_in.index('3:a:0')
    assert cmd_in[i - 1] == '-map'
    assert cmd_in[cmd_in.index('-c:a:1') + 1] == 'aac'
    assert '-disposition:a:1' in cmd_in


@pytest.mark.parametrize('kw', [dict(film=False), dict(autorate=True), dict(audio=0)])
def test_original_audio_track_skipped(kw):
    cmd = ['-i', 'a', '-filter_complex', 'x']
    out = []
    AssembleMixin._add_original_audio(_asm(**kw), cmd, out, '-filter_complex', '.mp4')
    assert cmd == ['-i', 'a', '-filter_complex', 'x'] and out == []



def test_clone_speaks_with_each_speakers_sample(tmp_path):
    from videotrans import tts
    (tmp_path / 'out').mkdir()
    for s in ('a', 'b'):
        (tmp_path / f'{s}.wav').write_bytes(b'RIFF')
    (tmp_path / 'speaker.json').write_text(json.dumps(['spk0', 'spk1', 'spk2']), encoding='utf-8')
    (tmp_path / 'film_cast.json').write_text(json.dumps({
        'spk0': {'gender': 'male', 'lines': 1, 'sample': str(tmp_path / 'a.wav'), 'sample_text': 'hi'},
        'spk1': {'gender': 'female', 'lines': 1, 'sample': str(tmp_path / 'b.wav'), 'sample_text': 'yo'},
        'spk2': {'gender': 'male', 'lines': 1}}), encoding='utf-8')
    task = _Task(tmp_path, voice_role='clone', tts_type=tts.F5_TTS)
    v = task._film_line_voice(1)
    assert v['voice'] == 'clone' and v['ref'] == str(tmp_path / 'b.wav') and v['ref_text'] == 'yo'
    assert task._film_line_voice(2) is None   # no sample: the usual per-line reference


def test_cast_file_names_and_voices(tmp_path):
    from videotrans.util import film_series as fs
    (tmp_path / 'out').mkdir()
    cast = tmp_path / 'show.json'
    fs.save(cast, {'version': 1, 'model': 'm', 'characters': [
        {'id': 'c1', 'name': 'Lan', 'gender': 'female', 'voices': {'0': {'voice': 'HoaiMy(Female/VN)', 'pitch': '+5Hz'}}},
        {'id': 'c2', 'name': 'Minh', 'gender': 'male', 'voices': {}}]})
    (tmp_path / 'speaker.json').write_text(json.dumps(['spk0', 'spk1', 'spk0']), encoding='utf-8')
    (tmp_path / 'film_cast.json').write_text(json.dumps({
        'spk0': {'gender': 'male', 'lines': 2, 'character': 'c2'},
        'spk1': {'gender': 'female', 'lines': 1, 'character': 'c1'}}), encoding='utf-8')
    task = _Task(tmp_path, cast_file=str(cast))
    task._film_voice_list = lambda: ['HoaiMy(Female/VN)', 'NamMinh(Male/VN)']
    assert task._film_line_voice(1) == {'voice': 'HoaiMy(Female/VN)', 'pitch': '+5Hz'}
    assert task._film_line_voice(0)['voice'] == 'NamMinh(Male/VN)'
    # the automatic choice is kept in the cast file for the next episodes
    assert fs.voice_for(fs.by_id(fs.load(cast))['c2'], 0) == {'voice': 'NamMinh(Male/VN)', 'pitch': '+0Hz'}
    cast_text = task._film_translation_cast([{'line': 1}, {'line': 2}, {'line': 3}])['srt']
    assert '- Minh: male' in cast_text and '2 Lan' in cast_text

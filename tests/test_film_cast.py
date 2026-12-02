"""Film dubbing helpers: pitch, gender, voices and the cast prompt (videotrans/util/film_cast.py)."""
import numpy as np
import pytest

from videotrans.util import film_cast as fc

SR = 16000


def _voice(f0, seconds=1.0, sr=SR, seed=0):
    """A buzzy vowel-like tone with harmonics and a little noise."""
    t = np.arange(int(seconds * sr)) / sr
    x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 6))
    x += 0.05 * np.random.default_rng(seed).standard_normal(len(t))
    return (0.3 * x / np.abs(x).max()).astype(np.float32)


@pytest.mark.parametrize('f0', [95, 120, 150, 190, 220, 260])
def test_estimate_f0_finds_the_fundamental(f0):
    est = fc.estimate_f0(_voice(f0), SR)
    assert len(est) > 20
    assert np.median(est) == pytest.approx(f0, rel=0.04)


def test_estimate_f0_ignores_silence_and_short_input():
    assert len(fc.estimate_f0(np.zeros(SR, dtype=np.float32), SR)) == 0
    assert len(fc.estimate_f0(np.zeros(100, dtype=np.float32), SR)) == 0


def test_classify_gender():
    assert fc.classify_gender([120] * 30) == ('male', 120.0)
    assert fc.classify_gender([210] * 30) == ('female', 210.0)
    assert fc.classify_gender([120] * 5)[0] == 'unknown'


def test_analyse_speakers_on_a_wav(tmp_path):
    import soundfile as sf
    sr = 44100  # also checks the downsampling path
    parts, subs, speakers, t = [], [], [], 0
    for spk, f0 in [('spk0', 115), ('spk1', 215), ('spk0', 125), ('spk2', 240), ('spk1', 205)]:
        x = _voice(f0, 1.2, sr)
        gap = np.zeros(int(0.3 * sr), dtype=np.float32)
        subs.append({'start_time': int(t * 1000), 'end_time': int((t + 1.2) * 1000)})
        speakers.append(spk)
        parts += [x, gap]
        t += 1.5
    sf.write(str(tmp_path / 'v.wav'), np.concatenate(parts), sr)
    stats = fc.analyse_speakers(str(tmp_path / 'v.wav'), speakers, subs)
    assert {k: v['gender'] for k, v in stats.items()} == {'spk0': 'male', 'spk1': 'female', 'spk2': 'female'}
    assert stats['spk0']['lines'] == 2 and stats['spk2']['lines'] == 1
    assert stats['spk0']['f0'] == pytest.approx(120, rel=0.06)


@pytest.mark.parametrize('name,gender', [
    ('HoaiMy(Female/VN)', 'female'), ('NamMinh(Male/VN)', 'male'), ('vi-VN-HoaiMyNeural', None),
    ('晓晓 女', 'female'), ('云希 男', 'male'), ('Giọng nữ', 'female'), ('Giọng nam', 'male'), ('clone', None),
])
def test_voice_gender(name, gender):
    assert fc.voice_gender(name) == gender


EDGE_VI = ['No', 'HoaiMy(Female/VN)', 'NamMinh(Male/VN)']


def test_assign_voices_by_gender_with_pitch_for_shared_voices():
    stats = {'spk0': {'gender': 'male', 'lines': 30}, 'spk1': {'gender': 'female', 'lines': 20},
             'spk2': {'gender': 'female', 'lines': 5}, 'spk3': {'gender': 'male', 'lines': 2}}
    out = fc.assign_voices(stats, EDGE_VI, 'HoaiMy(Female/VN)', '+0Hz', shift_pitch=True)
    assert out['spk0'] == {'voice': 'NamMinh(Male/VN)', 'pitch': '+0Hz'}  # main character is male
    assert out['spk1'] == {'voice': 'HoaiMy(Female/VN)', 'pitch': '+0Hz'}
    assert out['spk2'] == {'voice': 'HoaiMy(Female/VN)', 'pitch': '-8Hz'}
    assert out['spk3'] == {'voice': 'NamMinh(Male/VN)', 'pitch': '-8Hz'}


def test_assign_voices_main_character_keeps_chosen_voice_when_gender_matches():
    stats = {'a': {'gender': 'female', 'lines': 9}, 'b': {'gender': 'female', 'lines': 3}}
    voices = ['No', 'V1(Female)', 'V2(Female)', 'V3(Male)']
    out = fc.assign_voices(stats, voices, 'V2(Female)', '+5Hz', shift_pitch=False)
    assert out == {'a': {'voice': 'V2(Female)', 'pitch': '+5Hz'}, 'b': {'voice': 'V1(Female)', 'pitch': '+5Hz'}}


def test_assign_voices_without_gender_names_spreads_voices():
    stats = {s: {'gender': g, 'lines': n} for s, g, n in [('a', 'male', 5), ('b', 'female', 4), ('c', 'unknown', 3)]}
    out = fc.assign_voices(stats, ['No', 'x', 'y', 'z'], 'x')
    assert sorted(v['voice'] for v in out.values()) == ['x', 'y', 'z']


def test_assign_voices_nothing_usable():
    assert fc.assign_voices({'a': {'gender': 'male', 'lines': 1}}, ['No', 'clone'], 'No') == {}


def test_cast_prompt():
    stats = {'spk0': {'gender': 'male', 'lines': 3}, 'spk1': {'gender': 'female', 'lines': 2}}
    pairs = [(1, 'spk0'), (2, 'spk0'), (3, 'spk1'), (4, 'spk0'), (5, 'spk1')]
    text = fc.cast_prompt(stats, pairs)
    assert '- spk0: male, 3 lines' in text and '- spk1: female, 2 lines' in text
    assert '1-2 spk0; 3 spk1; 4 spk0; 5 spk1' in text
    assert 'anh/em' in text
    assert 'block index' not in fc.cast_prompt(stats, pairs, with_lines=False)
    assert fc.cast_prompt({'spk0': {'gender': 'male', 'lines': 3}}, pairs) == ''


def test_cast_roundtrip(tmp_path):
    stats = {'spk0': {'gender': 'male', 'f0': 120.0, 'lines': 3}, 'spk1': {'gender': 'female', 'f0': 0.0, 'lines': 1}}
    voices = {'spk0': {'voice': 'NamMinh(Male/VN)', 'pitch': '+0Hz'}}
    fc.save_cast(tmp_path / 'c.json', stats, voices)
    assert fc.load_cast(tmp_path / 'c.json') == (stats, voices)



# --- voice samples for cloning (F5) -------------------------------------------------------
def _sub(i, a, b, text='x'):
    return {'line': i + 1, 'start_time': a, 'end_time': b, 'text': text}


def test_sample_candidates_skip_overlaps_and_short_lines():
    from videotrans.util.film_cast import sample_candidates
    spk = ['A', 'B', 'A', 'A', 'B']
    subs = [_sub(0, 0, 3000), _sub(1, 3100, 6000), _sub(2, 7000, 7500), _sub(3, 9000, 12000), _sub(4, 20000, 40000)]
    c = sample_candidates(spk, subs)
    assert c['A'] == [3]          # 0 touches B's line, 2 is too short
    assert 'B' not in c           # 1 touches A's line, 4 is too long


def test_build_samples_prefers_voiced_lines(tmp_path):
    import soundfile as sf
    from videotrans.util.film_cast import build_samples
    sr = 16000
    t = np.arange(sr * 3) / sr
    voiced = (0.5 * np.sin(2 * np.pi * 140 * t)).astype(np.float32)
    noise = (0.3 * np.random.default_rng(0).standard_normal(sr * 3)).astype(np.float32)
    gap = np.zeros(sr, dtype=np.float32)
    audio = np.concatenate([noise, gap, voiced, gap, voiced, gap, voiced])
    wav = tmp_path / 'v.wav'
    sf.write(str(wav), audio, sr)
    subs = [_sub(0, 0, 3000, 'noise'), _sub(1, 4000, 7000, 'one'), _sub(2, 8000, 11000, 'two'),
            _sub(3, 12000, 15000, 'three')]
    out = build_samples(str(wav), ['A'] * 4, subs, tmp_path / 's')
    assert out['A']['sample_text'] == 'one two three'
    x, got_sr = sf.read(out['A']['sample'])
    assert got_sr == sr and 8.5 < len(x) / sr < 9.5


def test_cast_prompt_uses_character_names():
    from videotrans.util.film_cast import cast_prompt
    stats = {'spk0': {'gender': 'male', 'lines': 2}, 'spk1': {'gender': 'female', 'lines': 1}}
    text = cast_prompt(stats, [(1, 'spk0'), (2, 'spk1')], names={'spk0': 'Minh'})
    assert '- Minh: male' in text and '1 Minh; 2 spk1' in text

"""Cast file of a series (videotrans/util/film_series.py)."""
import numpy as np

from videotrans.util import film_series as fs


def _vec(*xs):
    v = np.zeros(8, dtype=np.float32)
    for i, x in enumerate(xs):
        v[i] = x
    return list(v)


def test_load_missing_and_broken(tmp_path):
    assert fs.load(tmp_path / 'none.json')['characters'] == []
    bad = tmp_path / 'bad.json'
    bad.write_text('{"characters": [{"name": "no id"}, 3]}', encoding='utf-8')
    assert fs.load(bad)['characters'] == []


def test_match_is_one_to_one_and_thresholded():
    data = {'model': 'm', 'characters': [{'id': 'c1', 'embedding': _vec(1, 0)}, {'id': 'c2', 'embedding': _vec(0, 1)}]}
    emb = {'spk0': _vec(0.9, 0.1), 'spk1': _vec(0.95, 0.05), 'spk2': _vec(0.1, 1), 'spk3': _vec(0, 0, 1)}
    m = fs.match(emb, data, 'm', threshold=0.6)
    assert m['spk1'][0] == 'c1' and m['spk2'][0] == 'c2'
    assert 'spk0' not in m and 'spk3' not in m       # c1 is taken by the closer speaker; spk3 is nobody
    assert fs.match(emb, data, 'other-model') == {}


def test_merge_adds_new_characters_and_samples(tmp_path):
    cast = tmp_path / 'show.json'
    sample = tmp_path / 'spk1.wav'
    sample.write_bytes(b'RIFF')
    data = {'model': '', 'characters': [{'id': 'c1', 'name': 'An', 'embedding': _vec(1, 0), 'episodes': 1}]}
    stats = {'spk0': {'gender': 'male', 'lines': 10}, 'spk1': {'gender': 'female', 'lines': 5,
                                                              'sample': str(sample), 'sample_text': 'hello'},
             'spk2': {'gender': 'male', 'lines': 1}}
    emb = {'spk0': _vec(0.8, 0.2), 'spk1': _vec(0, 1), 'spk2': _vec(0, 0, 1)}
    found = fs.merge_episode(data, cast, stats, emb, {'spk0': ('c1', 0.9)}, 'titanet', name_fmt='Nhân vật {}')
    assert found == {'spk0': 'c1', 'spk1': 'c2'}       # spk2 has too few lines
    c2 = fs.by_id(data)['c2']
    assert c2['name'] == 'Nhân vật 2' and c2['gender'] == 'female'
    assert fs.sample_of(c2, cast) == (str(fs.samples_dir(cast) / 'c2.wav'), 'hello')
    c1 = fs.by_id(data)['c1']
    assert c1['episodes'] == 2 and abs(np.linalg.norm(c1['embedding']) - 1) < 1e-5
    assert data['model'] == 'titanet'
    fs.save(cast, data)
    assert fs.by_id(fs.load(cast))['c2']['name'] == 'Nhân vật 2'


def test_voices_per_channel():
    char = {'id': 'c1'}
    assert fs.voice_for(char, 0) is None
    fs.set_voice(char, 0, 'NamMinh(Male/VN)', '-8Hz')
    fs.set_voice(char, 24, 'clone')
    assert fs.voice_for(char, 0) == {'voice': 'NamMinh(Male/VN)', 'pitch': '-8Hz'}
    assert fs.voice_for(char, '24') == {'voice': 'clone', 'pitch': '+0Hz'}
    assert fs.voice_for(char, 1) is None


def test_ids_and_names():
    data = {'characters': [{'id': 'c1', 'name': 'Character 2'}, {'id': 'c7', 'name': 'B'}]}
    assert fs.new_id(data) == 'c8'
    assert fs.default_name(data) == 'Character 3'

# -*- coding: utf-8 -*-
"""Cast file of a series (F3): characters kept from one episode to the next.

A cast file is a JSON file the user picks once per film or series.  Each
character has a name, a gender, a voice print (speaker embedding), the voice
chosen for each dubbing channel and a clean voice sample (for voice cloning
and so the user can hear who it is).  Samples live next to the file, in
"<file name>_samples/".

For every episode the detected speakers are compared with the saved voice
prints.  A speaker that sounds like a saved character gets that character's
name and voice; other speakers are added as new characters ("Character 3"),
so the user can name them and choose voices in the cast dialog, and the next
episode finds them.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

VERSION = 1
MIN_LINES_NEW = 3        # speakers with fewer lines are not added as characters
DEFAULT_THRESHOLD = 0.6  # cosine similarity of voice prints to count as the same character


def empty() -> dict:
    return {'version': VERSION, 'model': '', 'characters': []}


def samples_dir(cast_path) -> Path:
    p = Path(cast_path)
    return p.with_name(f'{p.stem}_samples')


def load(path) -> dict:
    """The cast file, or an empty cast when it does not exist or cannot be read."""
    if not path:
        return empty()
    try:
        from videotrans.configure._atomic_json import read_json_dict
        data = read_json_dict(path)
    except Exception:
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = None
    if not isinstance(data, dict):
        return empty()
    data.setdefault('version', VERSION)
    data.setdefault('model', '')
    chars = data.get('characters')
    data['characters'] = [c for c in chars if isinstance(c, dict) and c.get('id')] if isinstance(chars, list) else []
    return data


def save(path, data: dict) -> None:
    from videotrans.configure._atomic_json import atomic_write_text
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def by_id(data: dict) -> Dict[str, dict]:
    return {c['id']: c for c in data.get('characters', [])}


def new_id(data: dict) -> str:
    nums = [int(m.group(1)) for c in data.get('characters', []) if (m := re.fullmatch(r'c(\d+)', str(c.get('id'))))]
    return f'c{max(nums, default=0) + 1}'


def default_name(data: dict, fmt: str = 'Character {}') -> str:
    used = {c.get('name') for c in data.get('characters', [])}
    k = len(data.get('characters', [])) + 1
    while fmt.format(k) in used:
        k += 1
    return fmt.format(k)


def _unit(v) -> Optional[np.ndarray]:
    a = np.asarray(v, dtype=np.float32).ravel()
    n = float(np.linalg.norm(a)) if a.size else 0.0
    return a / n if n > 0 else None


def match(embeddings: Dict[str, Sequence[float]], data: dict, model: str,
          threshold: float = DEFAULT_THRESHOLD) -> Dict[str, Tuple[str, float]]:
    """{speaker: (character id, similarity)} for speakers that sound like a saved character.

    One speaker per character, best pairs first.  Voice prints made by a
    different embedding model cannot be compared and are ignored.
    """
    if data.get('model') and model and data.get('model') != model:
        return {}
    chars = [(c['id'], _unit(c.get('embedding'))) for c in data.get('characters', []) if c.get('embedding')]
    spks = [(s, _unit(e)) for s, e in embeddings.items()]
    pairs = []
    for s, se in spks:
        for cid, ce in chars:
            if se is None or ce is None or se.shape != ce.shape:
                continue
            pairs.append((float(se @ ce), s, cid))
    pairs.sort(reverse=True)
    out: Dict[str, Tuple[str, float]] = {}
    taken = set()
    for sim, s, cid in pairs:
        if sim < threshold:
            break
        if s in out or cid in taken:
            continue
        out[s] = (cid, round(sim, 3))
        taken.add(cid)
    return out


def merge_episode(data: dict, cast_path, stats: Dict[str, dict], embeddings: Dict[str, Sequence[float]],
                  matches: Dict[str, Tuple[str, float]], model: str,
                  name_fmt: str = 'Character {}') -> Dict[str, str]:
    """Fold one episode into the cast; returns {speaker: character id}.

    Matched characters get their voice print averaged with this episode's
    and a sample if they had none.  Unmatched speakers with enough lines and
    a voice print become new characters.
    """
    if model and not data.get('model'):
        data['model'] = model
    chars = by_id(data)
    out: Dict[str, str] = {}
    sdir = samples_dir(cast_path)

    def keep_sample(char, st):
        src = st.get('sample')
        if char.get('sample') and (sdir / char['sample']).exists():
            return
        if not src or not Path(src).exists():
            return
        sdir.mkdir(parents=True, exist_ok=True)
        name = f"{char['id']}.wav"
        shutil.copy2(src, sdir / name)
        char['sample'] = name
        char['sample_text'] = st.get('sample_text', '')

    for spk, (cid, _sim) in matches.items():
        char = chars.get(cid)
        if not char:
            continue
        old, new = _unit(char.get('embedding')), _unit(embeddings.get(spk))
        if old is not None and new is not None and old.shape == new.shape:
            k = int(char.get('episodes', 1))
            char['embedding'] = [round(float(v), 6) for v in _unit(old * k + new)]
            char['episodes'] = k + 1
        st = stats.get(spk, {})
        if char.get('gender', 'unknown') == 'unknown' and st.get('gender') in ('male', 'female'):
            char['gender'] = st['gender']
        keep_sample(char, st)
        out[spk] = cid

    order = sorted(stats, key=lambda s: -stats[s].get('lines', 0))
    for spk in order:
        if spk in out or spk not in embeddings or _unit(embeddings[spk]) is None:
            continue
        st = stats[spk]
        if st.get('lines', 0) < MIN_LINES_NEW:
            continue
        cid = new_id(data)
        char = {'id': cid, 'name': default_name(data, name_fmt), 'gender': st.get('gender', 'unknown'),
                'f0': st.get('f0', 0), 'embedding': [round(float(v), 6) for v in _unit(embeddings[spk])],
                'episodes': 1, 'voices': {}}
        keep_sample(char, st)
        data['characters'].append(char)
        chars[cid] = char
        out[spk] = cid
    return out


def voice_for(char: dict, tts_type) -> Optional[dict]:
    """{'voice', 'pitch'} the character uses on this dubbing channel, or None."""
    v = (char.get('voices') or {}).get(str(tts_type))
    if isinstance(v, dict) and v.get('voice'):
        return {'voice': v['voice'], 'pitch': v.get('pitch') or '+0Hz'}
    return None


def set_voice(char: dict, tts_type, voice: str, pitch: str = '+0Hz') -> None:
    char.setdefault('voices', {})[str(tts_type)] = {'voice': voice, 'pitch': pitch}


def sample_of(char: dict, cast_path) -> Optional[Tuple[str, str]]:
    """(wav path, text) of the character's saved sample, or None."""
    name = char.get('sample')
    if not name:
        return None
    p = samples_dir(cast_path) / name
    return (str(p), char.get('sample_text', '')) if p.exists() else None

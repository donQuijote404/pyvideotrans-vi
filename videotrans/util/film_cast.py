# -*- coding: utf-8 -*-
"""Film dubbing: who speaks each line, their gender, and the voice they get.

- Speakers come from diarization (speaker.json: one label per source subtitle).
- Gender is guessed from the median pitch (F0) of each speaker's speech:
  adult male voices sit around 85-165 Hz, female ones around 165-255 Hz.
- Each speaker gets a voice of the matching gender from the dubbing channel's
  list.  When several speakers share a voice (Edge-TTS has one male and one
  female Vietnamese voice) their pitch is shifted so they still sound apart.
- The cast is also written into the LLM translation prompt so pronouns
  (anh/em/chị/cậu/tôi...) stay consistent between the same characters.

Only numpy and soundfile are needed here.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger('VideoTrans')

MALE_MAX_F0 = 165.0  # Hz; below is male, above is female
PITCH_OFFSETS = [0, -8, 8, -15, 15, -22, 22]  # Hz, for speakers sharing one voice
_SKIP_VOICES = {'', 'no', 'clone', '-', 'default'}


# ---------------------------------------------------------------------------
# Pitch and gender
# ---------------------------------------------------------------------------
def estimate_f0(x: np.ndarray, sr: int, fmin: float = 60.0, fmax: float = 400.0,
                frame_s: float = 0.04, hop_s: float = 0.02) -> np.ndarray:
    """Pitch of each clearly voiced frame (Hz), by autocorrelation."""
    x = np.asarray(x, dtype=np.float32)
    n = int(frame_s * sr)
    hop = max(1, int(hop_s * sr))
    if n < 8 or len(x) < n:
        return np.zeros(0, dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop].astype(np.float32)
    frames = frames - frames.mean(axis=1, keepdims=True)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    loud = rms > max(1e-3, 0.1 * float(np.percentile(rms, 95)))
    frames = frames[loud] * np.hanning(n).astype(np.float32)
    if len(frames) == 0:
        return np.zeros(0, dtype=np.float32)
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    spec = np.fft.rfft(frames, nfft, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, nfft, axis=1)[:, :n]
    ac = ac / (ac[:, :1] + 1e-9)
    lo = max(1, int(sr / fmax))
    hi = min(n - 1, int(sr / fmin))
    if hi <= lo:
        return np.zeros(0, dtype=np.float32)
    seg = ac[:, lo:hi]
    best = seg.argmax(axis=1)
    peak = seg[np.arange(len(seg)), best]
    voiced = peak > 0.45
    return (sr / (best[voiced] + lo)).astype(np.float32)


def classify_gender(f0: Sequence[float], min_frames: int = 15) -> Tuple[str, float]:
    """('male' | 'female' | 'unknown', median F0)."""
    f0 = np.asarray(f0, dtype=np.float32)
    if len(f0) < min_frames:
        return 'unknown', 0.0
    med = float(np.median(f0))
    return ('male' if med < MALE_MAX_F0 else 'female'), round(med, 1)


def speaker_segments(speakers: Sequence[str], subs: Sequence[dict]) -> Dict[str, List[Tuple[int, int]]]:
    """Speech segments (ms) of each speaker, from per-line labels."""
    out: Dict[str, List[Tuple[int, int]]] = {}
    for spk, it in zip(speakers, subs):
        if spk is None:
            continue
        out.setdefault(str(spk), []).append((int(it['start_time']), int(it['end_time'])))
    return out


def _read_mono(f, start_ms: int, end_ms: int) -> np.ndarray:
    sr = f.samplerate
    # len(f), not f.frames: the old pysoundfile 0.9 that also ships in the
    # environment overwrites soundfile.py and has no .frames
    f.seek(max(0, min(int(start_ms * sr / 1000), len(f))))
    data = f.read(max(0, int((end_ms - start_ms) * sr / 1000)), dtype='float32', always_2d=True)
    return data.mean(axis=1) if len(data) else np.zeros(0, dtype=np.float32)


def analyse_speakers(wav: str, speakers: Sequence[str], subs: Sequence[dict],
                     max_seconds: float = 40.0) -> Dict[str, dict]:
    """{speaker: {'gender', 'f0', 'lines'}} from the longest lines of each speaker."""
    import soundfile as sf
    segs = speaker_segments(speakers, subs)
    lines = Counter(str(s) for s in speakers if s is not None)
    out: Dict[str, dict] = {}
    with sf.SoundFile(str(wav)) as f:
        sr = f.samplerate
        # Pitch does not need more than 16 kHz; average blocks of samples.
        q = max(1, sr // 16000)
        for spk, items in segs.items():
            picked, total = [], 0.0
            for a, b in sorted(items, key=lambda v: v[1] - v[0], reverse=True):
                if total >= max_seconds:
                    break
                picked.append((a, b))
                total += (b - a) / 1000.0
            f0 = []
            for a, b in picked:
                x = _read_mono(f, a, b)
                if q > 1:
                    x = x[:len(x) // q * q].reshape(-1, q).mean(axis=1)
                f0.append(estimate_f0(x, sr // q))
            gender, med = classify_gender(np.concatenate(f0) if f0 else [])
            out[spk] = {'gender': gender, 'f0': med, 'lines': lines.get(spk, 0)}
    return out


# ---------------------------------------------------------------------------
# Voices
# ---------------------------------------------------------------------------
def voice_gender(name: str) -> Optional[str]:
    """Gender written in a voice's display name, e.g. 'HoaiMy(Female/VN)'."""
    s = str(name).lower()
    if re.search(r'female|woman|girl|女|\bnữ\b|\(f\)|-f\b', s):
        return 'female'
    if re.search(r'\bmale|\bman\b|boy|男|\bnam\b|\(m\)|-m\b', s):
        return 'male'
    return None


def _pitch(base: str, offset: int) -> str:
    try:
        hz = int(str(base).replace('Hz', '').strip() or 0)
    except ValueError:
        hz = 0
    hz += offset
    return f'+{hz}Hz' if hz >= 0 else f'{hz}Hz'


def assign_voices(stats: Dict[str, dict], voices: Sequence[str], default_voice: str,
                  base_pitch: str = '+0Hz', shift_pitch: bool = False) -> Dict[str, dict]:
    """{speaker: {'voice', 'pitch'}}; the speaker with most lines is handled first."""
    usable = [v for v in dict.fromkeys(voices) if str(v).strip().lower() not in _SKIP_VOICES]
    if default_voice and str(default_voice).strip().lower() not in _SKIP_VOICES and default_voice not in usable:
        usable.insert(0, default_voice)
    if not usable:
        return {}
    used: Counter = Counter()
    out: Dict[str, dict] = {}
    order = sorted(stats, key=lambda s: (-stats[s].get('lines', 0), s))
    for i, spk in enumerate(order):
        g = stats[spk].get('gender', 'unknown')
        dg = voice_gender(default_voice) if default_voice in usable else None
        if i == 0 and default_voice in usable and (g == 'unknown' or dg in (None, g)):
            v = default_voice
        else:
            same = [v for v in usable if voice_gender(v) == g] if g in ('male', 'female') else []
            cands = same or [v for v in usable if voice_gender(v) is None] or usable
            v = min(cands, key=lambda c: (used[c], c != default_voice, usable.index(c)))
        k = used[v]
        used[v] += 1
        out[spk] = {'voice': v,
                    'pitch': _pitch(base_pitch, PITCH_OFFSETS[k % len(PITCH_OFFSETS)] if shift_pitch else 0)}
    return out


# ---------------------------------------------------------------------------
# Translation prompt
# ---------------------------------------------------------------------------
def _ranges(numbers: Sequence[int]) -> str:
    parts, start, prev = [], None, None
    for n in numbers:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            parts.append(f'{start}' if start == prev else f'{start}-{prev}')
            start = prev = n
    if start is not None:
        parts.append(f'{start}' if start == prev else f'{start}-{prev}')
    return ','.join(parts)


def cast_prompt(stats: Dict[str, dict], line_speakers: Sequence[Tuple[int, str]], with_lines: bool = True) -> str:
    """Prompt section describing the characters, for LLM translation."""
    if not stats or len(stats) < 2:
        return ''
    names = {'male': 'male', 'female': 'female', 'unknown': 'unknown gender'}
    rows = [f'- {spk}: {names.get(st.get("gender"), "unknown gender")}, {st.get("lines", 0)} lines'
            for spk, st in sorted(stats.items(), key=lambda kv: -kv[1].get('lines', 0))]
    text = ('## CHARACTERS (FILM DIALOGUE)\n'
            'This is dialogue from a film. Speakers were detected automatically:\n' + '\n'.join(rows) + '\n')
    if with_lines and line_speakers:
        # Consecutive lines of the same speaker are joined: "1-3,7" means blocks 1, 2, 3 and 7.
        runs: List[Tuple[str, List[int]]] = []
        for line, spk in line_speakers:
            if runs and runs[-1][0] == spk and runs[-1][1][-1] == line - 1:
                runs[-1][1].append(line)
            else:
                runs.append((spk, [line]))
        text += 'Speaker of each subtitle block (by block index): ' + '; '.join(
            f'{_ranges(lines)} {spk}' for spk, lines in runs) + '\n'
    text += ('- Work out how the characters relate (family, friends, boss, strangers, lovers) from the dialogue, '
             'and keep the way each pair addresses each other consistent for the whole film. '
             'For Vietnamese choose the pronouns (anh/em, chị/em, cậu/tớ, tôi/bạn, ông/cháu, tao/mày...) '
             'from that relationship and the genders above, and do not switch them between blocks.\n'
             '- Never write speaker labels or names of this list into the translation.\n')
    return text


def save_cast(path, stats: Dict[str, dict], voices: Dict[str, dict]) -> None:
    data = {spk: {**stats.get(spk, {}), **voices.get(spk, {})} for spk in stats}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def load_cast(path) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    stats = {k: {x: v[x] for x in ('gender', 'f0', 'lines') if x in v} for k, v in data.items()}
    voices = {k: {x: v[x] for x in ('voice', 'pitch') if x in v} for k, v in data.items() if 'voice' in v}
    return stats, voices

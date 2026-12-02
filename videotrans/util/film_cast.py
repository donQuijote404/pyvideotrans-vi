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
                  base_pitch: str = '+0Hz', shift_pitch: bool = False,
                  taken: Sequence[str] = ()) -> Dict[str, dict]:
    """{speaker: {'voice', 'pitch'}}; the speaker with most lines is handled first.

    taken: voices already given to other characters (from the cast file), so
    new speakers prefer other voices or get a different pitch.
    """
    usable = [v for v in dict.fromkeys(voices) if str(v).strip().lower() not in _SKIP_VOICES]
    if default_voice and str(default_voice).strip().lower() not in _SKIP_VOICES and default_voice not in usable:
        usable.insert(0, default_voice)
    if not usable:
        return {}
    used: Counter = Counter(v for v in taken if v in usable)
    out: Dict[str, dict] = {}
    order = sorted(stats, key=lambda s: (-stats[s].get('lines', 0), s))
    for i, spk in enumerate(order):
        g = stats[spk].get('gender', 'unknown')
        dg = voice_gender(default_voice) if default_voice in usable else None
        if i == 0 and not taken and default_voice in usable and (g == 'unknown' or dg in (None, g)):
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


def cast_prompt(stats: Dict[str, dict], line_speakers: Sequence[Tuple[int, str]], with_lines: bool = True,
                names: Optional[Dict[str, str]] = None) -> str:
    """Prompt section describing the characters, for LLM translation.

    names: display name of speakers that are known characters (cast file).
    """
    if not stats or len(stats) < 2:
        return ''
    genders = {'male': 'male', 'female': 'female', 'unknown': 'unknown gender'}
    names = names or {}

    def label(spk):
        return names.get(spk) or spk

    rows = [f'- {label(spk)}: {genders.get(st.get("gender"), "unknown gender")}, {st.get("lines", 0)} lines'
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
            f'{_ranges(lines)} {label(spk)}' for spk, lines in runs) + '\n'
    text += ('- Work out how the characters relate (family, friends, boss, strangers, lovers) from the dialogue, '
             'and keep the way each pair addresses each other consistent for the whole film. '
             'For Vietnamese choose the pronouns (anh/em, chị/em, cậu/tớ, tôi/bạn, ông/cháu, tao/mày...) '
             'from that relationship and the genders above, and do not switch them between blocks.\n'
             '- Do not add speaker labels to the translation; keep names that are spoken in the dialogue.\n'
             '- The translation will be dubbed over the original voices: keep each block about as long '
             'to say as the original, using concise, natural spoken words with no added explanations, '
             'but stay clear and faithful to the meaning; never drop information to make it shorter.\n')
    return text


_STAT_KEYS = ('gender', 'f0', 'lines', 'sample', 'sample_text', 'character', 'name')


def save_cast(path, stats: Dict[str, dict], voices: Dict[str, dict]) -> None:
    data = {spk: {**stats.get(spk, {}), **voices.get(spk, {})} for spk in stats}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def load_cast(path) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    stats = {k: {x: v[x] for x in _STAT_KEYS if x in v} for k, v in data.items()}
    voices = {k: {x: v[x] for x in ('voice', 'pitch') if x in v} for k, v in data.items() if 'voice' in v}
    return stats, voices


# ---------------------------------------------------------------------------
# Voice samples for voice cloning (F5)
# ---------------------------------------------------------------------------
SAMPLE_TARGET_S = 8.0   # enough for cloning TTS, short enough for their limits
SAMPLE_MAX_S = 12.0
SAMPLE_MIN_S = 3.0      # less than this is not worth using
_LINE_MIN_S, _LINE_MAX_S = 1.5, 12.0
_SAMPLE_GAP_S = 0.15


def sample_candidates(speakers: Sequence[str], subs: Sequence[dict], gap_ms: int = 200,
                      limit: int = 12) -> Dict[str, List[int]]:
    """Indexes of lines that could go into each speaker's sample, longest first.

    A line is left out when it is too short or long, or when a line of
    another speaker touches it (the voices may overlap there).
    """
    out: Dict[str, List[int]] = {}
    n = min(len(speakers), len(subs))
    for i in range(n):
        spk = speakers[i]
        if spk is None:
            continue
        a, b = int(subs[i]['start_time']), int(subs[i]['end_time'])
        if not (_LINE_MIN_S * 1000 <= b - a <= _LINE_MAX_S * 1000):
            continue
        if i > 0 and speakers[i - 1] != spk and int(subs[i - 1]['end_time']) > a - gap_ms:
            continue
        if i + 1 < n and speakers[i + 1] != spk and int(subs[i + 1]['start_time']) < b + gap_ms:
            continue
        out.setdefault(str(spk), []).append(i)
    for spk in out:
        out[spk] = sorted(out[spk], key=lambda k: int(subs[k]['end_time']) - int(subs[k]['start_time']),
                          reverse=True)[:limit]
    return out


def voiced_ratio(x: np.ndarray, sr: int, frame_s: float = 0.04, hop_s: float = 0.02) -> float:
    """Share of frames with a clear pitch: high for clean speech, low for noise, music or silence."""
    n = int(frame_s * sr)
    hop = max(1, int(hop_s * sr))
    if n < 8 or len(x) < n:
        return 0.0
    frames = 1 + (len(x) - n) // hop
    return min(1.0, len(estimate_f0(x, sr, frame_s=frame_s, hop_s=hop_s)) / max(1, frames))


def build_samples(wav: str, speakers: Sequence[str], subs: Sequence[dict], out_dir) -> Dict[str, dict]:
    """Cut a clean voice sample of each speaker for voice-cloning TTS.

    Picks the speaker's cleanest lines (most voiced frames, nobody else
    talking next to them) up to about 8 seconds, joins them with short
    pauses and writes out_dir/<speaker>.wav.  Returns
    {speaker: {'sample': path, 'sample_text': the words spoken in it}}.
    """
    import soundfile as sf
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cands = sample_candidates(speakers, subs)
    result: Dict[str, dict] = {}
    with sf.SoundFile(str(wav)) as f:
        sr = f.samplerate
        q = max(1, sr // 16000)
        for spk, idxs in cands.items():
            scored = []
            for i in idxs:
                x = _read_mono(f, int(subs[i]['start_time']), int(subs[i]['end_time']))
                if not len(x):
                    continue
                xs = x[:len(x) // q * q].reshape(-1, q).mean(axis=1) if q > 1 else x
                scored.append((voiced_ratio(xs, sr // q), i, x))
            scored.sort(key=lambda t: -t[0])
            picked, total = [], 0.0
            for score, i, x in scored:
                if score < 0.3:
                    break
                dur = len(x) / sr
                if picked and total + dur > SAMPLE_MAX_S:
                    continue
                picked.append((i, x))
                total += dur
                if total >= SAMPLE_TARGET_S:
                    break
            if total < SAMPLE_MIN_S:
                continue
            picked.sort(key=lambda t: t[0])
            gap = np.zeros(int(_SAMPLE_GAP_S * sr), dtype=np.float32)
            audio = np.concatenate([np.concatenate([x, gap]) for _, x in picked])[:-len(gap) or None]
            peak = float(np.abs(audio).max()) if len(audio) else 0.0
            if peak > 0:
                audio = audio * min(1.0, 0.9 / peak)
            path = out_dir / f'{re.sub(r"[^0-9A-Za-z_-]+", "_", spk)}.wav'
            sf.write(str(path), audio.astype(np.float32), sr, subtype='PCM_16')
            text = ' '.join(str(subs[i]['text']).strip() for i, _ in picked).strip()
            result[spk] = {'sample': str(path), 'sample_text': text}
    return result

# -*- coding: utf-8 -*-
"""Film mode: lower the original voices only while someone speaks.

While the dub (or the original dialogue it replaces) is heard, the original
voice track plays at the "under the dub" volume; between the lines it comes
back up, so shouts, laughs and breathing that were never subtitled keep
their weight, as in a dubbed cinema film.  The level changes with short
fades so the change is not heard as a jump.

Works on blocks of the files, so a whole film does not have to fit in memory.
(The Windows build has an old soundfile next to the new one: use len(f), str paths.)
"""
from typing import Sequence, Tuple

import numpy as np

HOP_S = 0.01


def gap_level(under: float, boost: float) -> float:
    """Level between the lines: the "Original voices" level times boost (at most 1),
    so the slider moves both levels together. boost <= 1 keeps one fixed level."""
    return min(1.0, max(0.0, under) * max(1.0, boost))


def speech_mask(ranges_ms: Sequence[Tuple[float, float]], n: int, hop_s: float = HOP_S) -> np.ndarray:
    mask = np.zeros(n, dtype=bool)
    for a, b in ranges_ms:
        i, j = max(0, int(a / 1000 / hop_s)), min(n, int(np.ceil(b / 1000 / hop_s)))
        if j > i:
            mask[i:j] = True
    return mask


def activity_mask(path: str, hop_s: float = HOP_S, thresh_db: float = -45.0, block_s: float = 30.0) -> np.ndarray:
    """True for each hop where the file is louder than thresh_db (RMS)."""
    import soundfile as sf
    out = []
    with sf.SoundFile(str(path)) as f:
        hop = max(1, int(round(f.samplerate * hop_s)))
        block = hop * max(1, int(block_s / hop_s))
        rest = np.zeros((0,), dtype=np.float32)
        while True:
            x = f.read(block, dtype='float32', always_2d=True)
            if len(x) == 0:
                break
            mono = np.concatenate([rest, x.mean(axis=1)])
            k = len(mono) // hop
            frames = mono[:k * hop].reshape(k, hop)
            rest = mono[k * hop:]
            rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
            out.append(20 * np.log10(rms) > thresh_db)
    return np.concatenate(out) if out else np.zeros(0, dtype=bool)


def gain_curve(mask: np.ndarray, low: float, high: float, hop_s: float = HOP_S,
               fade_s: float = 0.15) -> np.ndarray:
    """Gain per hop: low where mask (already at low when the speech starts), high elsewhere."""
    k = max(1, int(round(fade_s / hop_s)))
    m = mask.astype(np.float32)
    if k > 1 and len(m):
        # widen first so the fade ends before the speech, then smooth into a ramp
        m = (np.convolve(m, np.ones(k, dtype=np.float32), mode='same') > 0).astype(np.float32)
        m = np.convolve(m, np.ones(k, dtype=np.float32) / k, mode='same')
    return (high - (high - low) * np.clip(m, 0, 1)).astype(np.float32)


def apply_gain(src: str, out: str, gains: np.ndarray, hop_s: float = HOP_S, block_s: float = 30.0) -> None:
    import soundfile as sf
    centres = (np.arange(len(gains), dtype=np.float64) + 0.5) * hop_s
    with sf.SoundFile(str(src)) as f:
        sr, ch = f.samplerate, f.channels
        block = int(sr * block_s)
        with sf.SoundFile(str(out), 'w', samplerate=sr, channels=ch, subtype='PCM_16') as w:
            pos = 0
            while True:
                x = f.read(block, dtype='float32', always_2d=True)
                if len(x) == 0:
                    break
                t = (pos + np.arange(len(x))) / sr
                g = np.interp(t, centres, gains, left=gains[0] if len(gains) else 1.0,
                              right=gains[-1] if len(gains) else 1.0).astype(np.float32)
                w.write(np.clip(x * g[:, None], -1.0, 1.0))
                pos += len(x)


def duck(src: str, dub: str, out: str, ranges_ms: Sequence[Tuple[float, float]], low: float, high: float,
         hop_s: float = HOP_S) -> int:
    """Write src with its level following the dialogue; returns the number of hops ducked."""
    import soundfile as sf
    with sf.SoundFile(str(src)) as f:
        n = int(np.ceil(len(f) / f.samplerate / hop_s))
    mask = speech_mask(ranges_ms, n, hop_s)
    act = activity_mask(dub, hop_s)[:n]
    mask[:len(act)] |= act
    apply_gain(src, out, gain_curve(mask, low, high, hop_s), hop_s)
    return int(mask.sum())

# -*- coding: utf-8 -*-
"""Slow down parts of a video with one encode instead of cutting it into clips.

The "slow video" alignment used to cut the video at every subtitle, re-encode
each clip as all-intra H.264 with its own setpts, join the clips and encode
the result once more when the final video was made.  That was slow, needed a
lot of temporary disk space and lost quality twice.

Here the slow-down is only worked out: a timeline of segments
(source start, source end, length after slowing).  The final encode applies
it with one piecewise-linear setpts expression, so the video is decoded and
encoded exactly once and every segment gets exactly its target length.

The expression is a balanced tree of if(lt(T, ...)) tests, so its depth grows
with log2 of the number of segments; long ones are passed to ffmpeg through a
file (see filter_script_args).
"""
import json
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

SPEED_FILE = 'video_speed.json'
Segment = Tuple[int, int, int]  # source start ms, source end ms, target length ms


def normalize(segments: Sequence[Sequence[float]]) -> List[Segment]:
    """Sorted segments with positive lengths."""
    out = []
    for s in segments:
        a, b, t = int(round(s[0])), int(round(s[1])), int(round(s[2]))
        if b > a and t > 0:
            out.append((a, b, t))
    out.sort(key=lambda x: x[0])
    return out


def total_ms(segments: Sequence[Segment]) -> int:
    """Length of the video after the slow-down (gaps between segments play at normal speed)."""
    if not segments:
        return 0
    return sum(t for _, _, t in segments) + sum(
        max(0, segments[i + 1][0] - segments[i][1]) for i in range(len(segments) - 1)) + segments[0][0]


def _pieces(segments: Sequence[Segment]) -> List[Tuple[float, float, float]]:
    """(source start s, factor A, offset B) so that new_T = A*T + B for T >= s, in seconds.

    Neighbours with the same speed are merged, and gaps between segments are
    kept at normal speed, so the mapping is continuous and increasing.
    """
    pieces: List[Tuple[float, float, float]] = []
    out_t = segments[0][0] / 1000.0 if segments else 0.0  # before the first segment: unchanged
    pos = segments[0][0] / 1000.0 if segments else 0.0

    def add(s, length_src, length_out):
        nonlocal out_t
        a = length_out / length_src if length_src > 0 else 1.0
        b = out_t - s * a
        if pieces and abs(pieces[-1][1] - a) < 1e-9 and abs(pieces[-1][2] - b) < 1e-6:
            pass  # same line as the previous piece
        else:
            pieces.append((s, a, b))
        out_t += length_out

    if segments and segments[0][0] > 0:
        pieces.append((0.0, 1.0, 0.0))
    for a_ms, b_ms, t_ms in segments:
        s = a_ms / 1000.0
        if s > pos + 1e-9:  # gap: normal speed
            add(pos, s - pos, s - pos)
        add(s, (b_ms - a_ms) / 1000.0, t_ms / 1000.0)
        pos = b_ms / 1000.0
    return pieces


def _num(v: float) -> str:
    return format(v, '.9g')


def setpts_expr(segments: Sequence[Segment]) -> str:
    """setpts expression (in PTS units) for the timeline; '' when nothing changes."""
    segments = normalize(segments)
    pieces = _pieces(segments)
    if not pieces or (len(pieces) == 1 and abs(pieces[0][1] - 1) < 1e-9 and abs(pieces[0][2]) < 1e-9):
        return ''

    def line(p):
        _, a, b = p
        sign = '+' if b >= 0 else '-'
        return f'({_num(a)}*T{sign}{_num(abs(b))})/TB'

    def node(lo, hi):
        if lo == hi:
            return line(pieces[lo])
        mid = (lo + hi + 1) // 2
        return f'if(lt(T,{_num(pieces[mid][0])}),{node(lo, mid - 1)},{node(mid, hi)})'

    return node(0, len(pieces) - 1)


def setpts_filter(segments: Sequence[Segment]) -> str:
    """'setpts=...' with the commas escaped for a filter graph, or ''."""
    expr = setpts_expr(segments)
    return f"setpts={expr.replace(',', chr(92) + ',')}" if expr else ''


def save(cache_folder, segments: Sequence[Sequence[float]]) -> Path:
    p = Path(cache_folder) / SPEED_FILE
    segs = normalize(segments)
    p.write_text(json.dumps({'segments': segs, 'total_ms': total_ms(segs)}), encoding='utf-8')
    return p


def load(cache_folder) -> Optional[List[Segment]]:
    p = Path(cache_folder) / SPEED_FILE
    if not cache_folder or not p.exists():
        return None
    try:
        return normalize(json.loads(p.read_text(encoding='utf-8')).get('segments') or [])
    except (OSError, ValueError, TypeError):
        return None


def clear(cache_folder) -> None:
    if cache_folder:
        (Path(cache_folder) / SPEED_FILE).unlink(missing_ok=True)


def filter_script_args(cmd: List[str], cmd_dir, limit: int = 4000) -> List[str]:
    """Move a long -filter_complex value into a file (Windows limits a command line to 32767 chars).

    Uses ffmpeg's '-/option file' form (ffmpeg 7.0 and later).
    """
    out = list(cmd)
    for i, tok in enumerate(out[:-1]):
        if tok == '-filter_complex' and len(out[i + 1]) > limit:
            name = 'filter_complex.txt'
            Path(cmd_dir, name).write_text(out[i + 1], encoding='utf-8')
            out[i:i + 2] = ['-/filter_complex', name]
            break
    return out

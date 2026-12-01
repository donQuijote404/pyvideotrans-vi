# -*- coding: utf-8 -*-
"""Find subtitles burned into a video and cover them.

How it works:
1. Take a few dozen frames spread over the video and run the PP-OCR text
   detection model (ONNX, about 5 MB) on them.
2. Keep text boxes that look like subtitles (centred, a plausible line height,
   not the same box on almost every frame like a channel logo) and find the
   horizontal band where they sit.
3. Decode only that band over the whole video at a few frames per second and
   note when text is on screen.
4. Turn the result into an ffmpeg filter chain that blurs (or fills) the band
   only while an original subtitle is visible.  The on/off switching goes
   through a sendcmd file, so the command line stays short however many
   subtitles the video has.

The module only needs numpy, scipy, Pillow and onnxruntime, and it calls the
ffmpeg found on PATH.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import subprocess
import threading
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger('VideoTrans')

MODEL_FILE = 'ch_PP-OCRv4_det_infer.onnx'
# Relative to huggingface.co (help_down picks hf-mirror.com when needed).
MODEL_URL = '/SWHL/RapidOCR/resolve/main/PP-OCRv4/ch_PP-OCRv4_det_infer.onnx'

COVER_MODES = ('blur', 'box')
FILTER_NAME = 'overlay@hsc'
BOX_FILTER_NAME = 'drawbox@hsc'

Box = Tuple[float, float, float, float]  # x1, y1, x2, y2 in frame pixels


class DetectCancelled(Exception):
    pass


@dataclass
class CoverRegion:
    x: int
    y: int
    w: int
    h: int
    frame_w: int
    frame_h: int
    line_h: float = 0.0
    intervals: List[Tuple[float, float]] = field(default_factory=list)

    @property
    def at_bottom(self) -> bool:
        return self.y + self.h / 2 >= self.frame_h / 2

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> 'CoverRegion':
        d = dict(d)
        d['intervals'] = [tuple(x) for x in d.get('intervals', [])]
        return cls(**d)


# ---------------------------------------------------------------------------
# Text detection (PP-OCR DBNet)
# ---------------------------------------------------------------------------
class TextDetector:
    _MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    _STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

    def __init__(self, model_path, threads: int = 0):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads or min(8, os.cpu_count() or 4)
        so.log_severity_level = 3
        self.sess = ort.InferenceSession(str(model_path), sess_options=so,
                                         providers=['CPUExecutionProvider'])
        self.inp = self.sess.get_inputs()[0].name
        self._lock = threading.Lock()

    def detect(self, rgb: np.ndarray, max_side: int = 960, thresh: float = 0.3,
               box_thresh: float = 0.5, unclip: float = 1.6) -> List[Box]:
        """Return text boxes (x1, y1, x2, y2) in the pixel space of rgb."""
        from PIL import Image
        from scipy import ndimage

        h, w = rgb.shape[:2]
        scale = min(1.0, max_side / max(h, w))
        nh = max(32, int(round(h * scale / 32)) * 32)
        nw = max(32, int(round(w * scale / 32)) * 32)
        img = rgb if (nh, nw) == (h, w) else np.asarray(
            Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR))
        # The model was trained on BGR input.
        x = (img[:, :, ::-1].astype(np.float32) / 255.0 - self._MEAN) / self._STD
        x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
        with self._lock:
            prob = self.sess.run(None, {self.inp: x})[0][0, 0]

        labels, n = ndimage.label(prob > thresh, structure=np.ones((3, 3), dtype=bool))
        if n == 0:
            return []
        scores = ndimage.mean(prob, labels, index=np.arange(1, n + 1))
        sx, sy = w / nw, h / nh
        boxes: List[Box] = []
        for sl, score in zip(ndimage.find_objects(labels), scores):
            if sl is None or score < box_thresh:
                continue
            y0, y1 = sl[0].start, sl[0].stop
            x0, x1 = sl[1].start, sl[1].stop
            bw, bh = x1 - x0, y1 - y0
            if min(bw, bh) < 3:
                continue
            # DBNet predicts shrunk text kernels; grow them back (unclip).
            d = bw * bh * unclip / (2 * (bw + bh))
            boxes.append((max(0.0, (x0 - d) * sx), max(0.0, (y0 - d) * sy),
                          min(float(w), (x1 + d) * sx), min(float(h), (y1 + d) * sy)))
        return boxes


# ---------------------------------------------------------------------------
# ffmpeg frame reading
# ---------------------------------------------------------------------------
def _creationflags() -> int:
    return subprocess.CREATE_NO_WINDOW if platform.system() == 'Windows' else 0


def _read_exact(stream, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf += chunk
    return bytes(buf)


def iter_frames(args: Sequence[str], stop: Optional[Callable[[], bool]] = None) -> Iterator[np.ndarray]:
    """Run ffmpeg with args and yield RGB frames read from a PPM pipe."""
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-v', 'error', *args,
           '-an', '-sn', '-dn', '-f', 'image2pipe', '-vcodec', 'ppm', '-']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, creationflags=_creationflags())
    err_tail: deque = deque(maxlen=20)

    def _drain():
        for line in iter(proc.stderr.readline, b''):
            err_tail.append(line.decode('utf-8', 'replace').rstrip())

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    done = False
    try:
        while True:
            if stop and stop():
                raise DetectCancelled()
            magic = proc.stdout.readline()
            if not magic:
                done = True
                break
            if magic.strip() != b'P6':
                raise RuntimeError(f'unexpected frame header {magic[:20]!r}')
            fw, fh = (int(v) for v in proc.stdout.readline().split())
            proc.stdout.readline()  # max value, always 255
            data = _read_exact(proc.stdout, fw * fh * 3)
            if len(data) < fw * fh * 3:
                break
            yield np.frombuffer(data, dtype=np.uint8).reshape(fh, fw, 3)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        t.join(timeout=2)
    if done and proc.returncode not in (0, None):
        raise RuntimeError(f'ffmpeg exited {proc.returncode}: ' + ' | '.join(err_tail))


def grab_frame(video: str, t: float) -> Optional[np.ndarray]:
    for frame in iter_frames(['-ss', f'{max(0.0, t):.3f}', '-i', str(video), '-frames:v', '1']):
        return frame
    return None


def probe_duration(video: str) -> float:
    """Duration in seconds, read from ffmpeg's banner (no ffprobe needed)."""
    import re
    proc = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', str(video)],
                          capture_output=True, creationflags=_creationflags())
    m = re.search(rb'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', proc.stderr)
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


# ---------------------------------------------------------------------------
# Pure helpers (unit tested)
# ---------------------------------------------------------------------------
def merge_lines(boxes: Sequence[Box]) -> List[Box]:
    """Join boxes that sit side by side on the same row into one line box.

    The detector often returns one box per word or phrase; a subtitle line is
    their union.
    """
    lines: List[Box] = []
    for b in sorted(boxes, key=lambda v: v[0]):
        bh = b[3] - b[1]
        for i, ln in enumerate(lines):
            lh = ln[3] - ln[1]
            overlap = min(b[3], ln[3]) - max(b[1], ln[1])
            if overlap >= 0.5 * min(bh, lh) and b[0] - ln[2] <= 1.2 * max(bh, lh):
                lines[i] = (min(ln[0], b[0]), min(ln[1], b[1]), max(ln[2], b[2]), max(ln[3], b[3]))
                break
        else:
            lines.append(tuple(b))
    return lines


def _centred(b: Box, W: int, tol: float = 0.1) -> bool:
    # Subtitles are centred; a line whose middle is off to one side is
    # scene text, a logo, or texture the detector mistook for text.
    return abs((b[0] + b[2]) / 2 - W / 2) <= tol * W


def _candidate(b: Box, W: int, H: int) -> bool:
    x1, y1, x2, y2 = b
    bw, bh = x2 - x1, y2 - y1
    if not (0.015 * H <= bh <= 0.16 * H):
        return False
    if bw < 0.6 * bh:
        return False
    return _centred(b, W)


def _sig(b: Box, W: int, H: int):
    return tuple(int(round(v)) for v in (b[0] / W * 50, b[1] / H * 50, b[2] / W * 50, b[3] / H * 50))


def drop_static(frames: Sequence[Sequence[Box]], W: int, H: int, ratio: float = 0.6) -> List[List[Box]]:
    """Remove boxes that sit in the same place on most frames.

    That is a logo, a watermark or a title card, not a subtitle.
    """
    seen = Counter()
    for boxes in frames:
        seen.update({_sig(b, W, H) for b in boxes})
    static = {s for s, c in seen.items() if c >= max(3, ratio * len(frames))}
    return [[b for b in boxes if _sig(b, W, H) not in static] for boxes in frames]


def row_hist(frames: Sequence[Sequence[Box]], H: int) -> np.ndarray:
    """For each pixel row, the number of frames that have text on it."""
    hist = np.zeros(H, dtype=np.int32)
    for boxes in frames:
        if not boxes:
            continue
        rows = np.zeros(H, dtype=bool)
        for b in boxes:
            rows[max(0, int(b[1])):int(np.ceil(b[3]))] = True
        hist += rows
    return hist


def row_runs(hist: np.ndarray, threshold: float, join: float) -> List[List[int]]:
    """Row ranges [start, end) where hist >= threshold, joining small gaps."""
    on = hist >= threshold
    runs: List[List[int]] = []
    y, H = 0, len(hist)
    while y < H:
        if on[y]:
            s = y
            while y < H and on[y]:
                y += 1
            if runs and s - runs[-1][1] < join:
                runs[-1][1] = y
            else:
                runs.append([s, y])
        y += 1
    return runs


def refine_band(frames: Sequence[Sequence[Box]], band: dict, W: int, H: int):
    """Second look at the band using boxes from every scanned frame.

    Returns (band, presence) where presence[k] tells whether frame k shows a
    subtitle, or (None, []) when nothing repeats there.
    """
    frames = drop_static(frames, W, H)
    present = sum(1 for f in frames if f)
    if present == 0:
        return None, []
    hist = row_hist(frames, H)
    # Rows need text on a few percent of the frames that show any; that keeps
    # the upper line of two-line subtitles but drops one-off detections.
    runs = row_runs(hist, max(3, 0.05 * present), 0.5 * band['line_h'])
    if not runs:
        return None, []
    mid = (band['y1'] + band['y2']) / 2

    def dist(r):
        return 0 if r[0] <= mid < r[1] else min(abs(mid - r[0]), abs(mid - r[1]))

    y1, y2 = min(runs, key=lambda r: (dist(r), -(r[1] - r[0])))
    inside = [[b for b in f if y1 <= (b[1] + b[3]) / 2 < y2] for f in frames]
    flat = np.array([b for f in inside for b in f])
    if len(flat) == 0:
        return None, []
    out = dict(band)
    out.update(y1=float(y1), y2=float(y2),
               x1=float(np.percentile(flat[:, 0], 1)), x2=float(np.percentile(flat[:, 2], 99)))
    return out, [bool(f) for f in inside]


def find_band(samples: Sequence[Sequence[Box]], W: int, H: int,
              min_hits: int = 3) -> Optional[dict]:
    """Find the horizontal band where subtitles appear.

    samples: text boxes of each sampled frame (frame pixel coordinates).
    Returns dict(y1, y2, x1, x2, line_h, hits) or None when nothing looks
    like a subtitle.
    """
    n = len(samples)
    if n == 0:
        return None
    frames = [[b for b in merge_lines(boxes) if _candidate(b, W, H)] for boxes in samples]

    frames = drop_static(frames, W, H)
    hist = row_hist(frames, H)
    peak = int(hist.max())
    if peak < min_hits:
        return None
    merged = row_runs(hist, max(2, 0.15 * peak), 0.03 * H)

    def score(r):
        s = float(hist[r[0]:r[1]].sum())
        return s * (1.15 if (r[0] + r[1]) / 2 >= H / 2 else 1.0)

    best = max(merged, key=score)
    inside = [b for boxes in frames for b in boxes if best[0] <= (b[1] + b[3]) / 2 < best[1]]
    hits = sum(1 for boxes in frames if any(best[0] <= (b[1] + b[3]) / 2 < best[1] for b in boxes))
    if not inside or hits < max(min_hits, int(0.06 * n)):
        return None
    return dict(
        y1=min(b[1] for b in inside), y2=max(b[3] for b in inside),
        x1=min(b[0] for b in inside), x2=max(b[2] for b in inside),
        line_h=float(np.median([b[3] - b[1] for b in inside])), hits=hits,
    )


def build_intervals(presence: Sequence[bool], fps: float, duration: float = 0.0,
                    min_frames: int = 2, pad: Optional[float] = None,
                    join_gap: float = 0.4) -> List[Tuple[float, float]]:
    """Turn per-frame detections (sampled at fps) into padded time ranges."""
    pres = list(presence)
    # One missed frame inside a subtitle is a detector miss, not a gap.
    for i in range(1, len(pres) - 1):
        if not pres[i] and pres[i - 1] and pres[i + 1]:
            pres[i] = True
    step = 1.0 / fps
    # A sampled frame can be up to one step away from the real change, so pad
    # by a step and a half: covering a little longer is better than letting
    # the original subtitle flash.
    pad = 1.5 * step if pad is None else pad
    out: List[List[float]] = []
    i = 0
    while i < len(pres):
        if not pres[i]:
            i += 1
            continue
        s = i
        while i < len(pres) and pres[i]:
            i += 1
        if i - s < min_frames:
            continue
        start = max(0.0, s * step - pad)
        end = (i - 1) * step + pad
        if duration:
            end = min(end, duration)
        if out and start - out[-1][1] < join_gap:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return [(round(a, 3), round(b, 3)) for a, b in out]


def _even(v: float) -> int:
    return int(v) // 2 * 2


def make_region(band: dict, W: int, H: int, intervals) -> CoverRegion:
    lh = band['line_h'] or (band['y2'] - band['y1'])
    px, py = 0.6 * lh, 0.3 * lh
    x1 = max(0, _even(band['x1'] - px))
    y1 = max(0, _even(band['y1'] - py))
    x2 = min(W, _even(band['x2'] + px + 1))
    y2 = min(H, _even(band['y2'] + py + 1))
    return CoverRegion(x=x1, y=y1, w=max(2, x2 - x1), h=max(2, y2 - y1),
                       frame_w=W, frame_h=H, line_h=round(float(lh), 1),
                       intervals=list(intervals))


def sendcmd_script(intervals, mode: str = 'blur') -> str:
    target = FILTER_NAME if mode == 'blur' else BOX_FILTER_NAME
    lines = [f'{a:.3f}-{b:.3f} [enter] {target} enable 1, [leave] {target} enable 0;'
             for a, b in intervals]
    return '\n'.join(lines) + '\n'


def filter_chain(region: CoverRegion, cmd_file: str, mode: str = 'blur') -> str:
    """ffmpeg filter fragment that covers the region while it is active.

    It reads one video stream and leaves one, so it can be spliced into a
    linear chain: "[0:v]" + chain + ",subtitles=...[v_out]".
    cmd_file is a path relative to ffmpeg's working directory.
    """
    r = region
    head = f"sendcmd=f='{cmd_file}'"
    if mode == 'box':
        return (f"{head},{BOX_FILTER_NAME}=x={r.x}:y={r.y}:w={r.w}:h={r.h}"
                f":color=black:t=fill:enable=0")
    sigma = max(8, int(round((r.line_h or r.h / 2) * 0.8)))
    return (f"{head},split=2[hsc_a][hsc_b];"
            f"[hsc_b]crop={r.w}:{r.h}:{r.x}:{r.y},gblur=sigma={sigma}:steps=2[hsc_c];"
            f"[hsc_a][hsc_c]{FILTER_NAME}=x={r.x}:y={r.y}:enable=0")


def subtitle_margin(region: CoverRegion) -> Tuple[bool, float]:
    """Where to put new subtitles so they sit on the covered band.

    Returns (at_bottom, margin as a fraction of the frame height).  For a
    bottom band the margin is measured from the bottom edge, for a top band
    from the top edge, matching ASS MarginV.
    """
    if region.at_bottom:
        gap = region.frame_h - (region.y + region.h)
        return True, max(0.0, (gap + region.h * 0.12) / region.frame_h)
    return False, max(0.0, (region.y + region.h * 0.12) / region.frame_h)


# ---------------------------------------------------------------------------
# Detection driver
# ---------------------------------------------------------------------------
def detect(video: str, model_path, duration: float = 0.0, samples: int = 40,
           fps: float = 3.0, callback: Optional[Callable[[str], None]] = None,
           stop: Optional[Callable[[], bool]] = None) -> Optional[CoverRegion]:
    """Detect burned-in subtitles. Returns None when the video has none."""
    last = [-100]

    def say(pct: int):
        # Report every few percent only; the CLI prints each message.
        if not callback or pct < last[0] + 3:
            return
        last[0] = pct
        try:
            callback(f'{pct}%')
        except Exception:
            pass

    duration = duration or probe_duration(video)
    if duration <= 0:
        raise RuntimeError(f'cannot read the duration of {video}')
    det = TextDetector(model_path)

    # Pass 1: find the band on frames spread over the video.
    samples = max(8, min(samples, int(duration * 2)))
    times = [(i + 0.5) * duration / samples for i in range(samples)]
    found = [None] * samples
    size = [0, 0]
    done = [0]

    def work(i):
        if stop and stop():
            raise DetectCancelled()
        frame = grab_frame(video, times[i])
        if frame is None:
            return
        size[0], size[1] = frame.shape[1], frame.shape[0]
        found[i] = det.detect(frame)
        done[0] += 1
        say(done[0] * 25 // samples)

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(work, range(samples)))
    W, H = size
    if not W:
        raise RuntimeError(f'cannot decode frames from {video}')
    band = find_band([f or [] for f in found], W, H)
    logger.debug('[hardsub] band=%s size=%sx%s', band, W, H)
    if not band:
        return None

    # Pass 2: scan a strip around the band over the whole video.
    lh = band['line_h']
    top = max(0, _even(band['y1'] - 1.5 * lh))
    bottom = min(H, _even(band['y2'] + 0.75 * lh + 1))
    ch = max(2, bottom - top)
    # Scale so a subtitle line is about 22 px tall: small enough to be fast,
    # big enough for the detector.
    sw = int(min(W, 960, max(512, W * 22 / max(lh, 1)))) // 2 * 2
    sh = max(2, _even(ch * sw / W))
    sx, sy = W / sw, ch / sh
    vf = f'fps={fps},crop={W}:{ch}:0:{top},scale={sw}:{sh}'
    total = max(1, int(duration * fps))
    scanned: List[List[Box]] = []
    # Skipping non-reference frames roughly halves decoding time; fps still
    # gets a frame for every slot.
    args = ['-skip_frame:v', 'noref', '-i', str(video), '-vf', vf]
    prev_thumb, prev_lines = None, []
    for k, strip in enumerate(iter_frames(args, stop=stop)):
        # A strip that looks the same as the last one (still picture, same
        # subtitle) has the same answer; skip the detector for it.
        thumb = strip[::4, ::4].mean(axis=2, dtype=np.float32)
        if (prev_thumb is not None and prev_thumb.shape == thumb.shape
                and float(np.abs(thumb - prev_thumb).mean()) < 1.5):
            scanned.append(list(prev_lines))
        else:
            found = [(b[0] * sx, b[1] * sy + top, b[2] * sx, b[3] * sy + top)
                     for b in det.detect(strip, max_side=sw)]
            prev_lines = [b for b in merge_lines(found)
                          if 0.5 * lh <= b[3] - b[1] <= 2.0 * lh and _centred(b, W)]
            scanned.append(prev_lines)
        prev_thumb = thumb
        say(25 + min(74, k * 75 // total))

    band, presence = refine_band(scanned, band, W, H)
    logger.debug('[hardsub] refined band=%s', band)
    if not band:
        return None
    intervals = build_intervals(presence, fps, duration)
    if not intervals:
        return None
    region = make_region(band, W, H, intervals)
    logger.debug('[hardsub] region=%s,%s %sx%s, %d intervals', region.x, region.y,
                 region.w, region.h, len(intervals))
    return region


def save_region(region: Optional[CoverRegion], path) -> None:
    Path(path).write_text(json.dumps(region.to_dict() if region else None), encoding='utf-8')


def load_region(path) -> Optional[CoverRegion]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return CoverRegion.from_dict(data) if data else None


if __name__ == '__main__':  # manual check: python hardsub_cover.py VIDEO MODEL
    import sys
    import time
    logging.basicConfig(level=logging.DEBUG)
    st = time.time()
    reg = detect(sys.argv[1], sys.argv[2], callback=lambda m: print(m, end=' ', flush=True))
    print(f'\n{time.time() - st:.1f}s')
    print(json.dumps(reg.to_dict() if reg else None, indent=1))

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
4. Turn the result into an ffmpeg filter chain that blurs (or fills) only the
   area of each subtitle, only while it is visible: every subtitle gets its
   own box, sized to its text, with soft edges.  The switching goes through a
   sendcmd file, so the command line stays short however many subtitles the
   video has.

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
MASK_FILTER_NAME = 'drawbox@hscm'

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
    # One box per subtitle: (start, end, x, y, w, h) in frame pixels, already
    # padded.  Empty for results saved by older versions: the whole band is
    # covered then.
    boxes: List[Tuple[float, float, int, int, int, int]] = field(default_factory=list)

    @property
    def at_bottom(self) -> bool:
        return self.y + self.h / 2 >= self.frame_h / 2

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> 'CoverRegion':
        d = dict(d)
        d['intervals'] = [tuple(x) for x in d.get('intervals', [])]
        d['boxes'] = [tuple(x) for x in d.get('boxes', [])]
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# ---------------------------------------------------------------------------
# Text detection (PP-OCR DBNet)
# ---------------------------------------------------------------------------
class TextDetector:
    _MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    _STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

    def __init__(self, model_path, threads: int = 0, use_gpu: Optional[bool] = None):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads or min(8, os.cpu_count() or 4)
        so.log_severity_level = 3
        providers = ['CPUExecutionProvider']
        if use_gpu is None:
            use_gpu = 'CUDAExecutionProvider' in ort.get_available_providers()
        if use_gpu:
            # The GPU build ships onnxruntime-gpu; the CUDA and cuDNN DLLs it
            # needs come with PyTorch, which puts them on the DLL path on import.
            try:
                import torch  # noqa: F401
            except Exception:
                pass
            providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']
        try:
            self.sess = ort.InferenceSession(str(model_path), sess_options=so, providers=providers)
        except Exception as e:
            if providers[0] == 'CPUExecutionProvider':
                raise
            logger.warning('[hardsub] text detector on the GPU failed, using the CPU: %s', e)
            self.sess = ort.InferenceSession(str(model_path), sess_options=so,
                                             providers=['CPUExecutionProvider'])
        self.gpu = 'CUDAExecutionProvider' in self.sess.get_providers()
        logger.debug('[hardsub] text detector runs on %s', 'the GPU (CUDA)' if self.gpu else 'the CPU')
        self.inp = self.sess.get_inputs()[0].name
        self._lock = threading.Lock()

    def detect(self, rgb: np.ndarray, max_side: int = 960, thresh: float = 0.3,
               box_thresh: float = 0.5, unclip: float = 1.6) -> List[Box]:
        """Return text boxes (x1, y1, x2, y2) in the pixel space of rgb."""
        from PIL import Image

        h, w = rgb.shape[:2]
        scale = min(1.0, max_side / max(h, w))
        nh = max(32, int(round(h * scale / 32)) * 32)
        nw = max(32, int(round(w * scale / 32)) * 32)
        img = rgb if (nh, nw) == (h, w) else np.asarray(
            Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR))
        return self._boxes(img, w / nw, h / nh, thresh, box_thresh, unclip)

    def detect_batch(self, strips: Sequence[np.ndarray], thresh: float = 0.3, box_thresh: float = 0.5,
                     unclip: float = 1.6, gap: int = 32) -> List[List[Box]]:
        """Text boxes of several strips of the same size in one run of the model.

        The strips are stacked one above the other with a black gap, which
        keeps the text of two strips apart; one big image keeps the CPU threads
        or the GPU much busier than many small ones.
        """
        if not strips:
            return []
        h, w = strips[0].shape[:2]
        slot = h + gap
        nh = max(32, -(-slot * len(strips) // 32) * 32)
        nw = max(32, -(-w // 32) * 32)
        canvas = np.zeros((nh, nw, 3), dtype=np.uint8)
        for i, s in enumerate(strips):
            canvas[i * slot:i * slot + h, :w] = s[:h, :w]
        out: List[List[Box]] = [[] for _ in strips]
        for x1, y1, x2, y2 in self._boxes(canvas, 1.0, 1.0, thresh, box_thresh, unclip):
            i = int((y1 + y2) / 2 // slot)
            if 0 <= i < len(strips):
                off = i * slot
                out[i].append((min(x1, float(w)), max(0.0, y1 - off), min(x2, float(w)), min(float(h), y2 - off)))
        return out

    def _boxes(self, img: np.ndarray, sx: float, sy: float, thresh: float, box_thresh: float,
               unclip: float) -> List[Box]:
        from scipy import ndimage
        # The model was trained on BGR input.
        x = (img[:, :, ::-1].astype(np.float32) / 255.0 - self._MEAN) / self._STD
        x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
        with self._lock:
            prob = self.sess.run(None, {self.inp: x})[0][0, 0]
        H, W = img.shape[0] * sy, img.shape[1] * sx
        labels, n = ndimage.label(prob > thresh, structure=np.ones((3, 3), dtype=bool))
        if n == 0:
            return []
        scores = ndimage.mean(prob, labels, index=np.arange(1, n + 1))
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
                          min(float(W), (x1 + d) * sx), min(float(H), (y1 + d) * sy)))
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


def band_boxes(frames: Sequence[Sequence[Box]], band: dict, W: int, H: int) -> List[List[Box]]:
    """Boxes of each scanned frame that sit in the (refined) band."""
    frames = drop_static(frames, W, H)
    y1, y2 = band['y1'], band['y2']
    return [[b for b in f if y1 <= (b[1] + b[3]) / 2 < y2] for f in frames]


def _union(boxes) -> Optional[Box]:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def build_segments(frames: Sequence[Sequence[Box]], fps: float, lh: float, duration: float = 0.0,
                   min_frames: int = 2, pad: Optional[float] = None,
                   join_gap: float = 0.4) -> List[Tuple[float, float, Box]]:
    """One (start, end, text extent) per subtitle seen in the scanned frames.

    A run of frames with text is split where the extent of the text changes
    (another subtitle replaced the last one without a gap), so each subtitle
    gets a box sized to its own text instead of the widest one in the film.
    Times are padded like build_intervals; segments never overlap.
    """
    ext = [_union(f) for f in frames]
    for i in range(1, len(ext) - 1):  # one missed frame inside a subtitle
        if ext[i] is None and ext[i - 1] and ext[i + 1]:
            ext[i] = _union([ext[i - 1], ext[i + 1]])
    step = 1.0 / fps
    pad = 1.5 * step if pad is None else pad
    lh = max(1.0, float(lh))

    def differs(a: Box, b: Box) -> bool:
        return (abs(a[0] - b[0]) > 0.8 * lh or abs(a[2] - b[2]) > 0.8 * lh
                or abs(a[1] - b[1]) > 0.5 * lh or abs(a[3] - b[3]) > 0.5 * lh)

    # pieces: [first frame, last frame + 1, start time, end time, extent]
    pieces: List[list] = []
    i, n = 0, len(ext)
    while i < n:
        if ext[i] is None:
            i += 1
            continue
        s = i
        while i < n and ext[i] is not None:
            i += 1
        e = i
        if e - s < min_frames:
            continue
        cuts = [s]
        for k in range(s + 1, e):
            # a change that lasts (the next frame agrees) starts a new subtitle
            if differs(ext[k], ext[k - 1]) and (k + 1 >= e or not differs(ext[k + 1], ext[k])) \
                    and k - cuts[-1] >= 1:
                cuts.append(k)
        cuts.append(e)
        run = []
        for a, b in zip(cuts, cuts[1:]):
            geo = _union(ext[a:b])
            if run:
                # Between the last frame of one subtitle and the first of the
                # next either may be on screen: cover both there.
                prev = run[-1]
                both = _union([ext[a - 1], ext[a]])
                if not differs(both, prev[4]):
                    prev[3] = a * step
                elif not differs(both, geo):
                    prev[3] = (a - 1) * step
                else:
                    prev[3] = (a - 1) * step
                    run.append([a, a, (a - 1) * step, a * step, both])
            run.append([a, b, run[-1][3] if run else 0.0, (b - 0.5) * step, geo])
        run[0][2] = max(0.0, s * step - pad)
        run[-1][3] = (e - 1) * step + pad
        if pieces and run[0][2] - pieces[-1][3] < join_gap:
            prev = pieces[-1]
            if not differs(prev[4], run[0][4]):
                prev[1], prev[3], prev[4] = run[0][1], run[0][3], _union([prev[4], run[0][4]])
                run = run[1:]
            else:
                mid = (prev[1] - 1 + s) / 2 * step
                prev[3] = run[0][2] = mid
        pieces.extend(run)
    if duration:
        for p in pieces:
            p[3] = min(p[3], duration)
    out = []
    for p in pieces:
        if out and p[2] < out[-1][1]:
            p[2] = out[-1][1]
        if p[3] - p[2] > 1e-3:
            out.append((round(p[2], 3), round(p[3], 3), p[4]))
    return out


def feather(line_h: float) -> int:
    """Blur radius of the mask edge: the cover fades out instead of ending in a hard line."""
    return max(2, int(round(0.12 * line_h)))


def make_region(band: dict, W: int, H: int, intervals, segments=None) -> CoverRegion:
    """segments (from build_segments) give one tight box per subtitle."""
    lh = band['line_h'] or (band['y2'] - band['y1'])
    if segments:
        f = feather(lh)
        # padding around the text, plus room for the soft edge so the text
        # itself stays fully covered
        px, py = 0.25 * lh + 2 * f, 0.2 * lh + 2 * f
        boxes = []
        for a, b, (x1, y1, x2, y2) in segments:
            bx1, by1 = max(0, _even(x1 - px)), max(0, _even(y1 - py))
            bx2, by2 = min(W, _even(x2 + px + 1)), min(H, _even(y2 + py + 1))
            if bx2 - bx1 >= 2 and by2 - by1 >= 2:
                boxes.append((a, b, bx1, by1, bx2 - bx1, by2 - by1))
        if boxes:
            x1 = min(b[2] for b in boxes)
            y1 = min(b[3] for b in boxes)
            x2 = max(b[2] + b[4] for b in boxes)
            y2 = max(b[3] + b[5] for b in boxes)
            return CoverRegion(x=x1, y=y1, w=x2 - x1, h=y2 - y1, frame_w=W, frame_h=H,
                               line_h=round(float(lh), 1), intervals=[(b[0], b[1]) for b in boxes],
                               boxes=boxes)
    px, py = 0.6 * lh, 0.3 * lh
    x1 = max(0, _even(band['x1'] - px))
    y1 = max(0, _even(band['y1'] - py))
    x2 = min(W, _even(band['x2'] + px + 1))
    y2 = min(H, _even(band['y2'] + py + 1))
    return CoverRegion(x=x1, y=y1, w=max(2, x2 - x1), h=max(2, y2 - y1),
                       frame_w=W, frame_h=H, line_h=round(float(lh), 1),
                       intervals=list(intervals))


def sendcmd_script(intervals, mode: str = 'blur', region: Optional[CoverRegion] = None) -> str:
    """sendcmd file switching the cover on and off; with region.boxes it also
    moves the cover to the box of each subtitle."""
    if region is not None and region.boxes:
        lines = []
        for a, b, x, y, w, h in region.boxes:
            if mode == 'box':
                target, geo = BOX_FILTER_NAME, (x, y, w, h)
            else:  # the mask lives in the cropped region
                target, geo = MASK_FILTER_NAME, (x - region.x, y - region.y, w, h)
            sets = ', '.join(f'[enter] {target} {k} {v}' for k, v in zip('xywh', geo))
            switch = FILTER_NAME if mode != 'box' else BOX_FILTER_NAME
            lines.append(f'{a:.3f}-{b:.3f} {sets}, [enter] {switch} enable 1, [leave] {switch} enable 0;')
        return '\n'.join(lines) + '\n'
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
    if r.boxes:
        if mode == 'box':
            return (f"{head},{BOX_FILTER_NAME}=x=0:y=0:w=2:h=2"
                    f":color=black:t=fill:enable=0")
        sigma = max(8, int(round((r.line_h or r.h / 2) * 0.8)))
        # Blur the area all subtitles use, then let through only the box of
        # the current subtitle: a mask (black, with a white box moved by
        # sendcmd, edges softened) becomes the alpha of the blurred patch.
        return (f"{head},split=2[hsc_a][hsc_b];"
                f"[hsc_b]crop={r.w}:{r.h}:{r.x}:{r.y},gblur=sigma={sigma}:steps=2,split=2[hsc_c][hsc_d];"
                f"[hsc_d]drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill,"
                f"{MASK_FILTER_NAME}=x=0:y=0:w=2:h=2:color=white:t=fill,format=gray,"
                f"gblur=sigma={feather(r.line_h or r.h / 2)}[hsc_m];"
                f"[hsc_c][hsc_m]alphamerge[hsc_e];"
                f"[hsc_a][hsc_e]{FILTER_NAME}=x={r.x}:y={r.y}:enable=0")
    if mode == 'box':
        return (f"{head},{BOX_FILTER_NAME}=x={r.x}:y={r.y}:w={r.w}:h={r.h}"
                f":color=black:t=fill:enable=0")
    sigma = max(8, int(round((r.line_h or r.h / 2) * 0.8)))
    return (f"{head},split=2[hsc_a][hsc_b];"
            f"[hsc_b]crop={r.w}:{r.h}:{r.x}:{r.y},gblur=sigma={sigma}:steps=2[hsc_c];"
            f"[hsc_a][hsc_c]{FILTER_NAME}=x={r.x}:y={r.y}:enable=0")


def subtitle_center(region: CoverRegion) -> float:
    """Middle of the covered area, as a fraction of the frame height: the new
    subtitles are centred there."""
    return (region.y + region.h / 2) / max(1, region.frame_h)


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
    batch = 16 if det.gpu else 8
    pending: List[Tuple[int, np.ndarray]] = []
    same_as = {}

    def flush():
        for (k, _), boxes in zip(pending, det.detect_batch([s for _, s in pending])):
            found = [(b[0] * sx, b[1] * sy + top, b[2] * sx, b[3] * sy + top) for b in boxes]
            scanned[k] = [b for b in merge_lines(found)
                          if 0.5 * lh <= b[3] - b[1] <= 2.0 * lh and _centred(b, W)]
        pending.clear()

    prev_thumb = None
    for k, strip in enumerate(iter_frames(args, stop=stop)):
        # A strip that looks the same as the last one (still picture, same
        # subtitle) has the same answer; skip the detector for it.
        thumb = strip[::4, ::4].mean(axis=2, dtype=np.float32)
        scanned.append([])
        if (prev_thumb is not None and prev_thumb.shape == thumb.shape
                and float(np.abs(thumb - prev_thumb).mean()) < 1.5):
            same_as[k] = k - 1
        else:
            pending.append((k, strip))
            if len(pending) >= batch:
                flush()
        prev_thumb = thumb
        say(25 + min(74, k * 75 // total))
    if pending:
        flush()
    for k in sorted(same_as):
        scanned[k] = list(scanned[same_as[k]])

    band, presence = refine_band(scanned, band, W, H)
    logger.debug('[hardsub] refined band=%s', band)
    if not band:
        return None
    intervals = build_intervals(presence, fps, duration)
    if not intervals:
        return None
    segments = build_segments(band_boxes(scanned, band, W, H), fps, band['line_h'], duration)
    region = make_region(band, W, H, intervals, segments)
    logger.debug('[hardsub] region=%s,%s %sx%s, %d intervals, %d boxes', region.x, region.y,
                 region.w, region.h, len(region.intervals), len(region.boxes))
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

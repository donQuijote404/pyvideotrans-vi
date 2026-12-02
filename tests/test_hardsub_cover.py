"""Tests for finding and covering subtitles burned into a video (videotrans/util/hardsub_cover.py)."""
import os
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from videotrans.util import hardsub_cover as hc

W, H = 1280, 720


def _sub_box(width, row=0, line_h=40):
    """A centred subtitle line; row 0 is the bottom line, 1 the line above."""
    y2 = H - 30 - row * (line_h + 6)
    return (W / 2 - width / 2, y2 - line_h, W / 2 + width / 2, y2)


def _frames(n=40, seed=1):
    rnd = random.Random(seed)
    frames = []
    for i in range(n):
        boxes = [(30, 25, 280, 70)]  # channel logo, same place on every frame
        if i % 4 != 3:  # subtitles on 3 frames out of 4
            boxes.append(_sub_box(rnd.randint(200, 800)))
            if i % 5 == 0:
                boxes.append(_sub_box(rnd.randint(200, 600), row=1))
        if i % 7 == 0:  # scene text somewhere else, once in a while
            x, y = rnd.randint(300, 800), rnd.randint(150, 400)
            boxes.append((x, y, x + 200, y + 50))
        frames.append(boxes)
    return frames


def test_find_band_locates_bottom_subtitles_and_ignores_logo():
    band = hc.find_band(_frames(), W, H)
    assert band is not None
    # Both subtitle lines are inside, nothing from the top of the frame.
    assert band['y2'] == pytest.approx(H - 30, abs=1)
    assert band['y1'] == pytest.approx(H - 30 - 40 - 46, abs=1)
    assert band['x1'] >= W / 2 - 400 - 1 and band['x2'] <= W / 2 + 400 + 1
    assert band['line_h'] == pytest.approx(40, abs=1)


def test_find_band_none_without_subtitles():
    frames = [[(30, 25, 280, 70)] for _ in range(30)]
    assert hc.find_band(frames, W, H) is None
    assert hc.find_band([], W, H) is None


def test_find_band_prefers_top_band_when_subtitles_are_there():
    frames = [[(W / 2 - w / 2, 40, W / 2 + w / 2, 80)] for w in range(200, 800, 20)]
    band = hc.find_band(frames, W, H)
    assert band and band['y1'] == pytest.approx(40) and band['y2'] == pytest.approx(80)


def test_merge_lines_joins_words_on_one_row():
    words = [(500, 600, 560, 640), (400, 602, 490, 641), (570, 598, 700, 639), (520, 650, 600, 690)]
    lines = sorted(hc.merge_lines(words), key=lambda b: b[1])
    assert lines == [(400, 598, 700, 641), (520, 650, 600, 690)]
    # far apart on the same row: two lines
    assert len(hc.merge_lines([(0, 600, 50, 640), (300, 600, 350, 640)])) == 2


def test_find_band_ignores_off_centre_text_in_the_band():
    frames = _frames()
    for i, f in enumerate(frames):
        if i % 2:
            f.append((1000, H - 120, 1200, H - 60))  # texture on the right, often
    band = hc.find_band(frames, W, H)
    assert band['x2'] <= W / 2 + 400 + 1


def test_drop_static_keeps_changing_boxes():
    frames = [[(30, 25, 280, 70), _sub_box(200 + i * 10)] for i in range(20)]
    out = hc.drop_static(frames, W, H)
    assert all(len(f) == 1 for f in out)
    assert all(f[0][1] > H / 2 for f in out)


def test_build_intervals_pads_fills_and_joins():
    fps = 2.0
    pres = [False, True, True, False, True, True, True] + [False] * 6 + [True] + [False] * 3 + [True, True]
    out = hc.build_intervals(pres, fps, duration=10.0, pad=0.25)
    # frames 1..6 (one-frame gap filled), the single frame 13 is dropped, 17..18 kept
    assert out == [(0.25, 3.25), (8.25, 9.25)]


def test_build_intervals_default_pad_is_one_and_half_steps():
    out = hc.build_intervals([False] * 10 + [True] * 6 + [False] * 10, fps=3.0)
    start, end = out[0]
    assert start == pytest.approx(10 / 3 - 0.5, abs=1e-3)
    assert end == pytest.approx(15 / 3 + 0.5, abs=1e-3)


def test_build_intervals_clamps_to_duration():
    out = hc.build_intervals([True] * 4, fps=1.0, duration=3.2)
    assert out == [(0.0, 3.2)]


def test_refine_band_reports_presence_per_frame():
    band = {'y1': H - 70, 'y2': H - 30, 'x1': 400, 'x2': 880, 'line_h': 40.0, 'hits': 10}
    frames = [[_sub_box(300 + (i % 5) * 60)] if i % 3 else [] for i in range(30)]
    frames[4].append((100, 200, 160, 230))  # one-off detection elsewhere
    out, presence = hc.refine_band(frames, band, W, H)
    assert presence == [bool(i % 3) for i in range(30)]
    assert out['y1'] == pytest.approx(H - 70, abs=1) and out['y2'] == pytest.approx(H - 30, abs=1)


def test_make_region_pads_and_keeps_even_numbers_inside_frame():
    band = {'y1': 600.3, 'y2': 715.7, 'x1': 3.0, 'x2': 1279.0, 'line_h': 40.0}
    r = hc.make_region(band, W, H, [(1.0, 2.0)])
    assert r.x == 0 and r.x + r.w <= W and r.y + r.h <= H
    assert all(v % 2 == 0 for v in (r.x, r.y, r.w, r.h))
    assert r.y <= 600.3 - 10 and r.at_bottom


def test_region_roundtrip(tmp_path):
    r = hc.CoverRegion(10, 20, 100, 40, W, H, 20.0, [(0.5, 1.5)])
    hc.save_region(r, tmp_path / 'r.json')
    assert hc.load_region(tmp_path / 'r.json') == r
    hc.save_region(None, tmp_path / 'n.json')
    assert hc.load_region(tmp_path / 'n.json') is None


def test_sendcmd_script_and_filter_chain():
    r = hc.CoverRegion(100, 600, 1080, 100, W, H, 40.0, [(1.0, 2.5), (4.0, 6.0)])
    script = hc.sendcmd_script(r.intervals)
    assert script.splitlines() == [
        '1.000-2.500 [enter] overlay@hsc enable 1, [leave] overlay@hsc enable 0;',
        '4.000-6.000 [enter] overlay@hsc enable 1, [leave] overlay@hsc enable 0;',
    ]
    blur = hc.filter_chain(r, 'c.cmd')
    assert blur.startswith("sendcmd=f='c.cmd',split=2[hsc_a][hsc_b];")
    assert 'crop=1080:100:100:600' in blur and blur.endswith('overlay@hsc=x=100:y=600:enable=0')
    box = hc.filter_chain(r, 'c.cmd', 'box')
    assert 'drawbox@hsc=x=100:y=600:w=1080:h=100' in box and box.endswith('enable=0')
    assert 'drawbox@hsc enable 1' in hc.sendcmd_script(r.intervals, 'box')


def test_subtitle_margin_bottom_and_top():
    bottom = hc.CoverRegion(100, 600, 1080, 100, W, H, 40.0)
    at_bottom, m = hc.subtitle_margin(bottom)
    assert at_bottom and m == pytest.approx((20 + 12) / H)
    top = hc.CoverRegion(100, 30, 1080, 100, W, H, 40.0)
    at_bottom, m = hc.subtitle_margin(top)
    assert not at_bottom and m == pytest.approx((30 + 12) / H)


# ---------------------------------------------------------------------------
# With ffmpeg: the sendcmd file really switches the cover on and off.
# ---------------------------------------------------------------------------
needs_ffmpeg = pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not on PATH')


def _pixel(video, t, x, y):
    out = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', video, '-frames:v', '1',
                          '-vf', f'crop=2:2:{x}:{y},scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         capture_output=True, check=True).stdout
    return tuple(out[:3])


@needs_ffmpeg
def test_cover_is_only_on_inside_intervals(tmp_path):
    r = hc.CoverRegion(40, 120, 160, 40, 320, 180, 20.0, [(1.0, 2.0)])
    (tmp_path / 'c.cmd').write_text(hc.sendcmd_script(r.intervals, 'box'), encoding='utf-8')
    chain = hc.filter_chain(r, 'c.cmd', 'box')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=white:s=320x180:r=10:d=3',
                    '-filter_complex', f'[0:v]{chain}[v]', '-map', '[v]', '-c:v', 'libx264', '-pix_fmt',
                    'yuv444p', '-qp', '0', 'out.mp4'], cwd=tmp_path, check=True)
    video = str(tmp_path / 'out.mp4')
    assert max(_pixel(video, 1.5, 100, 130)) < 30  # covered
    assert min(_pixel(video, 0.5, 100, 130)) > 220  # before
    assert min(_pixel(video, 2.5, 100, 130)) > 220  # after
    assert min(_pixel(video, 1.5, 10, 10)) > 220  # outside the region


def _model_path():
    for p in (os.environ.get('PYVT_OCR_MODEL'), Path(__file__).parents[1] / 'models/ocr' / hc.MODEL_FILE):
        if p and Path(p).is_file():
            return Path(p)
    return None


@needs_ffmpeg
@pytest.mark.skipif(_model_path() is None, reason='text detection model not available')
def test_detect_on_generated_video(tmp_path):
    srt = tmp_path / 'o.srt'
    srt.write_text('1\n00:00:01,000 --> 00:00:03,000\nThe first subtitle line\n\n'
                   '2\n00:00:05,000 --> 00:00:07,000\nAnother line of text here\n', encoding='utf-8')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=25:d=9',
                    '-vf', "subtitles=o.srt:force_style='Fontsize=24'", '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', 'in.mp4'], cwd=tmp_path, check=True)
    region = hc.detect(str(tmp_path / 'in.mp4'), _model_path(), fps=4.0)
    assert region is not None
    assert region.at_bottom and region.y > 360 / 2
    assert len(region.intervals) == 2
    (a, b), (c, d) = region.intervals
    assert a <= 1.0 and 3.0 <= b < 4.5
    assert 3.5 < c <= 5.0 and 7.0 <= d < 8.5



# --- one box per subtitle ---------------------------------------------------
def _seq_frames(spec, fps=4):
    """spec: list of (seconds, box or None)."""
    out = []
    for secs, box in spec:
        out += [[box] if box else [] for _ in range(int(secs * fps))]
    return out


def test_segments_split_when_the_text_changes():
    narrow, wide = (280, 300, 360, 320), (120, 300, 520, 320)
    frames = _seq_frames([(1, None), (2, narrow), (2, wide), (1, None), (2, wide)])
    segs = hc.build_segments(frames, 4.0, 20)
    assert len(segs) == 3
    (a0, b0, e0), (a1, b1, e1), (a2, b2, e2) = segs
    assert e0[2] - e0[0] < 120 and e1[2] - e1[0] >= 400  # tight box for the short line
    assert b0 == a1 and 2.7 <= a1 <= 3.0                    # cut where the text changed
    assert b1 <= a2                                         # no overlap
    assert a0 < 1.0 and b2 >= 7.75


def test_segments_ignore_detector_jitter():
    a, b = (200, 300, 400, 320), (205, 302, 396, 321)
    frames = _seq_frames([(1, a), (1, b), (1, a)])
    assert len(hc.build_segments(frames, 4.0, 20)) == 1


def test_region_and_sendcmd_with_boxes():
    band = dict(y1=300, y2=320, x1=120, x2=520, line_h=20)
    segs = [(0.5, 3.0, (280, 300, 360, 320)), (3.0, 5.0, (120, 300, 520, 320))]
    r = hc.make_region(band, 640, 360, [], segs)
    assert len(r.boxes) == 2 and r.intervals == [(0.5, 3.0), (3.0, 5.0)]
    assert r.boxes[0][4] < r.boxes[1][4] and r.w == r.boxes[1][4]
    assert hc.CoverRegion.from_dict(r.to_dict()) == r
    blur = hc.sendcmd_script(r.intervals, 'blur', r)
    first = blur.splitlines()[0]
    assert first.startswith('0.500-3.000') and f'{hc.MASK_FILTER_NAME} w {r.boxes[0][4]}' in first
    assert f'{hc.MASK_FILTER_NAME} x {r.boxes[0][2] - r.x}' in first
    box = hc.sendcmd_script(r.intervals, 'box', r)
    assert f'{hc.BOX_FILTER_NAME} x {r.boxes[0][2]}' in box.splitlines()[0]
    # results saved by the old version have no boxes and still load
    old = r.to_dict()
    old.pop('boxes')
    assert hc.CoverRegion.from_dict(old).boxes == []


@needs_ffmpeg
@pytest.mark.parametrize('mode', ['blur', 'box'])
def test_cover_follows_each_subtitle(tmp_path, mode):
    # a white frame with black "text": narrow 0-2 s, wide 2-4 s
    draw = ("drawbox=x=140:y=140:w=40:h=12:color=black:t=fill:enable='lt(t,2)',"
            "drawbox=x=60:y=140:w=200:h=12:color=black:t=fill:enable='gte(t,2)'")
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=white:s=320x180:r=10:d=4',
                    '-vf', draw, '-c:v', 'libx264', '-pix_fmt', 'yuv444p', '-qp', '0', 'in.mp4'],
                   cwd=tmp_path, check=True)
    band = dict(y1=140, y2=152, x1=60, x2=260, line_h=12)
    r = hc.make_region(band, 320, 180, [], [(0.0, 2.0, (140, 140, 180, 152)), (2.0, 4.0, (60, 140, 260, 152))])
    (tmp_path / 'c.cmd').write_text(hc.sendcmd_script(r.intervals, mode, r), encoding='utf-8')
    chain = hc.filter_chain(r, 'c.cmd', mode)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', 'in.mp4', '-filter_complex', f'[0:v]{chain}[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-pix_fmt', 'yuv444p', '-qp', '0', 'out.mp4'],
                   cwd=tmp_path, check=True)
    video = str(tmp_path / 'out.mp4')
    assert min(_pixel(video, 1.0, 70, 146)) > 220   # left part of the wide box stays clean during the short line
    if mode == 'blur':
        assert min(_pixel(video, 1.0, 160, 146)) > 60  # the short line is blurred, not black any more
        assert min(_pixel(video, 3.0, 80, 146)) > 60   # then the wide one
    else:
        assert max(_pixel(video, 1.0, 160, 146)) < 30
        assert max(_pixel(video, 3.0, 80, 146)) < 30

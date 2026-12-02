"""Slow-video timeline applied in the final encode (videotrans/util/video_speed.py)."""
import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from videotrans.util import video_speed as vs


def _eval(expr: str, t: float, tb: float = 1 / 90000) -> float:
    """Evaluate the small ffmpeg expression language setpts_expr() produces."""
    s = expr.replace(' ', '')
    pos = 0

    def parse():
        nonlocal pos
        if s.startswith('if(lt(T,', pos):
            pos += len('if(lt(T,')
            m = re.match(r'[-0-9.e+]+', s[pos:])
            c = float(m.group(0))
            pos += len(m.group(0)) + 2  # '),'
            a = parse()
            pos += 1  # ','
            b = parse()
            pos += 1  # ')'
            return a if t < c else b
        m = re.match(r'\(([-0-9.e+]+)\*T([+-])([0-9.e+]+)\)/TB', s[pos:])
        pos += len(m.group(0))
        a, sign, b = float(m.group(1)), m.group(2), float(m.group(3))
        return (a * t + (b if sign == '+' else -b)) / tb

    return parse() * tb


SEGS = [(0, 1000, 1000), (1000, 2000, 2000), (2000, 4000, 2000), (4000, 5000, 3000), (5000, 6000, 1000)]


@pytest.mark.parametrize('t,want', [(0, 0), (0.5, 0.5), (1, 1), (1.5, 2), (2, 3), (3, 4), (4, 5), (4.5, 6.5), (5, 8), (5.9, 8.9)])
def test_piecewise_mapping(t, want):
    assert _eval(vs.setpts_expr(SEGS), t) == pytest.approx(want, abs=1e-6)


def test_total_and_gaps():
    assert vs.total_ms(SEGS) == 9000
    # a gap between segments and a late first segment keep normal speed
    segs = [(500, 1000, 1000), (2000, 3000, 1000)]
    assert vs.total_ms(segs) == 500 + 1000 + 1000 + 1000
    expr = vs.setpts_expr(segs)
    assert _eval(expr, 0.2) == pytest.approx(0.2)
    assert _eval(expr, 0.75) == pytest.approx(1.0)      # inside the slowed part
    assert _eval(expr, 1.5) == pytest.approx(2.0)       # gap: shifted, normal speed
    assert _eval(expr, 2.5) == pytest.approx(3.0)


def test_nothing_to_do():
    assert vs.setpts_expr([(0, 1000, 1000), (1000, 3000, 2000)]) == ''
    assert vs.setpts_filter([]) == ''


def test_many_segments_stay_shallow():
    segs = [(i * 100, (i + 1) * 100, 100 + (i % 3) * 50) for i in range(3000)]
    expr = vs.setpts_expr(segs)
    assert expr.count('if(') < 3000
    # depth of the if-tree grows with log2 of the pieces
    depth = max_depth = 0
    for ch in expr:
        depth += ch == '('
        depth -= ch == ')'
        max_depth = max(max_depth, depth)
    assert max_depth < 60
    # the last segment is slowed 2x: 10 ms before its end maps to 20 ms before the new end
    assert _eval(expr, 299.99) == pytest.approx(vs.total_ms(segs) / 1000 - 0.02, abs=1e-3)


def test_filter_escapes_commas():
    f = vs.setpts_filter(SEGS)
    assert f.startswith('setpts=') and ',' not in f.replace('\\,', '')


def test_save_load_clear(tmp_path):
    vs.save(tmp_path, [(1000, 2000, 1500.4), (0, 1000, 1000), (5, 5, 10)])
    assert vs.load(tmp_path) == [(0, 1000, 1000), (1000, 2000, 1500)]
    vs.clear(tmp_path)
    assert vs.load(tmp_path) is None


def test_long_filter_goes_to_a_file(tmp_path):
    cmd = ['-i', 'a.mp4', '-filter_complex', 'x' * 5000, '-map', '[v]', 'out.mp4']
    out = vs.filter_script_args(cmd, tmp_path)
    assert out[2:4] == ['-/filter_complex', 'filter_complex.txt']
    assert (tmp_path / 'filter_complex.txt').read_text(encoding='utf-8') == 'x' * 5000
    short = ['-filter_complex', 'null', 'o.mp4']
    assert vs.filter_script_args(short, tmp_path) == short


def _ffmpeg_major() -> int:
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        return 0
    out = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True).stdout
    m = re.search(r'ffmpeg version n?(\d+)', out)
    return int(m.group(1)) if m else 0


@pytest.mark.skipif(_ffmpeg_major() < 7, reason='needs ffmpeg 7 or later (for -/filter_complex)')
def test_ffmpeg_applies_the_timeline(tmp_path):
    src = tmp_path / 'in.mp4'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=size=64x48:rate=25',
                    '-t', '6', '-pix_fmt', 'yuv420p', str(src)], check=True)
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-i', 'in.mp4', '-filter_complex',
           f'[0:v]{vs.setpts_filter(SEGS)}[v]', '-map', '[v]', '-fps_mode', 'vfr', 'out.mp4']
    subprocess.run(vs.filter_script_args(cmd, tmp_path, limit=10), check=True, cwd=tmp_path)
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                str(tmp_path / 'out.mp4')], capture_output=True, text=True).stdout)
    assert dur == pytest.approx(9.0, abs=0.1)


def test_speedrate_only_computes_the_timeline():
    from videotrans.task._rate import SpeedRate
    sr = SpeedRate.__new__(SpeedRate)
    sr.video_for_clips = [{'start': 0, 'end': 1000, 'target_time': 1500, 'tts_index': 0},
                          {'start': 1000, 'end': 3000, 'target_time': 2000, 'tts_index': 1}]
    sr.should_audiorate = False
    sr.queue_tts = [{}, {}]
    clips, total = sr._video_speeddown()
    assert [c['actual_duration'] for c in clips] == [1500, 2000] and total == 3500


def test_vf_core_order():
    from videotrans.task._stage_assemble import AssembleMixin
    core = AssembleMixin._vf_core('sub.ass', 'cover', 'setpts=x')
    assert core == "cover,setpts=x,subtitles=filename='sub.ass'"
    assert AssembleMixin._vf_core(None, '', 'setpts=x') == 'setpts=x'


def test_speed_chain_needs_video_autorate(tmp_path):
    from videotrans.task._stage_assemble import AssembleMixin
    from videotrans.task.taskcfg import TaskCfgVTT
    vs.save(tmp_path, SEGS)
    on = SimpleNamespace(cfg=TaskCfgVTT(video_autorate=True, cache_folder=str(tmp_path)))
    off = SimpleNamespace(cfg=TaskCfgVTT(video_autorate=False, cache_folder=str(tmp_path)))
    assert AssembleMixin._speed_chain(on).startswith('setpts=')
    assert AssembleMixin._speed_chain(off) == ''

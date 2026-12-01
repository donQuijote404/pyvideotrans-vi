"""App wiring of "Cover original subtitles": ASS placement, filter chain, settings and texts."""
import json
from pathlib import Path

import pytest

from videotrans.task._stage_assemble import AssembleMixin
from videotrans.task.taskcfg import TaskCfgVTT
from videotrans.util._srt_ass import apply_ass_position

ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 384
PlayResY: 288

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,16,&Hffffff,&Hffffff,&H0,&H0,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,0
Style: Bottom,Arial,14,&Hffffff,&Hffffff,&H0,&H0,0,0,0,0,100,100,0,0,1,1,0,1,10,10,10,0

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Xin chào
"""


def _styles(path):
    return [l.split(',') for l in Path(path).read_text(encoding='utf-8').splitlines() if l.startswith('Style:')]


def test_apply_ass_position_bottom(tmp_path):
    p = tmp_path / 'a.ass'
    p.write_text(ASS, encoding='utf-8')
    apply_ass_position(str(p), True, 0.1)
    default, bottom = _styles(p)
    assert default[18] == '2' and default[21] == '29'  # 0.1 * 288
    assert bottom[18] == '1' and bottom[21] == '29'  # left stays left
    assert 'Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Xin chào' in p.read_text(encoding='utf-8')


def test_apply_ass_position_top(tmp_path):
    p = tmp_path / 'a.ass'
    p.write_text(ASS.replace('PlayResY: 288', 'PlayResY: 1080'), encoding='utf-8')
    apply_ass_position(str(p), False, 0.05)
    default, bottom = _styles(p)
    assert default[18] == '8' and default[21] == '54'
    assert bottom[18] == '7'


def test_vf_core_puts_cover_before_new_subtitles():
    assert AssembleMixin._vf_core('end.ass', '') == "subtitles=filename='end.ass'"
    assert AssembleMixin._vf_core(None, 'drawbox@hsc=x=1') == 'drawbox@hsc=x=1'
    assert AssembleMixin._vf_core('end.ass', 'A') == "A,subtitles=filename='end.ass'"


def test_task_cfg_accepts_cover_hardsub():
    assert TaskCfgVTT().cover_hardsub is False
    assert TaskCfgVTT(cover_hardsub=True).cover_hardsub is True


ROOT = Path(__file__).resolve().parents[1]
KEYS = ['Cover original subtitles', 'cover_hardsub_tips', 'Detecting original subtitles...',
        'No original subtitles found', 'hardsub_found', 'hardsub_detect_failed',
        'hardsub_cover_mode_title', 'hardsub_cover_mode_notice',
        'hardsub_cover_fps_title', 'hardsub_cover_fps_notice']


@pytest.mark.parametrize('lang', ['en_US', 'vi_VN', 'zh_CN', 'zh_TW'])
def test_texts_exist(lang):
    data = json.loads((ROOT / 'videotrans' / 'language' / f'{lang}.json').read_text(encoding='utf-8'))
    for k in KEYS:
        assert data.get(k), k
    assert data['hardsub_found'].count('{}') == 1


def test_settings_are_listed_in_advanced_video_tab():
    from videotrans.ui.advset_keys import ComboBox_Data, ComboBox_List, notices
    assert 'hardsub_cover_mode' in ComboBox_List
    assert ComboBox_Data['hardsub_cover_mode'] == ['blur', 'box']
    assert {'hardsub_cover_mode', 'hardsub_cover_fps'} <= set(notices['video'])

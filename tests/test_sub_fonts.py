"""Fonts for hard subtitles (bundled and imported) and centring new subtitles on the covered ones."""
import shutil
from pathlib import Path

import pytest

from videotrans.util import sub_fonts as sf

BUNDLED = sf.FONTS_DIR / 'BeVietnamPro-SemiBold.ttf'


def test_names_are_read_from_the_file():
    names = sf.font_names(BUNDLED)
    assert names[sf.FAMILY] == 'Be Vietnam Pro SemiBold'
    assert names[sf.TYPO_FAMILY] == 'Be Vietnam Pro'


@pytest.mark.parametrize('asked,want', [
    ('Be Vietnam Pro SemiBold', 'Be Vietnam Pro SemiBold'),
    ('Be Vietnam Pro', 'Be Vietnam Pro SemiBold'),   # what Qt shows
    ('be vietnam pro semibold', 'Be Vietnam Pro SemiBold'),
    ('Arial', 'Arial'),                              # a system font: unchanged
    ('', ''),
])
def test_resolve_font_name(asked, want):
    assert sf.resolve_font_name(asked) == want


def test_import_font(tmp_path):
    dest, name = sf.import_font(BUNDLED, folder=tmp_path / 'fonts')
    assert dest.exists() and name == 'Be Vietnam Pro SemiBold'
    assert sf.resolve_font_name('Be Vietnam Pro', folder=tmp_path / 'fonts') == name
    bad = tmp_path / 'x.txt'
    bad.write_text('x')
    with pytest.raises(ValueError):
        sf.import_font(bad, folder=tmp_path / 'fonts')
    junk = tmp_path / 'junk.ttf'
    junk.write_bytes(b'\x00' * 64)
    with pytest.raises(ValueError):
        sf.import_font(junk, folder=tmp_path / 'fonts')


def test_old_default_style_is_upgraded():
    from videotrans.configure.constants import DEFAULT_STYLE, PREVIOUS_DEFAULT_STYLE, upgrade_default_style
    assert upgrade_default_style(dict(PREVIOUS_DEFAULT_STYLE)) == DEFAULT_STYLE
    mine = dict(PREVIOUS_DEFAULT_STYLE, Fontsize=24)   # changed by the user: kept
    assert upgrade_default_style(mine) is mine


ASS = """[Script Info]
PlayResX: 384
PlayResY: 288

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,16,&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H00000000&,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Xin chào, các bạn
Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,Dòng một\\NDòng hai
"""


def test_center_on_the_covered_band(tmp_path):
    from videotrans.util._srt_ass import apply_ass_center
    p = tmp_path / 'a.ass'
    p.write_text(ASS, encoding='utf-8')
    apply_ass_center(str(p), 0.875)
    lines = [x for x in p.read_text(encoding='utf-8').splitlines() if x.startswith('Dialogue:')]
    assert lines[0].endswith(',,{\\an5\\pos(192,252)}Xin chào, các bạn')
    assert '{\\an5\\pos(192,252)}Dòng một' in lines[1]
    assert 'Style: Default,Arial,16' in p.read_text(encoding='utf-8')  # styles untouched


def test_subtitle_center_of_region():
    from videotrans.util import hardsub_cover as hc
    r = hc.CoverRegion(x=100, y=600, w=400, h=80, frame_w=1280, frame_h=720)
    assert hc.subtitle_center(r) == pytest.approx(640 / 720)


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not found')
def test_set_ass_font_centres_and_resolves(tmp_path, monkeypatch):
    import json
    from videotrans.util import _srt_ass
    (tmp_path / 'videotrans').mkdir()
    from videotrans.configure.constants import DEFAULT_STYLE
    (tmp_path / 'videotrans' / 'ass.json').write_text(json.dumps(dict(DEFAULT_STYLE, Fontname='Be Vietnam Pro')),
                                                      encoding='utf-8')
    monkeypatch.setattr(_srt_ass, 'ROOT_DIR', tmp_path.as_posix())
    srt = tmp_path / 'a.srt'
    srt.write_text('1\n00:00:01,000 --> 00:00:02,000\nXin chào\n', encoding='utf-8')
    ass = Path(_srt_ass.set_ass_font(srt.as_posix(), position=('center', 0.5))).read_text(encoding='utf-8')
    assert 'Style: Default,Be Vietnam Pro SemiBold,' in ass
    assert '\\an5\\pos(' in ass

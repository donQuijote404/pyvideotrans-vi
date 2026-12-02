"""Film dubbing fixes: the dub stays on the picture, the original voices are kept quieter,
and hard subtitles use the bundled Vietnamese font."""
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from videotrans.configure.config import app_cfg


@pytest.fixture(autouse=True)
def _cli_mode(monkeypatch):
    monkeypatch.setattr(app_cfg, "exec_mode", "cli")


# --- 1. a line that stays too long delays only its neighbours -------------------
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not found")
def test_overflow_does_not_delay_the_rest(tmp_path):
    pytest.importorskip("pydub.generators")
    from pydub import AudioSegment
    from pydub.generators import Sine
    from pydub.silence import detect_nonsilent
    from videotrans.task._rate import SpeedRate

    queue = []
    # (start, end, dub length): the first dub is twice as long as its slot
    for i, (start, end, dub) in enumerate([(0, 1000, 2000), (1000, 3000, 500), (3000, 4000, 500)]):
        wav = (tmp_path / f"{i}.wav").as_posix()
        Sine(440, sample_rate=48000).to_audio_segment(duration=dub).set_channels(2).export(wav, format="wav")
        queue.append({"line": i + 1, "text": "x", "start_time": start, "end_time": end, "filename": wav})
    rate = SpeedRate(queue_tts=queue, should_audiorate=True, raw_total_time=5000,
                     target_audio=(tmp_path / "target.wav").as_posix(), cache_folder=tmp_path.as_posix())
    rate.max_audio_speed_rate = 1.0  # the long line cannot be sped up
    rate.run()
    track = AudioSegment.from_file(rate.target_audio)
    sound = detect_nonsilent(track, min_silence_len=50, silence_thresh=-40)
    # line 2 waits for line 1, but line 3 is back on time (it used to start at 4000)
    assert sound[0][0] < 60 and abs(sound[-1][0] - 3000) < 60


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not found")
@pytest.mark.parametrize("fit_short,want", [(True, 1250), (False, 1000)])
def test_short_line_is_stretched_to_the_speech(tmp_path, monkeypatch, fit_short, want):
    pytest.importorskip("pydub.generators")
    from pydub import AudioSegment
    from pydub.generators import Sine
    from videotrans.task import _rate
    monkeypatch.setattr(_rate, "HAS_RUBBERBAND", False)  # ffmpeg atempo, available everywhere
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(_rate, "ProcessPoolExecutor", ThreadPoolExecutor)  # workers would not see the test mocks
    queue = []
    # the character speaks 2 s (then silence until 4 s); the dub of line 1 is 1 s,
    # line 2 is about as long as its speech and is left alone
    for i, (start, end, dub) in enumerate([(0, 2000, 1000), (4000, 5000, 980)]):
        wav = (tmp_path / f"{i}.wav").as_posix()
        Sine(440, sample_rate=48000).to_audio_segment(duration=dub).set_channels(2).export(wav, format="wav")
        queue.append({"line": i + 1, "text": "x", "start_time": start, "end_time": end, "filename": wav})
    rate = _rate.SpeedRate(queue_tts=queue, should_audiorate=True, raw_total_time=6000, fit_short=fit_short,
                           target_audio=(tmp_path / "target.wav").as_posix(), cache_folder=tmp_path.as_posix())
    assert rate.min_audio_speed_rate == 0.8
    rate.run()
    assert abs(len(AudioSegment.from_file(queue[0]["filename"])) - want) < 40  # 1000 / 0.8, capped by the speed
    assert abs(len(AudioSegment.from_file(queue[1]["filename"])) - 980) < 40


def test_film_mode_speeds_up_the_dub():
    from videotrans.task._stage_film import FilmMixin
    cfg = SimpleNamespace(film_mode=True, video_autorate=False, voice_autorate=False)
    obj = SimpleNamespace(cfg=cfg)
    FilmMixin._apply_film_mode(obj)
    assert cfg.voice_autorate is True and cfg.is_separate and cfg.enable_diariz
    cfg2 = SimpleNamespace(film_mode=True, video_autorate=True, voice_autorate=False)
    FilmMixin._apply_film_mode(SimpleNamespace(cfg=cfg2))
    assert cfg2.voice_autorate is False  # slowing the video already makes room


def test_cast_prompt_asks_for_short_lines():
    from videotrans.util.film_cast import cast_prompt
    text = cast_prompt({"spk0": {"gender": "male", "lines": 3}, "spk1": {"gender": "female", "lines": 2}},
                       [(1, "spk0"), (2, "spk1")])
    assert "dubbed" in text and "concise" in text and "faithful" in text


# --- 2. original voices kept, quieter ------------------------------------------------
def _mixer(tmp_path, **cfg):
    from videotrans.task._stage_audio import AudioMixin
    for name in ("target.wav", "vocal.wav", "instrument.wav", "source.wav"):
        (tmp_path / name).write_bytes(b"x" * 2048)
    base = dict(film_mode=True, video_autorate=False, cache_folder=tmp_path.as_posix(),
                target_wav=(tmp_path / "target.wav").as_posix(), vocal=(tmp_path / "vocal.wav").as_posix(),
                instrument=(tmp_path / "instrument.wav").as_posix(), source_wav=(tmp_path / "source.wav").as_posix())
    base.update(cfg)
    obj = SimpleNamespace(cfg=SimpleNamespace(**base), should_dubbing=True, _exit=lambda: False,
                          signal=lambda **kw: None)
    return AudioMixin, obj


@pytest.mark.parametrize("cfg,vol,src", [
    ({}, 0.2, "vocal.wav"),
    ({"instrument": None}, 0.3, "source.wav"),  # no separation: the whole original audio, quieter
])
def test_original_voices_are_mixed_quieter(tmp_path, monkeypatch, cfg, vol, src):
    from videotrans.task import _stage_audio
    calls = []
    monkeypatch.setattr(_stage_audio, "runffmpeg", lambda cmd, **kw: calls.append(cmd) or
                        Path(kw["cmd_dir"], cmd[-1]).write_bytes(b"y" * 2048))
    monkeypatch.setitem(_stage_audio.settings, "film_original_volume", vol)
    mixin, obj = _mixer(tmp_path, **cfg)
    mixin._film_original_voice(obj)
    assert len(calls) == 1
    cmd = calls[0]
    assert cmd[cmd.index("-i", 3) + 1].endswith(src)
    assert f"volume={vol:.3f}" in cmd[cmd.index("-filter_complex") + 1]
    assert Path(obj.cfg.target_wav).read_bytes() == b"y" * 2048


@pytest.mark.parametrize("cfg,vol", [({}, 0), ({"video_autorate": True}, 0.2), ({"film_mode": False}, 0.2)])
def test_original_voices_left_out(tmp_path, monkeypatch, cfg, vol):
    from videotrans.task import _stage_audio
    calls = []
    monkeypatch.setattr(_stage_audio, "runffmpeg", lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setitem(_stage_audio.settings, "film_original_volume", vol)
    mixin, obj = _mixer(tmp_path, **cfg)
    mixin._film_original_voice(obj)
    assert calls == []


# --- 3. bundled font -------------------------------------------------------------------
def test_bundled_font_is_copied_for_ffmpeg(tmp_path):
    from videotrans.util import _srt_ass
    assert any(p.suffix == ".ttf" for p in _srt_ass.FONTS_DIR.iterdir())
    assert _srt_ass.bundled_fonts(tmp_path) == "fonts"
    assert (tmp_path / "fonts" / "BeVietnamPro-SemiBold.ttf").stat().st_size > 10000


def test_vf_core_passes_the_fonts_dir():
    from videotrans.task._stage_assemble import AssembleMixin
    assert AssembleMixin._vf_core("a.ass", fontsdir="fonts") == "subtitles=filename='a.ass':fontsdir='fonts'"
    assert AssembleMixin._vf_core("a.ass") == "subtitles=filename='a.ass'"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not found")
def test_default_style_without_ass_json(tmp_path, monkeypatch):
    from videotrans.configure.constants import DEFAULT_STYLE
    from videotrans.util import _srt_ass
    monkeypatch.setattr(_srt_ass, "ROOT_DIR", tmp_path.as_posix())  # no videotrans/ass.json there
    srt = tmp_path / "a.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nXin chào các bạn\n", encoding="utf-8")
    ass = Path(_srt_ass.set_ass_font(srt.as_posix())).read_text(encoding="utf-8")
    style = next(line for line in ass.splitlines() if line.startswith("Style: Default"))
    assert DEFAULT_STYLE["Fontname"] in style and DEFAULT_STYLE["Fontname"] == "Be Vietnam Pro SemiBold"

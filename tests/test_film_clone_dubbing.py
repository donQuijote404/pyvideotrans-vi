"""Film mode + voice cloning: each line speaks with its speaker's sample (F5)."""
from pathlib import Path

import pytest

from videotrans import tts
from videotrans.configure.config import app_cfg
from videotrans.task import _stage_dubbing
from videotrans.task.taskcfg import TaskCfgVTT
from videotrans.task.trans_create import TransCreate
from videotrans.util.help_misc import vail_file


@pytest.fixture(autouse=True)
def _app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_cfg, "exec_mode", "cli")
    monkeypatch.setattr(app_cfg, "stoped_uuid_set", set())
    monkeypatch.setattr(app_cfg, "line_roles", {})
    cache = tmp_path / "dubbing_cache"
    cache.mkdir()
    monkeypatch.setattr(_stage_dubbing, "DUBBING_CACHE", cache.as_posix())


@pytest.fixture
def tts_calls(monkeypatch):
    calls = []

    def run_tts(*, queue_tts, **kwargs):
        dubbed = []
        for it in queue_tts:
            if vail_file(it["filename"]):
                continue
            Path(it["filename"]).write_bytes(Path(it["ref_wav"]).read_bytes() + it["ref_text"].encode())
            dubbed.append(it["line"])
        calls.append(dubbed)

    monkeypatch.setattr(_stage_dubbing, "run_tts", run_tts)
    return calls


def _dub(tmp_path, sample: bytes):
    trk = TransCreate(cfg=TaskCfgVTT(
        name=(tmp_path / "ep1.mp4").as_posix(), noextname="ep1", uuid="ep1-uuid",
        target_dir=(tmp_path / "out").as_posix(), cache_folder=(tmp_path / "tmp").as_posix(),
        source_language_code="zh-cn", target_language_code="vi", voice_role="clone", tts_type=tts.F5_TTS))
    Path(trk.cfg.target_dir).mkdir(parents=True, exist_ok=True)
    Path(trk.cfg.cache_folder).mkdir(parents=True, exist_ok=True)
    srt = "1\n00:00:00,500 --> 00:00:03,500\n{}\n"
    Path(trk.cfg.source_sub).write_text(srt.format("你好"), encoding="utf-8")
    Path(trk.cfg.target_sub).write_text(srt.format("Xin chào"), encoding="utf-8")
    ref = tmp_path / "spk0.wav"
    ref.write_bytes(sample)
    trk._film_line_voice = lambda i: {"voice": "clone", "pitch": "+0Hz", "ref": str(ref), "ref_text": " hi"}

    def no_cut():
        raise AssertionError("lines with a speaker sample are not cut from the video")

    trk._create_ref_from_vocal = no_cut
    trk.dubbing()
    return [Path(it["filename"]).read_bytes() for it in trk.queue_tts], trk.queue_tts


def test_line_uses_the_speaker_sample(tmp_path, tts_calls):
    audio, queue = _dub(tmp_path, b"voice A")
    assert audio == [b"voice A hi"] and queue[0].get("ref_fixed")
    # same sample: from the cache; another sample: dubbed again
    assert _dub(tmp_path, b"voice A")[0] == [b"voice A hi"]
    assert _dub(tmp_path, b"voice B")[0] == [b"voice B hi"]
    assert tts_calls == [[1], [], [1]]

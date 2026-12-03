"""Film mode optimisations: shortening long dubbed lines, ducking the original voices,
batched text detection."""
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sf = pytest.importorskip("soundfile")

from videotrans.util import film_duck, film_shorten as fs  # noqa: E402


# --- shortening ------------------------------------------------------------
def test_count_units():
    assert fs.count_units("Ta sẽ không bao giờ quên, huynh à!", "vi") == 8
    assert fs.count_units("我永远不会忘记，师兄！", "zh-cn") == 9


def _item(start, end, text):
    return {"start_time_source": start, "end_time_source": end, "text": text}


def test_find_long_lines_gives_a_budget_that_fits():
    items = [_item(0, 1000, "một hai ba bốn năm sáu bảy tám chín mười"),   # 2 s dub for 1 s (+300 ms gap)
             _item(2000, 3000, "ngắn thôi nhé"),                           # fits
             _item(4000, 5000, "một hai ba bốn năm sáu")]                   # 1.2 s: only sped up
    long = fs.find_long_lines(items, [2000, 900, 1200], ratio=1.25, lang="vi")
    assert [x["index"] for x in long] == [0]
    # 10 words in 2 s, 1.3 s available -> about 7 words
    assert long[0]["max"] == int(10 * 1.1 * 1300 / 2000)


def test_parse_reply_skips_noise():
    reply = "Sure:\n1. Ta không quên đâu.\n**2.** \"Đi thôi\"\n3) MAX 4\n9. ngoài phạm vi"
    assert fs.parse_reply(reply, 3) == {1: "Ta không quên đâu.", 2: "Đi thôi"}


def test_shorten_keeps_only_shorter_lines():
    lines = [{"index": 4, "text": "một hai ba bốn năm sáu", "max": 3},
             {"index": 7, "text": "một hai ba", "max": 2}]
    seen = {}

    def ask(system, user):
        seen["user"] = user
        return "1. một hai ba\n2. một hai ba bốn năm"
    out = fs.shorten(ask, lines, {4: "原文一", 7: "原文二"}, "vi")
    assert out == {4: "một hai ba"}
    assert "MAX 3" in seen["user"] and "SOURCE: 原文一" in seen["user"]


def _srt(path, rows):
    lines = []
    for n, (a, b, text) in enumerate(rows, 1):
        def ts(ms):
            return f"00:00:{ms // 1000:02d},{ms % 1000:03d}"
        lines.append(f"{n}\n{ts(a)} --> {ts(b)}\n{text}\n")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _wav(path, seconds, sr=16000, amp=0.3):
    t = np.arange(int(seconds * sr)) / sr
    sf.write(str(path), (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32), sr)


def test_film_mixin_rewrites_the_long_line_in_the_target_subtitles(tmp_path):
    from videotrans.task._stage_film import FilmMixin
    from videotrans.util.help_srt import get_subtitle_from_srt, get_srt_from_list

    src, tgt = tmp_path / "zh.srt", tmp_path / "vi.srt"
    _srt(src, [(0, 1000, "我永远不会忘记"), (3000, 4000, "走吧")])
    _srt(tgt, [(0, 1000, "Ta sẽ mãi mãi không bao giờ quên được chuyện này đâu huynh"), (3000, 4000, "Đi thôi")])
    _wav(tmp_path / "0.wav", 2.6)
    _wav(tmp_path / "1.wav", 0.6)

    class Task(FilmMixin):
        should_trans = True
        uuid = "t"

        def _exit(self):
            return False

        def signal(self, **kw):
            pass

        def _save_srt_target(self, subs, file):
            Path(file).write_text(get_srt_from_list(subs), encoding="utf-8")

    t = Task()
    t.cfg = SimpleNamespace(film_mode=True, target_language_code="vi", source_sub=str(src), target_sub=str(tgt))
    t.queue_tts = [dict(_item(0, 1000, "Ta sẽ mãi mãi không bao giờ quên được chuyện này đâu huynh"),
                        filename=str(tmp_path / "0.wav"), sub_index=0),
                   dict(_item(3000, 4000, "Đi thôi"), filename=str(tmp_path / "1.wav"), sub_index=1)]
    asked = []
    t._film_llm = lambda: SimpleNamespace(ask=lambda s, u: asked.append(u) or "1. Ta không quên đâu huynh")
    assert t._film_shorten_long_lines() is True
    assert len(asked) == 1 and "我永远不会忘记" in asked[0]
    assert [s["text"] for s in get_subtitle_from_srt(str(tgt))] == ["Ta không quên đâu huynh", "Đi thôi"]


def test_openaicompat_ask_strips_think():
    import sys
    for mod in ("tenacity", "openai"):
        pytest.importorskip(mod)
        if type(sys.modules[mod]).__name__ == "MagicMock":
            pytest.skip(f"{mod} is mocked")
    from videotrans.translator._openaicompat import OpenAICampat
    ob = OpenAICampat.__new__(OpenAICampat)
    ob.ainame, ob.api_url, ob.model_name = "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ob.temperature, ob.reasoning_effort, ob.max_tokens = 0.2, None, 1000
    sent = {}

    def create(kwargs):
        sent.update(kwargs)
        msg = SimpleNamespace(content="<think>hmm</think>1. Ngắn")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])
    ob._create_completion = create
    assert ob.ask("sys", "user") == "1. Ngắn"
    assert sent["messages"][0] == {"role": "system", "content": "sys"} and sent["max_tokens"] == 1000


# --- ducking -----------------------------------------------------------------
def _rms(x):
    return float(np.sqrt((x ** 2).mean()))


def test_duck_follows_dub_and_original_lines(tmp_path):
    sr = 16000
    src, dub, out = tmp_path / "vocal.wav", tmp_path / "dub.wav", tmp_path / "out.wav"
    _wav(src, 6.0, sr, amp=0.5)
    d = np.zeros(int(6 * sr), dtype=np.float32)
    d[int(1.0 * sr):int(2.0 * sr)] = 0.3 * np.sin(2 * np.pi * 300 * np.arange(sr) / sr)  # dub speaks 1-2 s
    sf.write(str(dub), d, sr)
    film_duck.duck(str(src), str(dub), str(out), [(4000, 4500)], low=0.2, high=0.8)  # original line 4-4.5 s
    y, _ = sf.read(str(out))
    ref = _rms(sf.read(str(src))[0][:sr // 2])

    def level(a, b):
        return _rms(y[int(a * sr):int(b * sr)]) / ref
    assert level(1.2, 1.8) == pytest.approx(0.2, abs=0.03)   # under the dub
    assert level(4.1, 4.4) == pytest.approx(0.2, abs=0.03)   # under an original line
    assert level(2.8, 3.6) == pytest.approx(0.8, abs=0.03)   # between the lines
    assert level(5.2, 5.9) == pytest.approx(0.8, abs=0.03)
    # a fade, not a jump: the level goes down before the dub starts
    assert 0.2 < level(0.9, 0.95) < 0.8 or level(0.9, 0.95) == pytest.approx(0.2, abs=0.05)


def test_gap_level_follows_the_slider():
    assert film_duck.gap_level(0.2, 3) == pytest.approx(0.6)
    assert film_duck.gap_level(0.1, 3) == pytest.approx(0.3)
    assert film_duck.gap_level(0.5, 3) == 1.0      # never above 100 %
    assert film_duck.gap_level(0.2, 1) == pytest.approx(0.2)  # 1 = one fixed level
    assert film_duck.gap_level(0.2, 0.5) == pytest.approx(0.2)


def test_gain_curve_is_low_through_the_whole_mask():
    m = np.zeros(200, dtype=bool)
    m[80:120] = True
    g = film_duck.gain_curve(m, 0.2, 1.0)
    assert np.allclose(g[80:120], 0.2) and g[0] == pytest.approx(1.0) and g[-1] == pytest.approx(1.0)
    assert 0.2 < g[70] < 1.0


# --- batched text detection ---------------------------------------------------
def test_detect_batch_matches_single_strips():
    model = os.environ.get("PYVT_OCR_MODEL")
    if not model or not Path(model).is_file():
        pytest.skip("set PYVT_OCR_MODEL to the PP-OCR det model")
    pytest.importorskip("onnxruntime")
    from PIL import Image, ImageDraw, ImageFont
    from videotrans.util.hardsub_cover import TextDetector
    det = TextDetector(model, use_gpu=False)
    strips = []
    for k, x in enumerate((40, 300, 0)):
        img = Image.new("RGB", (960, 96), (30, 40, 50))
        if k < 2:
            ImageDraw.Draw(img).text((x, 24), "Subtitle line %d" % k, fill=(255, 255, 255),
                                     font=ImageFont.load_default(size=40))
        strips.append(np.asarray(img))
    batch = det.detect_batch(strips)
    assert len(batch) == 3 and batch[2] == []
    for k in (0, 1):
        assert batch[k], k
        x1 = min(b[0] for b in batch[k])
        assert abs(x1 - (40, 300)[k]) < 30
        assert all(0 <= b[1] < b[3] <= 96 for b in batch[k])

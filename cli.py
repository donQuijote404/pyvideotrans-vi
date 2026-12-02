"""
pyVideoTrans CLI — command-line interface for video translation, dubbing, and transcription.

Usage examples:
  # Speech to text
  uv run cli.py --task stt --name "D:/videos/demo.mp4" --recogn_type 0 --model_name large-v3

  # Subtitle translation
  uv run cli.py --task sts --name "D:/subs/source.srt" --target_language_code en

  # Text to speech
  uv run cli.py --task tts --name "C:/subs/movie.srt" --tts_type 0 --voice_role "zh-CN-YunyangNeural"

  # Full video translation
  uv run cli.py --task vtv --name "E:/movies/clip.mp4" --source_language_code zh-cn --target_language_code en --voice_role "en-US-GuyNeural" --cuda
"""

# TODO:  字典统一使用 videotrans/language/*.json


import asyncio
import multiprocessing
import os
import sys
import re
import argparse
from dataclasses import asdict
from multiprocessing import freeze_support
from pathlib import Path
from typing import Dict,  Optional

import torch.cuda

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# ---------------------------------------------------------------------------
# TEXT_DB — zh/en strings for all CLI output (vi added below)
# ---------------------------------------------------------------------------
TEXT_DB: Dict[str, Dict[str, str]] = {
    # --- Log messages ---
    "exec_stt_task": {"zh": "[执行任务] 语音转录 (STT)", "en": "[Task] Speech Transcription (STT)"},
    "exec_tts_task": {"zh": "[执行任务] 语音合成 (TTS)", "en": "[Task] Text-to-Speech (TTS)"},
    "exec_sts_task": {"zh": "[执行任务] 字幕翻译 (STS)", "en": "[Task] Subtitle Translation (STS)"},
    "exec_vtv_task": {"zh": "[执行任务] 视频翻译 (VTV)", "en": "[Task] Video Translation (VTV)"},
    "process_file":  {"zh": "[处理文件] {}", "en": "[File] {}"},
    "param_list":    {"zh": "[参数列表] {}", "en": "[Params] {}"},
    "output_dir":    {"zh": "[输出目录] {}", "en": "[Output Dir] {}"},
    "done":          {"zh": "[完成] 任务执行完毕", "en": "[Done] Task completed successfully"},
    "failed":        {"zh": "[失败] 任务执行出错: {}", "en": "[Failed] Task error: {}"},

    # --- Argparse descriptions ---
    "cli_desc": {
        "zh": "pyVideoTrans 命令行模式\n文档: https://pyvideotrans.com/cli",
        "en": "pyVideoTrans CLI Mode\nDocs: https://pyvideotrans.com/cli"
    },
    "cli_epilog": {
        "zh": "示例:\n"
              "  %(prog)s --task stt --name \"D:/demo.mp4\" --recogn_type 0 --model_name large-v3\n"
              "  %(prog)s --task tts --name \"D:/demo.srt\" --tts_type 0 --voice_role \"zh-CN-YunyangNeural\"\n"
              "  %(prog)s --task sts --name \"D:/demo.srt\" --target_language_code en\n"
              "  %(prog)s --task vtv --name \"D:/demo.mp4\" --source_language_code zh-cn --target_language_code en --voice_role \"en-US-GuyNeural\"\n"
              "  %(prog)s --list providers\n"
              "  %(prog)s --list languages",
        "en": "Examples:\n"
              "  %(prog)s --task stt --name \"D:/demo.mp4\" --recogn_type 0 --model_name large-v3\n"
              "  %(prog)s --task tts --name \"D:/demo.srt\" --tts_type 0 --voice_role \"zh-CN-YunyangNeural\"\n"
              "  %(prog)s --task sts --name \"D:/demo.srt\" --target_language_code en\n"
              "  %(prog)s --task vtv --name \"D:/demo.mp4\" --source_language_code zh-cn --target_language_code en --voice_role \"en-US-GuyNeural\"\n"
              "  %(prog)s --list providers\n"
              "  %(prog)s --list languages"
    },
    "help_task": {
        "zh": "任务类型: stt(语音转录), tts(文字配音), sts(字幕翻译), vtv(视频翻译)",
        "en": "Task type: stt(Speech to Text), tts(Text to Speech), sts(Subtitle Trans), vtv(Video Trans)"
    },
    "help_name": {
        "zh": "待处理文件的绝对路径 (请使用双引号包裹含空格的路径)",
        "en": "Absolute path of the file to process (wrap in quotes if path contains spaces)"
    },
    "help_list": {
        "zh": "列出可用选项: providers(渠道), languages(语言), models(模型)",
        "en": "List available options: providers, languages, models"
    },
    "help_output_dir": {
        "zh": "输出目录 (默认: 与输入文件同级的 _video_out 目录)",
        "en": "Output directory (default: _video_out alongside input file)"
    },
    "help_log_level": {
        "zh": "日志级别: DEBUG, INFO, WARNING, ERROR (默认: WARNING)",
        "en": "Log level: DEBUG, INFO, WARNING, ERROR (default: WARNING)"
    },
    "help_verbose": {
        "zh": "显示详细输出 (等同于 --log-level INFO)",
        "en": "Show verbose output (equivalent to --log-level INFO)"
    },
    "help_quiet": {
        "zh": "静默模式,仅输出错误",
        "en": "Quiet mode, only output errors"
    },

    # --- STT params ---
    "group_stt":       {"zh": "STT (语音转录) 参数", "en": "STT (Speech Transcription) Parameters"},
    "help_recogn_type": {"zh": "语音识别渠道编号", "en": "Speech recognition provider index"},
    "help_detect_lang":  {"zh": "音频视频发音语言", "en": "Source language of audio/video"},
    "help_model_name": {
        "zh": "语音识别模型名称\nfaster-whisper(0) 和 openai-whisper(1) 可选: {}\n其他渠道请在软件界面中查看",
        "en": "ASR model name\nfaster-whisper(0) & openai-whisper(1) options: {}\nOthers: check GUI"
    },
    "help_cuda":           {"zh": "启用CUDA加速", "en": "Enable CUDA acceleration"},
    "help_remove_noise":   {"zh": "启用降噪", "en": "Enable noise reduction"},
    "help_enable_diariz":  {"zh": "启用说话人识别", "en": "Enable speaker diarization"},
    "help_nums_diariz":    {"zh": "指定说话人数量", "en": "Number of speakers"},
    "help_rephrase":       {"zh": "重新断句 (0=默认, 1=LLM断句)", "en": "Rephrase (0=default, 1=LLM)"},
    "help_fix_punc":       {"zh": "恢复标点符号", "en": "Restore punctuation"},

    # --- TTS params ---
    "group_tts":         {"zh": "TTS (文字配音) 参数", "en": "TTS (Text-to-Speech) Parameters"},
    "help_tts_type":     {"zh": "配音渠道编号", "en": "TTS provider index"},
    "help_voice_role":   {"zh": "音色名称 (TTS模式必选)", "en": "Voice role name (required for TTS)"},
    "help_voice_rate":   {"zh": "语速 (如 +20%%, -10%%)", "en": "Speech rate (e.g. +20%%, -10%%)"},
    "help_volume":       {"zh": "音量 (如 +50%%, -30%%)", "en": "Volume (e.g. +50%%, -30%%)"},
    "help_pitch":        {"zh": "音调 (如 +10Hz, -5Hz)", "en": "Pitch (e.g. +10Hz, -5Hz)"},
    "help_voice_autorate": {"zh": "自动加速音频以对齐字幕", "en": "Auto-speed audio to match subtitles"},
    "help_align_sub_audio": {"zh": "强制修改字幕以对齐音频", "en": "Force subtitle adjustment to align with audio"},

    # --- Translation params ---
    "group_trans":        {"zh": "Translation (翻译) 参数", "en": "Translation Parameters"},
    "help_translate_type": {"zh": "翻译渠道编号", "en": "Translation provider index"},
    "help_source_lang":   {"zh": "源语言代码 (STS默认auto, VTV必选)", "en": "Source language (auto for STS, required for VTV)"},
    "help_target_lang":   {"zh": "目标语言代码 (必选)", "en": "Target language (required)"},

    # --- VTV extra params ---
    "group_vtv":           {"zh": "VTV (视频翻译) 额外参数", "en": "VTV Extra Parameters"},
    "help_video_autorate": {"zh": "自动慢速视频以对齐字幕", "en": "Auto-slow video to match subtitles"},
    "help_is_separate":    {"zh": "分离人声背景声", "en": "Separate vocals and background"},
    "help_recogn2pass":    {"zh": "二次语音识别", "en": "Enable 2-pass recognition"},
    "help_subtitle_type":  {"zh": "字幕类型 (0=无, 1=硬, 2=软, 3=硬双, 4=软双)", "en": "Subtitle type (0=None, 1=Hard, 2=Soft, 3=Hard Dual, 4=Soft Dual)"},
    "help_cover_hardsub":  {"zh": "检测并模糊原视频中的硬字幕，新硬字幕放在同一位置", "en": "Find subtitles burned into the source video and blur them; new hard subtitles go on the same spot"},
    "help_film_mode":      {"zh": "电影配音：保留背景音，按说话人自动分配男女声，LLM 翻译保持称呼一致，保留原声音轨", "en": "Film dubbing: keep music, a voice per speaker by gender, consistent pronouns in LLM translation, original audio as a 2nd track"},
    "help_film_cast_file": {"zh": "电影配音：剧集角色表文件 (JSON)，各集共用角色名称和音色", "en": "Film dubbing: cast file (JSON) of the series, so episodes share character names and voices"},
    "help_film_original_volume": {"zh": "电影配音：配音下保留的原声音量 0-1（0 为去除，默认取设置值 0.2）", "en": "Film dubbing: volume of the original voices kept under the dub, 0-1 (0 removes them; default: the setting, 0.2)"},
    "help_clear_cache":    {"zh": "完成后清理缓存 (默认)", "en": "Clear cache after finish (default)"},
    "help_no_clear_cache": {"zh": "不清理缓存", "en": "Do not clear cache"},

    # --- Error messages ---
    "err_missing_task": {
        "zh": "缺少 --task 参数,可选值: stt, tts, sts, vtv\n使用 --help 查看详细帮助",
        "en": "Missing --task parameter. Choose: stt, tts, sts, vtv\nUse --help for details"
    },
    "err_file_not_found": {
        "zh": "文件不存在: {}\n请检查路径是否正确,含空格的路径请用双引号包裹",
        "en": "File not found: {}\nCheck path, wrap space-containing paths in quotes"
    },
    "err_tts_role_required": {
        "zh": "TTS 模式下 --voice_role 是必选参数\n使用 --list providers 查看可用渠道和音色",
        "en": "--voice_role is required for TTS mode\nUse --list providers to see available options"
    },
    "err_sts_target_required": {
        "zh": "--target_language_code 是必选参数\n使用 --list languages 查看可用语言",
        "en": "--target_language_code is required\nUse --list languages to see available options"
    },
    "err_vtv_missing": {
        "zh": "VTV 模式缺少必选参数: {}",
        "en": "VTV mode missing required params: {}"
    },
    "miss_source_lang": {"zh": "--source_language_code", "en": "--source_language_code"},
    "miss_target_lang": {"zh": "--target_language_code", "en": "--target_language_code"},

    # --- List output ---
    "list_providers_header": {
        "zh": "\n=== 可用渠道 ===\n\n--- 语音识别 (STT) ---",
        "en": "\n=== Available Providers ===\n\n--- Speech Recognition (STT) ---"
    },
    "list_trans_header":     {"zh": "\n--- 翻译 (Translation) ---", "en": "\n--- Translation ---"},
    "list_tts_header":       {"zh": "\n--- 配音 (TTS) ---", "en": "\n--- Text-to-Speech (TTS) ---"},
    "list_languages_header": {"zh": "\n=== 可用语言代码 ===", "en": "\n=== Available Language Codes ==="},
    "list_models_header":    {"zh": "\n=== faster-whisper 可用模型 ===", "en": "\n=== faster-whisper Models ==="},
}

# Vietnamese (vi) strings; keys missing here fall back to English
_TEXT_DB_VI: Dict[str, str] = {
    "exec_stt_task": "[Tác vụ] Chuyển giọng nói thành văn bản (STT)",
    "exec_tts_task": "[Tác vụ] Lồng tiếng (TTS)",
    "exec_sts_task": "[Tác vụ] Dịch phụ đề (STS)",
    "exec_vtv_task": "[Tác vụ] Dịch video (VTV)",
    "process_file": "[Tệp] {}",
    "param_list": "[Tham số] {}",
    "output_dir": "[Thư mục đầu ra] {}",
    "done": "[Xong] Tác vụ đã hoàn tất",
    "failed": "[Lỗi] Tác vụ gặp lỗi: {}",
    "cli_desc": "pyVideoTrans - chế độ dòng lệnh\nTài liệu: https://pyvideotrans.com/cli",
    "help_task": "Loại tác vụ: stt (giọng nói thành văn bản), tts (lồng tiếng), sts (dịch phụ đề), vtv (dịch video)",
    "help_name": "Đường dẫn tuyệt đối của tệp cần xử lý (đặt trong dấu ngoặc kép nếu có khoảng trắng)",
    "help_list": "Liệt kê tùy chọn: providers (kênh), languages (ngôn ngữ), models (mô hình)",
    "help_output_dir": "Thư mục đầu ra (mặc định: thư mục _video_out cạnh tệp đầu vào)",
    "help_log_level": "Mức log: DEBUG, INFO, WARNING, ERROR (mặc định: WARNING)",
    "help_verbose": "Hiển thị chi tiết (tương đương --log-level INFO)",
    "help_quiet": "Chế độ im lặng, chỉ in lỗi",
    "group_stt": "Tham số STT (chuyển giọng nói thành văn bản)",
    "help_recogn_type": "Số hiệu kênh nhận dạng giọng nói",
    "help_detect_lang": "Ngôn ngữ nói trong âm thanh/video",
    "help_model_name": "Tên mô hình nhận dạng giọng nói\nfaster-whisper(0) và openai-whisper(1) có thể chọn: {}\nKênh khác: xem trong giao diện",
    "help_cuda": "Bật tăng tốc CUDA",
    "help_remove_noise": "Bật khử nhiễu",
    "help_enable_diariz": "Bật phân biệt người nói",
    "help_nums_diariz": "Số lượng người nói",
    "help_rephrase": "Chia lại câu (0=mặc định, 1=dùng LLM)",
    "help_fix_punc": "Khôi phục dấu câu",
    "group_tts": "Tham số TTS (lồng tiếng)",
    "help_tts_type": "Số hiệu kênh lồng tiếng",
    "help_voice_role": "Tên giọng đọc (bắt buộc với TTS)",
    "help_voice_rate": "Tốc độ đọc (vd +20%%, -10%%)",
    "help_volume": "Âm lượng (vd +50%%, -30%%)",
    "help_pitch": "Cao độ (vd +10Hz, -5Hz)",
    "help_voice_autorate": "Tự tăng tốc âm thanh để khớp phụ đề",
    "help_align_sub_audio": "Buộc chỉnh phụ đề để khớp âm thanh",
    "group_trans": "Tham số dịch",
    "help_translate_type": "Số hiệu kênh dịch",
    "help_source_lang": "Mã ngôn ngữ nguồn (STS mặc định auto, VTV bắt buộc)",
    "help_target_lang": "Mã ngôn ngữ đích (bắt buộc)",
    "group_vtv": "Tham số bổ sung cho VTV (dịch video)",
    "help_video_autorate": "Tự làm chậm video để khớp phụ đề",
    "help_is_separate": "Tách giọng nói và âm thanh nền",
    "help_recogn2pass": "Nhận dạng giọng nói lần hai",
    "help_subtitle_type": "Loại phụ đề (0=không, 1=cứng, 2=mềm, 3=cứng song ngữ, 4=mềm song ngữ)",
    "help_cover_hardsub": "Dò và làm mờ phụ đề có sẵn trong video gốc; phụ đề cứng mới được đặt đè lên đúng chỗ đó",
    "help_film_mode": "Lồng tiếng phim: giữ nhạc nền, tự gán giọng nam/nữ cho từng nhân vật, dịch LLM giữ xưng hô nhất quán, giữ tiếng gốc làm track thứ hai",
    "help_film_cast_file": "Lồng tiếng phim: file bảng nhân vật (JSON) của bộ phim, để các tập dùng chung tên và giọng nhân vật",
    "help_film_original_volume": "Lồng tiếng phim: âm lượng giọng gốc giữ lại dưới lồng tiếng, 0-1 (0 là bỏ hẳn; mặc định lấy theo cài đặt, 0.2)",
    "help_clear_cache": "Xóa bộ nhớ đệm sau khi xong (mặc định)",
    "help_no_clear_cache": "Không xóa bộ nhớ đệm",
    "err_missing_task": "Thiếu tham số --task, chọn một trong: stt, tts, sts, vtv\nDùng --help để xem hướng dẫn",
    "err_file_not_found": "Không tìm thấy tệp: {}\nKiểm tra lại đường dẫn, đặt đường dẫn có khoảng trắng trong dấu ngoặc kép",
    "err_tts_role_required": "Chế độ TTS bắt buộc có --voice_role\nDùng --list providers để xem các kênh và giọng đọc",
    "err_sts_target_required": "Bắt buộc có --target_language_code\nDùng --list languages để xem các ngôn ngữ",
    "err_vtv_missing": "Chế độ VTV thiếu tham số bắt buộc: {}",
    "list_providers_header": "\n=== Các kênh khả dụng ===\n\n--- Nhận dạng giọng nói (STT) ---",
    "list_trans_header": "\n--- Dịch ---",
    "list_tts_header": "\n--- Lồng tiếng (TTS) ---",
    "list_languages_header": "\n=== Mã ngôn ngữ khả dụng ===",
    "list_models_header": "\n=== Mô hình faster-whisper khả dụng ===",
}
for _k, _v in _TEXT_DB_VI.items():
    if _k in TEXT_DB:
        TEXT_DB[_k]["vi"] = _v


# ---------------------------------------------------------------------------
# tr() — translation helper
# ---------------------------------------------------------------------------
_lang: str = "en"


def set_lang(lang: str) -> None:
    """Set the global language for CLI output."""
    global _lang
    _lang = lang


def tr(key: str, *args) -> str:
    """Translate a TEXT_DB key to the current language."""
    lang_dict = TEXT_DB.get(key, {})
    text = lang_dict.get(_lang, lang_dict.get("en", key))
    if args:
        return text.format(*args)
    return text



# ---------------------------------------------------------------------------
# --selftest: import every videotrans module (Windows build smoke test)
# ---------------------------------------------------------------------------
_SELFTEST_LIBS = [
    "PySide6.QtWidgets", "torch", "torchaudio", "faster_whisper", "ctranslate2",
    "edge_tts", "av", "soundfile", "pydub", "onnxruntime", "transformers",
    "openai", "requests", "numpy", "zhconv",
]


def _selftest_text_detector() -> list:
    """Run the bundled text detection model ("Cover original subtitles") on a drawn image."""
    name = "hardsub text detector"
    try:
        from videotrans.configure._paths import ROOT_DIR
        from videotrans.util import hardsub_cover as hc
        model = Path(ROOT_DIR) / "models" / "ocr" / hc.MODEL_FILE
        if not model.is_file():
            print(f"text detector: model not bundled ({model}), skipped")
            return []
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (640, 200), (40, 60, 90))
        ImageDraw.Draw(img).text((60, 70), "SELFTEST 12345", fill=(255, 255, 255),
                                 font=ImageFont.load_default(size=48))
        import onnxruntime as ort
        providers = ort.get_available_providers()
        det = hc.TextDetector(model)
        boxes = det.detect(np.asarray(img))
        print(f"text detector: {len(boxes)} box(es) found on the test image; onnxruntime {ort.__version__} "
              f"{providers}, running on {'the GPU' if det.gpu else 'the CPU'}")
        if not boxes:
            return [(name, "no text found on the test image")]
        try:
            import torch
            cuda_build = bool(torch.version.cuda)
        except Exception:
            cuda_build = False
        if cuda_build and "CUDAExecutionProvider" not in providers:
            # the GPU build should run the detector on the card (onnxruntime-gpu)
            return [(name, "GPU build without the CUDA provider of onnxruntime")]
        return []
    except BaseException as e:  # noqa: BLE001
        return [(name, f"{type(e).__name__}: {e}")]


def run_selftest() -> int:
    """Import all videotrans modules and key libraries; print failures.

    Module names listed (one per line) in the file named by the environment
    variable PYVT_SELFTEST_ALLOW may fail without failing the self-test.
    """
    import importlib
    import pkgutil
    import videotrans

    allow = set()
    allow_file = os.environ.get("PYVT_SELFTEST_ALLOW")
    if allow_file and Path(allow_file).is_file():
        allow = {l.strip() for l in Path(allow_file).read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.startswith("#")}

    failures = []
    names = []
    for m in pkgutil.walk_packages(videotrans.__path__, "videotrans.",
                                   onerror=lambda n: failures.append((n, "package walk failed"))):
        names.append(m.name)
    # update_ffmpeg is a script: importing it downloads and replaces ffmpeg
    skip = {"videotrans.task.update_ffmpeg"}
    for name in [n for n in names if n not in skip] + _SELFTEST_LIBS:
        try:
            importlib.import_module(name)
        except BaseException as e:  # noqa: BLE001 - report everything, incl. SystemExit from bad imports
            import traceback
            where = " <- ".join(f"{Path(fs.filename).name}:{fs.lineno}"
                                for fs in reversed(traceback.extract_tb(e.__traceback__)[-4:]))
            failures.append((name, f"{type(e).__name__}: {e} [{where}]"))

    failures.extend(_selftest_text_detector())

    try:
        import torch
        print(f"torch {torch.__version__}, cuda build: {torch.version.cuda}, cuda available: {torch.cuda.is_available()}")
    except BaseException:
        pass
    print(f"selftest: {len(names)} videotrans modules, {len(_SELFTEST_LIBS)} libraries checked")
    hard = [(n, err) for n, err in failures if n not in allow]
    for n, err in failures:
        print(f"{'ALLOWED' if n in allow else 'FAIL'} {n}: {err}")
    if len(names) < 100:
        print(f"FAIL only {len(names)} videotrans modules found; package discovery is broken")
        return 1
    print(f"selftest: {len(hard)} failure(s)")
    return 1 if hard else 0

# ---------------------------------------------------------------------------
# Task execution functions
# ---------------------------------------------------------------------------
def stt_fun(params: dict) -> None:
    """Execute speech-to-text task."""
    from videotrans.task.speech2text import SpeechToText
    from videotrans.task.taskcfg import TaskCfgSTT

    print(f"\n{tr('exec_stt_task')}")
    print(tr('process_file', params.get('name')))
    try:
        trk = SpeechToText(cfg=TaskCfgSTT(**params), out_format='srt')
        trk.prepare()
        trk.recogn()
        trk.diariz()
        trk.task_done()
        print(tr('done'))
    except Exception as e:
        print(tr('failed', str(e)), file=sys.stderr)
        raise


def tts_fun(params: dict) -> None:
    """Execute text-to-speech task."""
    from videotrans.task.dubbing import DubbingSrt
    from videotrans.task.taskcfg import TaskCfgTTS

    print(f"\n{tr('exec_tts_task')}")
    print(tr('process_file', params.get('name')))
    try:
        trk = DubbingSrt(cfg=TaskCfgTTS(**params), out_ext='wav')
        trk.prepare()
        trk.dubbing()
        trk.align()
        trk.task_done()
        print(tr('done'))
    except Exception as e:
        print(tr('failed', str(e)), file=sys.stderr)
        raise


def sts_fun(params: dict) -> None:
    """Execute subtitle translation task."""
    from videotrans.task.translate_srt import TranslateSrt
    from videotrans.task.taskcfg import TaskCfgSTS

    print(f"\n{tr('exec_sts_task')}")
    print(tr('process_file', params.get('name')))
    try:
        trk = TranslateSrt(cfg=TaskCfgSTS(**params), out_format=0)
        trk.prepare()
        trk.trans()
        trk.task_done()
        print(tr('done'))
    except Exception as e:
        print(tr('failed', str(e)), file=sys.stderr)
        raise


def vtv_fun(params: dict) -> None:
    """Execute full video translation task."""
    from videotrans.configure.config import app_cfg
    from videotrans.task.trans_create import TransCreate
    from videotrans.task.taskcfg import TaskCfgVTT

    app_cfg.current_status = 'ing'
    print(f"\n{tr('exec_vtv_task')}")
    print(tr('process_file', params.get('name')))
    try:
        trk = TransCreate(cfg=TaskCfgVTT(**params))
        trk.prepare()
        trk.recogn()
        trk.diariz()
        trk.trans()
        trk.dubbing()
        trk.align()
        trk.recogn2pass()
        trk.assembling()
        trk.task_done()
        print(tr('done'))
    except Exception as e:
        print(tr('failed', str(e)), file=sys.stderr)
        raise


# ---------------------------------------------------------------------------
# List functions
# ---------------------------------------------------------------------------
def list_providers() -> None:
    """Print available providers for all categories."""
    from videotrans import recognition, translator, tts

    print(tr('list_providers_header'))
    for i, name in enumerate(recognition.RECOGN_NAME_LIST):
        print(f"  {i:2d} = {name}")

    print(tr('list_trans_header'))
    for i, name in enumerate(translator.TRANSLASTE_NAME_LIST):
        print(f"  {i:2d} = {name}")

    print(tr('list_tts_header'))
    for i, name in enumerate(tts.TTS_NAME_LIST):
        print(f"  {i:2d} = {name}")


def list_languages() -> None:
    """Print available language codes."""
    from videotrans import translator

    print(tr('list_languages_header'))
    for code, name in translator.LANGNAME_DICT.items():
        print(f"  {code:10s}  {name}")


def list_models() -> None:
    """Print available faster-whisper models."""
    from videotrans.configure.constants import FASTER_MODELS_DICT

    print(tr('list_models_header'))
    for name, repo in FASTER_MODELS_DICT.items():
        print(f"  {name:25s}  {repo}")


# ---------------------------------------------------------------------------
# Argument parser construction
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Build and return the argument parser."""
    parser = argparse.ArgumentParser(
        description=tr("cli_desc"),
        epilog=tr("cli_epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument('--version', action='version', version='%(prog)s 4.03')
    # Hidden: used by the Windows build CI to check the frozen app can import its modules
    parser.add_argument('--selftest', action='store_true', help=argparse.SUPPRESS)

    parser.add_argument('--task', type=str, choices=['stt', 'tts', 'sts', 'vtv'],
                        help=tr("help_task"))
    parser.add_argument('--name', type=str, help=tr("help_name"))

    parser.add_argument('--list', type=str, choices=['providers', 'languages', 'models'],
                        help=tr("help_list"))
    parser.add_argument('--output-dir', type=str, default=None,
                        help=tr("help_output_dir"))
    parser.add_argument('--log-level', type=str, default='WARNING',
                        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
                        help=tr("help_log_level"))
    parser.add_argument('--verbose', '-v', action='store_true', help=tr("help_verbose"))
    parser.add_argument('--quiet', '-q', action='store_true', help=tr("help_quiet"))

    # --- STT ---
    stt_group = parser.add_argument_group(tr("group_stt"))
    stt_group.add_argument('--recogn_type', type=int, default=0, help=tr("help_recogn_type"))
    stt_group.add_argument('--detect_language', type=str, default='auto', help=tr("help_detect_lang"))
    stt_group.add_argument('--model_name', type=str, default='tiny', help=tr("help_model_name", 'tiny, base, small, medium, large-v3'))
    stt_group.add_argument('--cuda', action='store_true', help=tr("help_cuda"))
    stt_group.add_argument('--remove_noise', action='store_true', help=tr("help_remove_noise"))
    stt_group.add_argument('--enable_diariz', action='store_true', help=tr("help_enable_diariz"))
    stt_group.add_argument('--nums_diariz', type=int, default=0, help=tr("help_nums_diariz"))
    stt_group.add_argument('--rephrase', type=int, default=0, help=tr("help_rephrase"))
    stt_group.add_argument('--fix_punc', action='store_true', help=tr("help_fix_punc"))

    # --- TTS ---
    tts_group = parser.add_argument_group(tr("group_tts"))
    tts_group.add_argument('--tts_type', type=int, default=0, help=tr("help_tts_type"))
    tts_group.add_argument('--voice_role', type=str, default=None, help=tr("help_voice_role"))
    tts_group.add_argument('--voice_rate', type=str, default='+0%', help=tr("help_voice_rate"))
    tts_group.add_argument('--volume', type=str, default='+0%', help=tr("help_volume"))
    tts_group.add_argument('--pitch', type=str, default='+0Hz', help=tr("help_pitch"))
    tts_group.add_argument('--voice_autorate', action='store_true', help=tr("help_voice_autorate"))
    tts_group.add_argument('--align_sub_audio', action='store_true', help=tr("help_align_sub_audio"))
    stt_group.add_argument('--tts_model_name', type=str, default=None, help="TTS model")

    # --- Translation ---
    trans_group = parser.add_argument_group(tr("group_trans"))
    trans_group.add_argument('--translate_type', type=int, default=0, help=tr("help_translate_type"))
    trans_group.add_argument('--source_language_code', type=str, default=None, help=tr("help_source_lang"))
    trans_group.add_argument('--target_language_code', type=str, default=None, help=tr("help_target_lang"))

    # --- VTV extra ---
    vtv_group = parser.add_argument_group(tr("group_vtv"))
    vtv_group.add_argument('--video_autorate', action='store_true', help=tr("help_video_autorate"))
    vtv_group.add_argument('--is_separate', action='store_true', help=tr("help_is_separate"))
    vtv_group.add_argument('--recogn2pass', action='store_true', help=tr("help_recogn2pass"))
    vtv_group.add_argument('--subtitle_type', type=int, default=1, help=tr("help_subtitle_type"))
    vtv_group.add_argument('--cover_hardsub', action='store_true', help=tr("help_cover_hardsub"))
    vtv_group.add_argument('--film_mode', action='store_true', help=tr("help_film_mode"))
    vtv_group.add_argument('--film_cast_file', type=str, default='', help=tr("help_film_cast_file"))
    vtv_group.add_argument('--film_original_volume', type=float, default=None, help=tr("help_film_original_volume"))
    vtv_group.add_argument('--clear_cache', action='store_true', default=True, help=tr("help_clear_cache"))
    vtv_group.add_argument('--no-clear-cache', dest='clear_cache', action='store_false', help=tr("help_no_clear_cache"))

    return parser


# ---------------------------------------------------------------------------
# Parameter validation
# ---------------------------------------------------------------------------
def validate_task_params(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Validate required parameters for the given task type."""
    if not args.name:
        parser.error("--name is required")

    if not Path(args.name).exists():
        parser.error(tr("err_file_not_found", args.name))

    if args.task == 'tts' and not args.voice_role:
        parser.error(tr("err_tts_role_required"))

    if args.task == 'sts' and not args.target_language_code:
        parser.error(tr("err_sts_target_required"))

    if args.task == 'vtv':
        missing = []
        if not args.source_language_code:
            missing.append(tr("miss_source_lang"))
        if not args.target_language_code:
            missing.append(tr("miss_target_lang"))
        if missing:
            parser.error(tr("err_vtv_missing", ', '.join(missing)))


# ---------------------------------------------------------------------------
# Common parameter building
# ---------------------------------------------------------------------------
def build_common_params(args: argparse.Namespace, output_dir: Optional[str] = None) -> dict:
    """Build common parameters dict from parsed args."""
    from videotrans.configure.config import ROOT_DIR, TEMP_DIR
    from videotrans.util import tools

    _file_obj = tools.format_video(Path(args.name).absolute().as_posix())
    _nospacebasename = re.sub(r'[\s. #*?!:"]', '-', _file_obj["basename"])
    _cache_folder = f'{TEMP_DIR}/{_file_obj["uuid"]}'

    if output_dir:
        _target_dir = str(Path(output_dir).absolute())
    else:
        _target_dir = f'{ROOT_DIR}/output/{_nospacebasename}'

    _file_obj['target_dir'] = _target_dir

    common_params = {'name': args.name, "cache_folder": _cache_folder}
    common_params.update(asdict(_file_obj))

    Path(_cache_folder).mkdir(parents=True, exist_ok=True)
    Path(_target_dir).mkdir(parents=True, exist_ok=True)

    return common_params


def build_stt_params(args: argparse.Namespace) -> dict:
    """Build STT-specific parameters."""
    return {
        "recogn_type": args.recogn_type,
        "detect_language": args.source_language_code or args.detect_language,
        "model_name": args.model_name,
        "is_cuda": args.cuda if args.cuda and torch.cuda.is_available() else False,
        "remove_noise": args.remove_noise,
        "enable_diariz": args.enable_diariz,
        "nums_diariz": args.nums_diariz,
        "rephrase": args.rephrase,
        "fix_punc": args.fix_punc,
    }


def build_tts_params(args: argparse.Namespace) -> dict:
    """Build TTS-specific parameters."""
    return {
        "tts_type": args.tts_type,
        "voice_role": args.voice_role,
        "voice_rate": args.voice_rate,
        "volume": args.volume,
        "pitch": args.pitch,
        "is_cuda": args.cuda if args.cuda and torch.cuda.is_available() else False,
        "voice_autorate": args.voice_autorate,
        "align_sub_audio": args.align_sub_audio,
        "tts_model_name": args.tts_model_name,
        "target_language_code": args.target_language_code,
    }


def build_sts_params(args: argparse.Namespace) -> dict:
    """Build STS-specific parameters."""
    return {
        "translate_type": args.translate_type,
        "source_language_code": args.source_language_code or "auto",
        "target_language_code": args.target_language_code,
    }


def build_vtv_params(args: argparse.Namespace) -> dict:
    """Build VTV-specific parameters."""
    return {
        "source_language_code": args.source_language_code,
        "target_language_code": args.target_language_code,
        **build_stt_params(args),
        **{k: v for k, v in build_tts_params(args).items()
           if k not in ('target_language_code', 'is_cuda')},
        "is_cuda": args.cuda if args.cuda and torch.cuda.is_available() else False,
        "translate_type": args.translate_type,
        "is_separate": args.is_separate,
        "recogn2pass": args.recogn2pass,
        "subtitle_type": args.subtitle_type,
        "cover_hardsub": args.cover_hardsub,
        "film_mode": args.film_mode,
        "film_cast_file": args.film_cast_file,
        "clear_cache": args.clear_cache,
        **_film_volume(args),
    }


def _film_volume(args: argparse.Namespace) -> dict:
    """--film_original_volume is a setting (cfg.json); it applies to this run only."""
    vol = getattr(args, 'film_original_volume', None)
    if vol is not None:
        from videotrans.configure.config import settings
        settings['film_original_volume'] = max(0.0, min(1.0, float(vol)))
    return {}


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
def setup_logging(log_level: str, verbose: bool = False, quiet: bool = False) -> None:
    """Configure logging level for the application."""
    import logging

    if quiet:
        level = logging.ERROR
    elif verbose:
        level = logging.INFO
    else:
        level = getattr(logging, log_level.upper(), logging.WARNING)

    logging.basicConfig(
        level=level,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%H:%M:%S',
        force=True,
    )


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------
def main() -> int:
    """Main CLI entry point. Returns exit code (0=success, 1=error)."""
    # Redirected/piped output on Windows uses the ANSI code page (cp1252/cp1258), which
    # cannot encode all Vietnamese/Chinese text; always write UTF-8 instead of crashing.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    # Parse language from system before anything else
    from videotrans.configure import config
    config.init_run()
    from videotrans.configure.config import defaulelang, app_cfg

    # Set language for CLI output
    _cli_lang = (defaulelang or 'en').split('_')[0].lower()
    set_lang(_cli_lang if _cli_lang in ('zh', 'en', 'vi') else 'en')

    # Build parser and parse args
    parser = build_parser()
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()

    # Handle --list before other validation
    if args.list:
        if args.list == 'providers':
            list_providers()
        elif args.list == 'languages':
            list_languages()
        elif args.list == 'models':
            list_models()
        return 0

    # Require --task when not using --list
    if not args.task:
        parser.error(tr("err_missing_task"))

    # Setup logging
    setup_logging(args.log_level, verbose=args.verbose, quiet=args.quiet)

    # Validate parameters
    validate_task_params(args, parser)

    # Set runtime flags
    app_cfg.exit_soft = False
    app_cfg.exec_mode = 'cli'

    # Get GPU info
    from videotrans.util.gpus import check_hardware_availability
    check_hardware_availability()

    # Build common params
    common_params = build_common_params(args, output_dir=args.output_dir)

    # Dispatch to task function
    task_map = {
        'stt': lambda: stt_fun({**common_params, **build_stt_params(args)}),
        'tts': lambda: tts_fun({**common_params, **build_tts_params(args)}),
        'sts': lambda: sts_fun({**common_params, **build_sts_params(args)}),
        'vtv': lambda: vtv_fun({**common_params, **build_vtv_params(args)}),
    }

    try:
        task_map[args.task]()
        print(tr('output_dir', common_params.get('target_dir', '')))
        return 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as e:
        print(tr('failed', str(e)), file=sys.stderr)
        return 1
    finally:
        from videotrans.task.clean_life import safe_quit
        safe_quit()


if __name__ == "__main__":
    freeze_support()
    try:
        multiprocessing.set_start_method('spawn', force=True)
    except RuntimeError:
        pass
    sys.exit(main())

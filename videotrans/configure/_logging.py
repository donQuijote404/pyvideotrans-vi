# -*- coding: utf-8 -*-
import datetime
import logging
import sys

from videotrans.configure._paths import ROOT_DIR
from videotrans.configure._redact import RedactFilter


def _set_logs():
    logger = logging.getLogger('VideoTrans')
    logger.setLevel(logging.DEBUG)
    formatter = logging.Formatter('[%(levelname)s] %(message)s')
    _file_handler = logging.FileHandler(f'{ROOT_DIR}/logs/{datetime.datetime.now().strftime("%Y%m%d")}.log',
                                        encoding='utf-8')
    _file_handler.setLevel(logging.DEBUG)
    _file_handler.setFormatter(formatter)
    _file_handler.addFilter(RedactFilter())
    logger.addHandler(_file_handler)

    if sys.stdout is not None:
        _console_handler = logging.StreamHandler(sys.stdout)
        _console_handler.setLevel(logging.WARNING)
        _console_handler.setFormatter(formatter)
        _console_handler.addFilter(RedactFilter())
        logger.addHandler(_console_handler)

    logging.getLogger("transformers").setLevel(logging.DEBUG)
    logging.getLogger("filelock").setLevel(logging.DEBUG)
    logging.getLogger("faster_whisper").setLevel(logging.DEBUG)
    return logger


def _write_with_retry(file_path, content, max_retries=10):
    """Save a config file safely; see _atomic_json. Returns True on success."""
    from videotrans.configure._atomic_json import atomic_write_text
    return atomic_write_text(file_path, content, retries=max_retries) or None


def update_logging_level(new_level_str):
    new_level = getattr(logging, new_level_str.upper(), logging.INFO)
    _logger = logging.getLogger('VideoTrans')
    _logger.setLevel(new_level)
    for handler in _logger.handlers:
        if isinstance(handler, (logging.StreamHandler, logging.FileHandler)):
            handler.setLevel(new_level)

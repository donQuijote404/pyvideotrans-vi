# -*- coding: utf-8 -*-
import json
import os
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QLocale

from videotrans.configure._paths import ROOT_DIR

# Module-level state, set via _init_language()
defaulelang = None
_transobj = None


@lru_cache(maxsize=None)
def _get_langjson_list():
    lang_dir = Path(f'{ROOT_DIR}/videotrans/language')
    _SUPPORT_LANG = {}
    if lang_dir.exists():
        for it in lang_dir.glob('*.json'):
            if it.stat().st_size > 0:
                _SUPPORT_LANG[it.stem] = it.as_posix()
    return _SUPPORT_LANG


def _read_langfile(_langfile):
    if not _langfile or not Path(_langfile).exists():
        return {}
    try:
        return json.loads(Path(_langfile).read_text(encoding='utf-8')) or {}
    except Exception as e:
        Path(f'{ROOT_DIR}/start_error.txt').write_text(f"{e}")
        return {}


def _resolve_lang(lang:str=None):
    """Map 'vi', 'vi-VN', 'vi_vn' ... to an existing locale file name such as 'vi_VN'."""
    if not lang:
        return None
    SUPPORT_LANG = _get_langjson_list()
    if lang in SUPPORT_LANG:
        return lang
    norm = lang.replace('-', '_').lower()
    for name in SUPPORT_LANG:
        if name.lower() == norm:
            return name
    prefix = norm.split('_')[0]
    for name in SUPPORT_LANG:
        if name.lower().split('_')[0] == prefix:
            return name
    return None


@lru_cache()
def _get_transobj(lang:str=None):
    SUPPORT_LANG = _get_langjson_list()
    if not lang:
        return {}
    # Untranslated keys fall back to English instead of showing the raw key
    _tobj = dict(_read_langfile(SUPPORT_LANG.get('en_US'))) if lang != 'en_US' else {}
    _resolved = _resolve_lang(lang)
    if _resolved:
        _tobj.update(_read_langfile(SUPPORT_LANG.get(_resolved)))
    return _tobj

def _init_language(settings):
    global defaulelang, _transobj
    SUPPORT_LANG = _get_langjson_list()

    try:
        _lang = _resolve_lang(os.environ.get('PYVIDEOTRANS_LANG', settings.lang))
        if not _lang or not SUPPORT_LANG.get(_lang) or not Path(SUPPORT_LANG.get(_lang)).exists():
            _lang = _resolve_lang(QLocale.system().name()) or QLocale.system().name()
    except Exception:
        _lang = "en_US"
    os_language=_lang

    if _lang not in SUPPORT_LANG:
        _lang = "en_US"
    if not settings.lang:
        settings.lang = _lang
        settings.save()
    defaulelang = _lang
    _transobj = _get_transobj(defaulelang)
    return defaulelang, _transobj, os_language


def tr(lang_key, *kw):
    global _transobj
    if not _transobj:
        _transobj = _get_transobj(defaulelang)
    if not _transobj:
        return lang_key

    if isinstance(lang_key, list):
        str_list = [t for t in [_transobj.get(it) for it in lang_key] if t]
        return ",".join(str_list)
    lang = _transobj.get(lang_key)
    if not lang:
        return lang_key
    if not kw:
        return lang
    try:
        return lang.format(*kw)
    except IndexError:
        return lang

# -*- coding: utf-8 -*-
"""Fonts for hard subtitles: the bundled ones and the ones the user imports.

They live in videotrans/styles/fonts and are handed to ffmpeg's subtitles
filter (fontsdir), so the result does not depend on the fonts installed on
the computer.  libass finds a font by its family name, which for a static
weight like "Be Vietnam Pro SemiBold" is not what Qt shows ("Be Vietnam Pro"),
so names are looked up in the font files themselves.
"""
import shutil
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from videotrans.configure.config import ROOT_DIR, logger

FONTS_DIR = Path(ROOT_DIR) / 'videotrans' / 'styles' / 'fonts'
FONT_EXTS = ('.ttf', '.otf')

# name table ids
FAMILY, SUBFAMILY, FULL_NAME, TYPO_FAMILY, TYPO_SUBFAMILY = 1, 2, 4, 16, 17


def font_names(path) -> Dict[int, str]:
    """Names from the 'name' table of a TrueType/OpenType file (English when there is a choice)."""
    try:
        data = Path(path).read_bytes()
        if data[:4] == b'ttcf':  # collections are not supported
            return {}
        num = struct.unpack('>H', data[4:6])[0]
        for i in range(num):
            tag, _, off, _length = struct.unpack('>4sIII', data[12 + 16 * i:28 + 16 * i])
            if tag == b'name':
                break
        else:
            return {}
        _fmt, count, str_off = struct.unpack('>HHH', data[off:off + 6])
        names, rank = {}, {}
        for j in range(count):
            pid, eid, lid, nid, ln, o = struct.unpack('>6H', data[off + 6 + 12 * j:off + 18 + 12 * j])
            raw = data[off + str_off + o:off + str_off + o + ln]
            if pid == 3:
                text, score = raw.decode('utf-16-be', 'ignore'), 3 if lid == 0x409 else 2
            elif pid == 0:
                text, score = raw.decode('utf-16-be', 'ignore'), 1
            elif pid == 1 and eid == 0:
                text, score = raw.decode('mac_roman', 'ignore'), 0
            else:
                continue
            text = text.strip('\x00 ').strip()
            if text and score > rank.get(nid, -1):
                names[nid], rank[nid] = text, score
        return names
    except (OSError, struct.error, IndexError) as e:
        logger.warning(f'[fonts] cannot read names of {path}: {e}')
        return {}


def list_fonts(folder: Optional[Path] = None) -> List[Tuple[Path, Dict[int, str]]]:
    folder = Path(folder or FONTS_DIR)
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in FONT_EXTS:
            names = font_names(p)
            if names.get(FAMILY):
                out.append((p, names))
    return out


def resolve_font_name(name: str, folder: Optional[Path] = None) -> str:
    """The name libass needs for a font of the fonts folder.

    'name' may be the family name, the full name or the typographic family
    (what Qt shows); the answer is the family name of the best matching file,
    or 'name' unchanged when no file there matches (a system font).
    """
    if not name:
        return name
    key = name.strip().lower()
    fonts = list_fonts(folder)
    for nid in (FAMILY, FULL_NAME):
        for _p, names in fonts:
            if names.get(nid, '').lower() == key:
                return names[FAMILY]
    same = [names for _p, names in fonts if names.get(TYPO_FAMILY, '').lower() == key]
    if same:
        def weight(names):
            sub = (names.get(TYPO_SUBFAMILY) or names.get(SUBFAMILY) or '').lower()
            return 0 if sub == 'regular' else 1
        return sorted(same, key=weight)[0][FAMILY]
    return name


def import_font(src, folder: Optional[Path] = None) -> Tuple[Path, str]:
    """Copy a .ttf/.otf file into the fonts folder. Returns (new path, family name)."""
    src = Path(src)
    if src.suffix.lower() not in FONT_EXTS:
        raise ValueError(f'not a .ttf/.otf font: {src.name}')
    names = font_names(src)
    if not names.get(FAMILY):
        raise ValueError(f'cannot read the font name of {src.name}')
    folder = Path(folder or FONTS_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / src.name
    if dest.resolve() != src.resolve():
        shutil.copy2(src, dest)
    return dest, names[FAMILY]

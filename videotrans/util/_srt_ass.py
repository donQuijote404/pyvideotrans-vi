# -*- coding: utf-8 -*-
import os, json, re
from pathlib import Path

from videotrans.configure.config import ROOT_DIR, logger
from videotrans.util._srt_parse import get_subtitle_from_srt


from videotrans.util.sub_fonts import FONTS_DIR, FONT_EXTS, resolve_font_name


def bundled_fonts(cmd_dir) -> str:
    """Put the bundled fonts in cmd_dir/fonts for the subtitles filter.

    Returns the value for its fontsdir option, relative to cmd_dir (ffmpeg
    runs there), or '' when there is nothing to add.  Relative and without
    a drive letter, it needs no escaping inside the filter graph.
    """
    try:
        fonts = [p for p in FONTS_DIR.iterdir() if p.suffix.lower() in FONT_EXTS]
        if not fonts or not cmd_dir:
            return ''
        dest = Path(cmd_dir) / 'fonts'
        dest.mkdir(parents=True, exist_ok=True)
        for p in fonts:
            target = dest / p.name
            if not target.exists() or target.stat().st_size != p.stat().st_size:
                target.write_bytes(p.read_bytes())
        return 'fonts'
    except OSError as e:
        logger.warning(f'[subtitles] bundled fonts not copied: {e}')
        return ''


def apply_ass_position(ass_file: str, at_bottom: bool, margin_ratio: float) -> None:
    """Move every style to the bottom or top edge with the given vertical margin.

    margin_ratio is a fraction of the frame height; it is converted to the
    script's PlayResY so it lands in the same place at any video size.
    The horizontal part of each style's alignment is kept.
    """
    try:
        with open(ass_file, 'r', encoding='utf-8-sig') as f:
            lines = f.read().splitlines(keepends=True)
    except OSError as e:
        logger.warning(f"[apply_ass_position] cannot read {ass_file}: {e}")
        return
    play_y = 288  # libass default when the script does not say
    for line in lines:
        m = re.match(r'\s*PlayResY\s*:\s*(\d+)', line)
        if m:
            play_y = int(m.group(1)) or 288
            break
    margin = max(0, round(margin_ratio * play_y))
    fields = []
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith('Format:') and 'Alignment' in s and 'MarginV' in s:
            fields = [x.strip() for x in s[len('Format:'):].split(',')]
        elif s.startswith('Style:') and fields:
            parts = [x.strip() for x in s[len('Style:'):].split(',')]
            if len(parts) == len(fields):
                ia, iv = fields.index('Alignment'), fields.index('MarginV')
                try:
                    col = (int(parts[ia]) - 1) % 3
                except ValueError:
                    col = 1
                parts[ia] = str((1 if at_bottom else 7) + col)
                parts[iv] = str(margin)
                eol = '\r\n' if line.endswith('\r\n') else '\n'
                line = 'Style: ' + ','.join(parts) + eol
        out.append(line)
    with open(ass_file, 'w', encoding='utf-8', newline='') as f:
        f.writelines(out)


def apply_ass_center(ass_file: str, y_ratio: float) -> None:
    """Centre every subtitle on a line at y_ratio of the frame height.

    Each Dialogue gets {\\an5\\pos(x,y)}: the middle of the text block, one
    line or two, sits on that line, horizontally in the middle of the frame.
    Used to put new subtitles in the middle of the covered original ones.
    """
    try:
        with open(ass_file, 'r', encoding='utf-8-sig') as f:
            lines = f.read().splitlines(keepends=True)
    except OSError as e:
        logger.warning(f"[apply_ass_center] cannot read {ass_file}: {e}")
        return
    play_x, play_y = 384, 288  # libass defaults when the script does not say
    for line in lines:
        m = re.match(r'\s*PlayRes([XY])\s*:\s*(\d+)', line)
        if m and int(m.group(2)):
            if m.group(1) == 'X':
                play_x = int(m.group(2))
            else:
                play_y = int(m.group(2))
    tag = f'{{\\an5\\pos({round(play_x / 2)},{round(min(1.0, max(0.0, y_ratio)) * play_y)})}}'
    fields = None
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith('[Events]'):
            fields = None
        elif s.startswith('Format:') and 'Text' in s:
            fields = [x.strip() for x in s[len('Format:'):].split(',')]
        elif s.startswith('Dialogue:') and fields and fields[-1] == 'Text':
            head, sep, _ = line.partition(':')
            parts = line[len(head) + 1:].split(',', len(fields) - 1)
            if len(parts) == len(fields):
                parts[-1] = tag + parts[-1].lstrip()
                line = head + ':' + ','.join(parts)
                if not line.endswith('\n'):
                    line += '\n'
        out.append(line)
    with open(ass_file, 'w', encoding='utf-8', newline='') as f:
        f.writelines(out)


def set_ass_font(srtfile: str, position=None) -> str:
    """
    Convert SRT to ASS with custom styles:
    - Main style (Default) for primary text
    - Bottom style for secondary text after '###' marker
    - Remove '###' markers
    position: optional (at_bottom, margin_ratio) to place the subtitles over
    a covered area, see apply_ass_position; or ('center', y_ratio) to centre
    them on that line, see apply_ass_center.
    """
    ass_file_path = _set_ass_font(srtfile)
    if position and os.path.exists(ass_file_path) and ass_file_path.endswith('.ass'):
        if position[0] == 'center':
            apply_ass_center(ass_file_path, position[1])
        else:
            apply_ass_position(ass_file_path, *position)
    return ass_file_path


def _set_ass_font(srtfile: str) -> str:
    from . import help_ffmpeg
    if not os.path.exists(srtfile) or os.path.getsize(srtfile) == 0:
        return os.path.basename(srtfile)

    srt_str = ""
    for it in get_subtitle_from_srt(srtfile, is_file=True):
        text = re.sub(r'\n|\\n', r'\\N', it['text'].strip())
        if text:
            _time = f'{it["startraw"]} --> {it["endraw"]}'
            _time = re.sub(r'(\d{2}:\d{2}:\d{2}),(\d{2})\d?', r'\1,\g<2>0', _time)
            srt_str += f'{it["line"]}\n{_time}\n{text}\n\n'
    edit_srt = srtfile[:-4] + '-edit.srt'
    with open(edit_srt, 'w', encoding='utf-8') as f:
        f.write(srt_str.strip())
    ass_file_path = f'{srtfile[:-3]}ass'
    help_ffmpeg.runffmpeg(['-y', '-i', edit_srt, ass_file_path])

    JSON_FILE = f'{ROOT_DIR}/videotrans/ass.json'
    if not os.path.exists(JSON_FILE):
        # No style saved by the user: use the app's default style (bundled
        # Vietnamese font, readable outline) instead of ffmpeg's plain Arial.
        from videotrans.configure.constants import DEFAULT_STYLE
        style = dict(DEFAULT_STYLE)
    else:
        try:
            with open(JSON_FILE, 'r', encoding='utf-8-sig') as f:
                style = json.load(f)
        except Exception as e:
            logger.exception(f"[set_ass_font] 错误：无法读取或解析 JSON 文件 {JSON_FILE}: {e}", exc_info=True)
            return ass_file_path
        from videotrans.configure.constants import upgrade_default_style
        style = upgrade_default_style(style)
    # fonts of videotrans/styles/fonts are found by the name inside the file
    style = dict(style)
    for _k in ('Fontname', 'Bottom_Fontname'):
        if style.get(_k):
            style[_k] = resolve_font_name(style[_k])

    default_style = (
        f"Style: {style.get('Name', 'Default')},"
        f"{style.get('Fontname', 'Arial')},"
        f"{style.get('Fontsize', 16)},"
        f"{style.get('PrimaryColour', '&H00FFFFFF&')},"
        f"{style.get('SecondaryColour', '&H00FFFFFF&')},"
        f"{style.get('OutlineColour', '&H00000000&')},"
        f"{style.get('BackColour', '&H00000000&')},"
        f"{style.get('Bold', 0)},"
        f"{style.get('Italic', 0)},"
        f"{style.get('Underline', 0)},"
        f"{style.get('StrikeOut', 0)},"
        f"{style.get('ScaleX', 100)},"
        f"{style.get('ScaleY', 100)},"
        f"{style.get('Spacing', 0)},"
        f"{style.get('Angle', 0)},"
        f"{style.get('BorderStyle', 1)},"
        f"{style.get('Outline', 1)},"
        f"{style.get('Shadow', 0)},"
        f"{style.get('Alignment', 2)},"
        f"{style.get('MarginL', 10)},"
        f"{style.get('MarginR', 10)},"
        f"{style.get('MarginV', 10)},"
        f"{style.get('Encoding', 1)}\n"
    )

    # 双语时底部语言的字体，ass.json 中没有或为空时使用主字体
    bottom_fontname = style.get('Bottom_Fontname') or style.get('Fontname', 'Arial')
    bottom_fontsize = style.get('Bottom_Fontsize', 14)
    bottom_color = style.get('Bottom_PrimaryColour', '&H0000FFFF&')
    bottom_bold = style.get('Bottom_Bold', 0)
    bottom_italic = style.get('Bottom_Italic', 0)
    bottom_secondarycolour = style.get('Bottom_SecondaryColour', '&H00FFFFFF&')
    bottom_outlinecolour = style.get('Bottom_OutlineColour', '&H00000000&')
    bottom_backcolour = style.get('Bottom_BackColour', '&H00000000&')

    bottom_style = (
        f"Style: Bottom,"
        f"{bottom_fontname},"
        f"{bottom_fontsize},"
        f"{bottom_color},"
        f"{bottom_secondarycolour},"
        f"{bottom_outlinecolour},"
        f"{bottom_backcolour},"
        f"{bottom_bold},"
        f"{bottom_italic},"
        f"{style.get('Underline', 0)},"
        f"{style.get('StrikeOut', 0)},"
        f"{style.get('ScaleX', 100)},"
        f"{style.get('ScaleY', 100)},"
        f"{style.get('Spacing', 0)},"
        f"{style.get('Angle', 0)},"
        f"{style.get('BorderStyle', 1)},"
        f"{style.get('Outline', 1)},"
        f"{style.get('Shadow', 0)},"
        f"{style.get('Alignment', 2)},"
        f"{style.get('MarginL', 10)},"
        f"{style.get('MarginR', 10)},"
        f"{style.get('MarginV', 10)},"
        f"{style.get('Encoding', 1)}\n"
    )

    try:
        with open(ass_file_path, 'r', encoding='utf-8-sig') as f:
            content = f.read()
    except Exception as e:
        logger.exception(f"[set_ass_font] 错误：无法读取 ASS 文件: {e}", exc_info=True)
        return ass_file_path

    pattern = r'(^\[V4\+ Styles\]\s*\r?\n' \
              r'Format:[^\r\n]*\r?\n' \
              r'(?:Style:[^\r\n]*\r?\n)*)' \
              r'(?=\[|$)'

    def replacer(match):
        format_line = None
        for line in match.group(0).splitlines():
            if line.strip().startswith("Format:"):
                format_line = line.strip() + "\n"
                break
        if not format_line:
            format_line = "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        return f"[V4+ Styles]\n{format_line}{default_style}{bottom_style}"

    try:
        new_content, _ = re.subn(pattern, replacer, content, flags=re.MULTILINE)
    except Exception as e:
        logger.exception(f"[set_ass_font] 错误：正则替换样式失败: {e}", exc_info=True)
        return ass_file_path

    lines = new_content.splitlines(keepends=True)
    processed_lines = []
    inside_events = False
    dialogue_pattern = re.compile(r'^(Dialogue:.*?,.*?,.*?,.*?,.*?,.*?,.*?,.*?,.*?,)(.*)$')

    for line in lines:
        if line.strip().startswith('[Events]'):
            inside_events = True
        elif line.strip().startswith('[') and inside_events:
            inside_events = False

        if inside_events and line.startswith('Dialogue:'):
            match = dialogue_pattern.match(line.rstrip('\r\n'))
            if match:
                prefix = match.group(1)
                text = match.group(2)
                if '###' in text:
                    parts = text.split('###', 1)
                    left = parts[0]
                    right = parts[1] if len(parts) > 1 else ''
                    new_text = ''
                    if left:
                        new_text += left
                    if right:
                        new_text += f'{{\\rBottom}}{right}{{\\r}}'
                    line = f'{prefix}{new_text}\n'
        processed_lines.append(line)

    try:
        with open(ass_file_path, 'w', encoding='utf-8', newline='') as f:
            f.writelines(processed_lines)
    except Exception as e:
        logger.exception(f"[set_ass_font] 错误：无法写入 ASS 文件: {e}", exc_info=True)

    return ass_file_path

# -*- coding: utf-8 -*-
"""Film mode: shorten dubbed lines that are much longer than the original speech.

Speeding up a line that is far too long makes the voice rush; asking the LLM
for a shorter wording first keeps the speech natural, and the speed-up then
only has to fix what is left.  Only the wording is changed, never the timing.
"""
import re
from typing import Callable, Dict, List, Optional, Sequence

CJK_PREFIXES = ('zh', 'ja', 'ko', 'yue')
_PUNCT = re.compile(r"[\s\.,!?;:'\"()\[\]{}…\-–—~，。！？；：、“”‘’（）《》「」『』·]+")

SYSTEM_PROMPT = """You are the dubbing editor of a film. Each numbered item is one line of dialogue:
SOURCE is what the character says in the original language, CURRENT is the dubbed translation, which is too
long to be spoken in the time the character speaks. Rewrite CURRENT so it has at most MAX words (for Chinese,
Japanese or Korean count characters instead of words).
Rules:
- Write in the same language as CURRENT. Keep the meaning of SOURCE, the tone, and the forms of address
  (pronouns, titles, names) used in CURRENT.
- Use natural spoken words. Drop filler words, repetitions and anything SOURCE does not say; never drop
  names or key information.
- No explanations, quotes or notes.
Reply with exactly one line per item, in the same order, written as: <number>. <rewritten line>"""


def count_units(text: str, lang: str = '') -> int:
    """Words, or characters for Chinese, Japanese and Korean."""
    text = (text or '').strip()
    if str(lang).lower().startswith(CJK_PREFIXES):
        return len(_PUNCT.sub('', text))
    return len([w for w in _PUNCT.sub(' ', text).split() if w])


def find_long_lines(items: Sequence[dict], durations_ms: Sequence[float], ratio: float = 1.25,
                    lang: str = '', min_slot_ms: int = 400, borrow_ms: int = 300) -> List[dict]:
    """Lines whose dub is longer than ratio x the time available.

    items: queue_tts entries (start_time_source/end_time_source in ms, text).
    The time available is the original speech plus up to borrow_ms of the
    silence before the next line.  Each result has the index in items, the
    current text and the word budget that fits the slot at about normal speed.
    """
    starts = [int(it.get('start_time_source', it.get('start_time', 0))) for it in items]
    out = []
    for i, it in enumerate(items):
        dur = float(durations_ms[i] or 0)
        start = starts[i]
        end = int(it.get('end_time_source', it.get('end_time', start)))
        nxt = min([s for s in starts[i + 1:] if s >= end], default=end + borrow_ms)
        slot = (end - start) + max(0, min(borrow_ms, nxt - end))
        units = count_units(it.get('text', ''), lang)
        if dur <= 0 or slot < min_slot_ms or units < 3 or dur <= ratio * slot:
            continue
        # aim at a line that fits at up to 10 % faster than the voice speaks
        budget = max(2, int(units * 1.1 * slot / dur))
        if budget < units:
            out.append({'index': i, 'text': it.get('text', ''), 'max': budget, 'over': round(dur / slot, 2)})
    return out


def build_request(lines: Sequence[dict], sources: Dict[int, str]) -> str:
    parts = []
    for n, ln in enumerate(lines, 1):
        parts.append(f"{n}. MAX {ln['max']}\nSOURCE: {sources.get(ln['index'], '').strip()}\n"
                     f"CURRENT: {ln['text'].strip()}")
    return '\n\n'.join(parts)


def parse_reply(reply: str, count: int) -> Dict[int, str]:
    """{item number (1-based): text} from lines written as "<number>. <text>"."""
    out = {}
    for line in (reply or '').splitlines():
        m = re.match(r'^\s*\**\s*(\d+)\s*[.):\-]\s*\**\s*(.+?)\s*$', line)
        if m and 1 <= int(m.group(1)) <= count:
            text = m.group(2).strip().strip('*').strip().strip('"“”').strip()
            if text and not text.upper().startswith(('MAX ', 'SOURCE:', 'CURRENT:')):
                out.setdefault(int(m.group(1)), text)
    return out


def shorten(ask: Callable[[str, str], str], lines: Sequence[dict], sources: Dict[int, str], lang: str = '',
            chunk: int = 30, stop: Optional[Callable[[], bool]] = None) -> Dict[int, str]:
    """Ask the model for shorter lines; {index in items: new text}.

    A new line is kept only when it really is shorter than the current one.
    """
    result = {}
    for k in range(0, len(lines), chunk):
        if stop and stop():
            break
        part = list(lines[k:k + chunk])
        reply = ask(SYSTEM_PROMPT, build_request(part, sources))
        for n, text in parse_reply(reply, len(part)).items():
            ln = part[n - 1]
            if count_units(text, lang) < count_units(ln['text'], lang):
                result[ln['index']] = text
    return result

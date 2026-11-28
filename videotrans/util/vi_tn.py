"""Vietnamese text normalization for TTS.

Turns numbers, dates, times, money, percentages, units and a few common
abbreviations into spoken Vietnamese, e.g.
    "Ngày 28/11/2026 giá 1.500.000đ, tăng 3,5%"
    -> "Ngày hai mươi tám tháng mười một năm hai nghìn không trăm hai mươi sáu
        giá một triệu năm trăm nghìn đồng, tăng ba phẩy năm phần trăm"

Both Vietnamese (1.000.000 / 3,5) and English (1,000,000 / 3.5) number
formats are accepted: a separator followed by groups of exactly three digits
is read as a thousands separator, anything else as a decimal point.
"""
import re
import unicodedata

_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
_GROUPS = ["", "nghìn", "triệu", "tỷ"]


def _read_triple(n, full):
    """Read 0..999. full=True forces 'không trăm'/'linh' (non-leading group)."""
    h, t, u = n // 100, (n // 10) % 10, n % 10
    words = []
    if h or full:
        words += [_DIGITS[h], "trăm"]
    if t == 0:
        if u and (h or full):
            words.append("linh")
    elif t == 1:
        words.append("mười")
    else:
        words += [_DIGITS[t], "mươi"]
    if u:
        if u == 1 and t >= 2:
            words.append("mốt")
        elif u == 5 and t >= 1:
            words.append("lăm")
        else:
            words.append(_DIGITS[u])
    return words


def number_to_words(n):
    """Read a non-negative integer in Vietnamese."""
    n = int(n)
    if n == 0:
        return "không"
    if n >= 10 ** 9:
        # 1 234 000 000 000 -> "một nghìn hai trăm ba mươi tư tỷ"
        high, low = divmod(n, 10 ** 9)
        words = number_to_words(high) + " tỷ"
        if low:
            words += " " + _read_int_below_billion(low, full=True)
        return words
    return _read_int_below_billion(n, full=False)


def _read_int_below_billion(n, full):
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    words = []
    for i in range(len(groups) - 1, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        leading = (i == len(groups) - 1) and not full
        words += _read_triple(g, full=not leading)
        if _GROUPS[i]:
            words.append(_GROUPS[i])
    return " ".join(words)


def digits_to_words(s):
    return " ".join(_DIGITS[int(c)] for c in s if c.isdigit())


def _decimal_to_words(int_part, frac_part):
    words = number_to_words(int_part or "0") + " phẩy "
    if len(frac_part) <= 2 and not frac_part.startswith("0"):
        words += number_to_words(frac_part)
    else:
        words += digits_to_words(frac_part)
    return words


# number token: 1.000.000 | 1,000,000 | 3,5 | 3.5 | 12
_NUM = r"\d+(?:[.,]\d+)*"


def _parse_number(token):
    """Return spoken form of a number token (see module docstring)."""
    for sep in (".", ","):
        if sep in token:
            parts = token.split(sep)
            other = "," if sep == "." else "."
            if (len(parts) > 1 and 1 <= len(parts[0]) <= 3
                    and all(len(p) == 3 for p in parts[1:])
                    and other not in token):
                return number_to_words("".join(parts))
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+)([.,])(\d+)", token)
    if m and m.group(2) not in m.group(1):
        # 1.234,5 (vi) or 1,234.5 (en)
        return _decimal_to_words(re.sub(r"[.,]", "", m.group(1)), m.group(3))
    m = re.fullmatch(r"(\d+)[.,](\d+)", token)
    if m:
        return _decimal_to_words(m.group(1), m.group(2))
    if re.fullmatch(r"\d+", token):
        # phone numbers, codes, leading zeros: read digit by digit
        if (len(token) > 1 and token.startswith("0")) or len(token) > 15:
            return digits_to_words(token)
        return number_to_words(token)
    return token


_MONTHS = {1: "một", 4: "tư"}


def _month(m):
    return _MONTHS.get(m, number_to_words(m))


def _day(d):
    return number_to_words(d)


_CURRENCY_AFTER = [
    (r"(?:đ|₫|VNĐ|VND|vnđ|vnd|đồng)", "đồng"),
    (r"(?:USD|usd)", "đô la Mỹ"),
    (r"(?:EUR|eur)", "ơ-rô"),
]
_CURRENCY_BEFORE = {"$": "đô la", "€": "ơ-rô", "£": "bảng Anh", "¥": "yên", "₩": "won"}

_SCALE = {"k": "nghìn", "K": "nghìn", "tr": "triệu", "m": "triệu", "M": "triệu",
          "tỷ": "tỷ", "tỉ": "tỷ", "bn": "tỷ", "B": "tỷ", "triệu": "triệu", "nghìn": "nghìn", "ngàn": "nghìn"}

_UNITS = [
    ("km/h", "ki-lô-mét trên giờ"), ("m/s", "mét trên giây"), ("km²", "ki-lô-mét vuông"),
    ("m²", "mét vuông"), ("m2", "mét vuông"), ("m³", "mét khối"), ("m3", "mét khối"),
    ("°C", "độ C"), ("°F", "độ F"), ("km", "ki-lô-mét"), ("cm", "xen-ti-mét"),
    ("mm", "mi-li-mét"), ("kg", "ki-lô-gam"), ("mg", "mi-li-gam"), ("ml", "mi-li-lít"),
    ("GB", "gi-ga-bai"), ("MB", "mê-ga-bai"), ("KB", "ki-lô-bai"), ("TB", "tê-ra-bai"),
    ("GHz", "gi-ga-héc"), ("MHz", "mê-ga-héc"), ("Hz", "héc"), ("kW", "ki-lô-oát"),
    ("W", "oát"), ("V", "vôn"), ("ha", "héc-ta"), ("g", "gam"), ("l", "lít"), ("m", "mét"),
    ("h", "giờ"), ("°", "độ"),
]

_ABBR = [
    (r"\bTP\.\s?HCM\b", "Thành phố Hồ Chí Minh"),
    (r"\bTP\.?\s?Hồ Chí Minh\b", "Thành phố Hồ Chí Minh"),
    (r"\bHN\b", "Hà Nội"),
    (r"\bTP\.", "thành phố"),
    (r"\bv\.v\.?", "vân vân"),
    (r"\bvv\.", "vân vân"),
    (r"\bThS\.", "thạc sĩ"),
    (r"\bTS\.", "tiến sĩ"),
    (r"\bPGS\.", "phó giáo sư"),
    (r"\bGS\.", "giáo sư"),
    (r"\bBS\.", "bác sĩ"),
]


class VietnameseNormalizer:
    def __call__(self, text):
        if not text:
            return text
        text = unicodedata.normalize("NFC", text)
        for pat, rep in _ABBR:
            text = re.sub(pat, rep, text)
        text = self._dates(text)
        text = self._times(text)
        text = re.sub(r"(?<![\w.,\-])(\d{1,4}(?:[.,]\d+)?)\s?[-–]\s?(\d{1,4}(?:[.,]\d+)?)(?![\w\-/])", r"\1 đến \2", text)
        text = re.sub(r"(?<![\w.,])-(?=\d)", "âm ", text)
        text = self._money(text)
        text = self._percent(text)
        text = self._units(text)
        text = self._ordinals(text)
        text = re.sub(_NUM, lambda m: _parse_number(m.group(0)), text)
        text = text.replace("&", " và ")
        return re.sub(r"[ \t]{2,}", " ", text).strip()

    @staticmethod
    def _dates(text):
        def dmy(m):
            prefix, d, mo, y = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
            if not (1 <= d <= 31 and 1 <= mo <= 12):
                return m.group(0)
            out = f"{prefix or 'ngày '}{_day(d)} tháng {_month(mo)}"
            if y:
                out += f" năm {number_to_words(y)}"
            return out
        # 28/11/2026, 28-11-2026, 28.11.2026, 28/11
        text = re.sub(r"(\b[Nn]gày\s+)?\b(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{4}))?\b(?![.,]\d)",
                      lambda m: dmy(m) if (m.group(4) or re.search(r"/", m.group(0))) else m.group(0), text)

        def my(m):
            prefix, mo, y = m.group(1), int(m.group(2)), m.group(3)
            if not 1 <= mo <= 12:
                return m.group(0)
            return f"{prefix or 'tháng '}{_month(mo)} năm {number_to_words(y)}"
        text = re.sub(r"(\b[Tt]háng\s+)?\b(\d{1,2})/(\d{4})\b", my, text)
        text = re.sub(r"\b([Tt]háng)\s+(\d{1,2})\b(?![/\d])",
                      lambda m: f"{m.group(1)} {_month(int(m.group(2)))}" if 1 <= int(m.group(2)) <= 12 else m.group(0), text)
        return text

    @staticmethod
    def _times(text):
        def hm(m):
            h, mi = int(m.group(1)), m.group(2)
            if h > 24:
                return m.group(0)
            out = f"{number_to_words(h)} giờ"
            if mi and int(mi):
                out += f" {number_to_words(int(mi))} phút"
            return out
        text = re.sub(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\b", hm, text)
        text = re.sub(r"\b(\d{1,2})[hH](\d{2})?\b(?!\w)", hm, text)
        return text

    @staticmethod
    def _money(text):
        scale_pat = r"(?:\s?(k|K|tr|m|M|bn|B|tỷ|tỉ|triệu|nghìn|ngàn)\b)?"

        def spoken(num, scale):
            out = _parse_number(num)
            if scale:
                out += " " + _SCALE[scale]
            return out

        for pat, word in _CURRENCY_AFTER:
            text = re.sub(rf"({_NUM}){scale_pat}\s?{pat}(?!\w)",
                          lambda m, w=word: f"{spoken(m.group(1), m.group(2))} {w}", text)
        for sym, word in _CURRENCY_BEFORE.items():
            text = re.sub(rf"{re.escape(sym)}\s?({_NUM}){scale_pat}",
                          lambda m, w=word: f"{spoken(m.group(1), m.group(2))} {w}", text)
        return text

    @staticmethod
    def _percent(text):
        return re.sub(rf"({_NUM})\s?%", lambda m: f"{_parse_number(m.group(1))} phần trăm", text)

    @staticmethod
    def _units(text):
        for unit, word in _UNITS:
            text = re.sub(rf"({_NUM})\s?{re.escape(unit)}(?![\w²³])",
                          lambda m, w=word: f"{_parse_number(m.group(1))} {w}", text)
        return text

    @staticmethod
    def _ordinals(text):
        def ordi(m):
            n = int(m.group(2))
            word = {1: "nhất", 4: "tư"}.get(n, number_to_words(n))
            return f"{m.group(1)} {word}"
        return re.sub(r"\b([Tt]hứ|[Hh]ạng)\s+(\d+)\b", ordi, text)

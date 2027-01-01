from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

from .constants import (
    GLOBAL_RELEASE_WORDS,
    NOISE_TAG_WORDS,
    SERIES_NAME_MAX_CHARS,
    SUPPORTED_EXTENSIONS,
    VOLUME_MARKERS,
    VOLUME_TOKEN,
)

_ROMAN_NUMERAL_PATTERN = r"[IVXLCDMivxlcdm]{1,8}"
# Keep compact numeric releases such as SeriesVol02. Roman numerals need a
# standalone marker and a complete canonical numeral (Book Club is a title).
_LATIN_MARKER = r"(?:vol(?:ume)?|book|v)"
_CANONICAL_ROMAN = r"(?=[IVXLCDM])(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"
_LATIN_VOLUME_PATTERN = (
    rf"(?:(?<![a-z])|(?={_LATIN_MARKER}\.?\s*{VOLUME_TOKEN})){_LATIN_MARKER}\.?\s*"
    rf"({VOLUME_TOKEN}|{_CANONICAL_ROMAN}(?![a-z0-9]))"
)
_DISPLAY_PUNCTUATION_TRANSLATION = str.maketrans(
    {
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "〜": "~",
        "～": "~",
        "﹏": "~",
        "：": ":",
        "，": ",",
        "．": ".",
        "／": "/",
        "＇": "'",
        "｀": "'",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
    }
)
_UNSAFE_TEXT_CONTROLS_PATTERN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f"
    r"\u202a-\u202e\u2066-\u206f\ud800-\udfff]"
)
_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CHINESE_UNITS = {"十": 10, "百": 100, "千": 1000}


def collapse_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_title_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).translate(_DISPLAY_PUNCTUATION_TRANSLATION)
    text = _UNSAFE_TEXT_CONTROLS_PATTERN.sub(" ", text)
    text = text.replace("\u3000", " ")
    return collapse_spaces(text).strip(" \t\r\n\"'「」『』《》")


def normalize_author_name(value: str) -> str:
    text = normalize_title_text(value)
    text = re.sub(
        r"^(?:作者|著者|原作|故事|author|writer|story)\s*[:：]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\s*[\[(（【]\s*(?:著|作者|著者|原作|作|author|writer|story)\s*[\])）】]\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return collapse_spaces(text)


def normalize_author_key(value: str) -> str:
    return re.sub(r"[\W_]+", "", normalize_author_name(value).casefold(), flags=re.UNICODE)


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        clean = collapse_spaces(data)
        if clean:
            self.parts.append(clean)

    def text(self) -> str:
        return collapse_spaces(" ".join(self.parts))


def html_to_text(value: str) -> str:
    parser = TextExtractor()
    try:
        parser.feed(value)
        return parser.text()
    except Exception:  # noqa: BLE001 - 解析器失败时退回到保守的纯文本清理。
        return collapse_spaces(re.sub(r"<[^>]+>", " ", value))


def contains_cjk(value: str) -> bool:
    return any(
        "\u3400" <= char <= "\u9fff" or "\u3040" <= char <= "\u30ff" or "\uac00" <= char <= "\ud7af" for char in value
    )


_CJK_NOISE_TAG_WORDS = tuple(word for word in NOISE_TAG_WORDS if contains_cjk(word))
_COMPOUND_RELEASE_TAGS = {"webnovel", "webrip", "webdl", "raws", "scanned"}

_LIGHT_NOVEL_RELEASE_PATTERN = re.compile(
    r"\b(?:ln|light\s*novel|lightnovel)\b(?=\s*(?:第|vol|volume|book|v|\d|$))",
    re.IGNORECASE,
)
_CJK_RELEASE_ALTERNATIVES = "|".join(
    re.escape(word)
    for word in sorted(
        (word for word in GLOBAL_RELEASE_WORDS if contains_cjk(word)),
        key=lambda item: (-len(item), item.casefold(), item),
    )
)
_CJK_RELEASE_PATTERN = re.compile(
    _CJK_RELEASE_ALTERNATIVES,
    re.IGNORECASE,
)
_LATIN_RELEASE_ALTERNATIVES = "|".join(
    re.escape(word)
    for word in sorted(
        (word for word in GLOBAL_RELEASE_WORDS if not contains_cjk(word)),
        key=lambda item: (-len(item), item.casefold(), item),
    )
)
_LATIN_RELEASE_PATTERN = re.compile(
    rf"\b(?:{_LATIN_RELEASE_ALTERNATIVES})\b",
    re.IGNORECASE,
)


def normalize_for_match(value: str) -> str:
    value = normalize_title_text(value).casefold()
    value = re.sub(r"[\s\-_.,:;~!！?？\"“”‘’'`·・/\\|()[\]{}【】《》（）「」『』]+", "", value)
    return value


def is_noise_tag(value: str, *, position: str) -> bool:
    tag = collapse_spaces(unicodedata.normalize("NFKC", value)).casefold()
    if not tag:
        return True
    if tag in NOISE_TAG_WORDS:
        return True
    if any(word in tag for word in _CJK_NOISE_TAG_WORDS):
        return True
    if any(word in NOISE_TAG_WORDS or word in _COMPOUND_RELEASE_TAGS for word in re.findall(r"[a-z]+", tag)):
        return True
    if re.fullmatch(r"(v|vol|volume|book)?\s*[0-9０-９]{1,3}", tag, re.IGNORECASE):
        return position == "trailing"
    return re.fullmatch(rf"第?\s*{VOLUME_TOKEN}\s*[{VOLUME_MARKERS}].*", tag) is not None


def strip_bracket_noise(value: str) -> str:
    left_brackets = "[【（("
    right_brackets = "]】）)"

    changed = True
    text = value.strip()
    while changed:
        changed = False
        leading = re.match(
            rf"^\s*([{re.escape(left_brackets)}])([^]{re.escape(right_brackets)}]{{1,60}})([{re.escape(right_brackets)}])\s*",
            text,
        )
        if leading and is_noise_tag(leading.group(2), position="leading"):
            text = text[leading.end() :].strip()
            changed = True

        trailing = re.search(
            rf"\s*([{re.escape(left_brackets)}])([^]{re.escape(right_brackets)}]{{1,60}})([{re.escape(right_brackets)}])\s*$",
            text,
        )
        if trailing and is_noise_tag(trailing.group(2), position="trailing"):
            text = text[: trailing.start()].strip()
            changed = True

    return text


def strip_release_words(value: str) -> str:
    text = _LIGHT_NOVEL_RELEASE_PATTERN.sub(" ", value)
    text = _CJK_RELEASE_PATTERN.sub(" ", text)
    text = _LATIN_RELEASE_PATTERN.sub(" ", text)
    return collapse_spaces(text)


def _supported_file_stem(value: str) -> str:
    path = Path(value)
    return path.stem if path.suffix.casefold() in SUPPORTED_EXTENSIONS else path.name


def clean_file_stem(file_name: str) -> str:
    stem = _supported_file_stem(file_name)
    text = normalize_title_text(stem)
    text = text.replace("\u3000", " ").replace("_", " ")
    text = re.sub(r"\bNo\.(?=\d)", "No<<DOT>>", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\w)\.(?=\w)", " ", text)
    text = text.replace("No<<DOT>>", "No.")
    text = strip_bracket_noise(text)
    text = strip_release_words(text)
    return collapse_spaces(text.strip(" -_.~"))


@lru_cache(maxsize=2048)
def extract_book_lookup_query(file_name: str) -> str:
    stem = _supported_file_stem(file_name)
    clean_stem = clean_file_stem(file_name)
    fallback = normalize_title_text(stem).strip(" -_.~")
    return clean_stem or collapse_spaces(fallback)


def weak_file_name_query(file_name: str) -> bool:
    title = extract_book_lookup_query(file_name)
    query = normalize_for_match(title)
    return len(query) <= 3 or query.isdigit() or _is_volume_label(title)


def identity_query_for_path(path: Path, hint: str | None) -> str:
    file_query = extract_book_lookup_query(path.name)
    if not hint or not weak_file_name_query(path.name):
        return file_query
    lines = re.split(r"[\r\n。！？?]", hint)
    candidates = [collapse_spaces(line) for line in lines if 4 <= len(collapse_spaces(line)) <= 80]
    if candidates:
        return candidates[0]
    return hint[:120] or file_query


def normalize_language_code(value: str) -> str | None:
    text = collapse_spaces(unicodedata.normalize("NFKC", value)).casefold().replace("_", "-")
    aliases = {
        "chs": "zh-Hans",
        "cn": "zh-Hans",
        "简中": "zh-Hans",
        "简体": "zh-Hans",
        "简体中文": "zh-Hans",
        "zh-cn": "zh-Hans",
        "zh-hans": "zh-Hans",
        "cht": "zh-Hant",
        "繁中": "zh-Hant",
        "繁体": "zh-Hant",
        "繁體": "zh-Hant",
        "繁体中文": "zh-Hant",
        "繁體中文": "zh-Hant",
        "zh-hk": "zh-Hant",
        "zh-mo": "zh-Hant",
        "zh-tw": "zh-Hant",
        "zh-hant": "zh-Hant",
        "日文": "ja",
        "日语": "ja",
        "日語": "ja",
        "日本語": "ja",
        "jp": "ja",
        "jpn": "ja",
        "ja-jp": "ja",
        "英文": "en",
        "英语": "en",
        "英語": "en",
        "english": "en",
        "eng": "en",
        "en-us": "en",
        "en-gb": "en",
        "韩文": "ko",
        "韓文": "ko",
        "韩语": "ko",
        "韓語": "ko",
        "kr": "ko",
        "kor": "ko",
        "ko-kr": "ko",
    }
    if text in aliases:
        return aliases[text]
    if re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", text):
        return text
    return None


def infer_language(*values: str | None) -> str | None:
    text = " ".join(value for value in values if value)
    normalized = unicodedata.normalize("NFKC", text)
    explicit_patterns = (
        r"(?<![a-z])(?:zh[-_](?:cn|hans)|chs)(?![a-z])",
        r"简体中文|简体|简中",
        r"(?<![a-z])(?:zh[-_](?:tw|hk|mo|hant)|cht)(?![a-z])",
        r"繁體中文|繁体中文|繁體|繁体|繁中",
        r"(?<![a-z])(?:ja[-_]jp|jpn|jp)(?![a-z])|日本語|日语|日語|日文",
        r"(?<![a-z])(?:en[-_](?:us|gb)|eng|english)(?![a-z])|英语|英語|英文",
        r"(?<![a-z])(?:ko[-_]kr|kor|kr)(?![a-z])|韩语|韓語|韩文|韓文",
    )
    for pattern in explicit_patterns:
        match = re.search(pattern, normalized, flags=re.IGNORECASE)
        if match:
            return normalize_language_code(match.group(0))

    kana_count = sum("\u3040" <= char <= "\u30ff" for char in normalized)
    hangul_count = sum("\uac00" <= char <= "\ud7af" for char in normalized)
    han_chars = [char for char in normalized if "\u3400" <= char <= "\u9fff"]
    latin_count = sum(char.isascii() and char.isalpha() for char in normalized)
    if kana_count >= 2 or (kana_count >= 1 and "巻" in normalized):
        return "ja"
    if hangul_count >= 2:
        return "ko"
    if len(han_chars) >= 20:
        traditional_markers = set("體臺灣與為這個來說裡後時點書學國會發現開關")
        simplified_markers = set("体台湾与为这个来说里后时点书学国会发现开关")
        traditional_score = sum(char in traditional_markers for char in han_chars)
        simplified_score = sum(char in simplified_markers for char in han_chars)
        if traditional_score > simplified_score:
            return "zh-Hant"
        if simplified_score > traditional_score:
            return "zh-Hans"
        return "zh"
    if latin_count >= 80 and not han_chars:
        return "en"
    return None


def _parse_chinese_integer(value: str) -> int | None:
    if not value or any(char not in _CHINESE_DIGITS and char not in _CHINESE_UNITS for char in value):
        return None
    if not any(char in _CHINESE_UNITS for char in value):
        digits = "".join(str(_CHINESE_DIGITS[char]) for char in value)
        return int(digits)

    total = 0
    pending = 0
    for char in value:
        if char in _CHINESE_DIGITS:
            pending = _CHINESE_DIGITS[char]
            continue
        unit = _CHINESE_UNITS[char]
        total += (pending or 1) * unit
        pending = 0
    return total + pending


def _roman_integer(value: str) -> int | None:
    text = value.upper()
    if re.fullmatch(_CANONICAL_ROMAN, text) is None:
        return None
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    result = 0
    previous = 0
    for char in reversed(text):
        current = values[char]
        if current < previous:
            result -= current
        else:
            result += current
            previous = current
    return result


def _volume_token_integer(value: str) -> int | None:
    normalized = unicodedata.normalize("NFKC", value).strip()
    if normalized.isdecimal():
        return int(normalized.lstrip("0") or "0")
    chinese = _parse_chinese_integer(normalized)
    if chinese is not None:
        return chinese
    return _roman_integer(normalized)


def _volume_token_patterns() -> tuple[str, ...]:
    explicit_token = rf"(?:{VOLUME_TOKEN}|{_ROMAN_NUMERAL_PATTERN})"
    return (
        rf"(?:第\s*)?({explicit_token})\s*[{VOLUME_MARKERS}]",
        _LATIN_VOLUME_PATTERN,
        rf"[\(（]\s*({explicit_token})\s*[\)）]",
        rf"(?<!No\.)[\s._\-–—~～]+({VOLUME_TOKEN})(?:\s+.+)?$",
    )


def _is_volume_label(title: str) -> bool:
    return any(re.fullmatch(pattern, title, flags=re.IGNORECASE) for pattern in _volume_token_patterns())


def parse_volume_number(value: str) -> int | None:
    path_value = Path(value)
    raw_text = path_value.stem if path_value.suffix.casefold() in SUPPORTED_EXTENSIONS else value
    text = unicodedata.normalize("NFKC", raw_text)
    for pattern in _volume_token_patterns():
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            number = _volume_token_integer(match.group(1))
            if number is not None and number <= 999:
                return number
    return None


def title_has_volume(value: str, volume_number: int | None) -> bool:
    if volume_number is None:
        return False
    text = unicodedata.normalize("NFKC", value)
    return any(
        _volume_token_integer(match.group(1)) == volume_number
        for pattern in _volume_token_patterns()
        for match in re.finditer(pattern, text, flags=re.IGNORECASE)
    )


@lru_cache(maxsize=2048)
def extract_series_guess(file_name: str) -> str:
    stem = _supported_file_stem(file_name)
    text = extract_book_lookup_query(file_name)
    if _is_volume_label(text):
        return text

    volume_patterns = [
        rf"^(?P<title>.+?)[\s._\-–—~～]*(?:(?:第\s*)?(?:{VOLUME_TOKEN}|{_ROMAN_NUMERAL_PATTERN})\s*[{VOLUME_MARKERS}].*)$",
        rf"^(?P<title>.+?)[\s._\-–—~～]*(?:[{VOLUME_MARKERS}]\s*{VOLUME_TOKEN}.*)$",
        rf"^(?P<title>.+?)[\s._\-–—~～]*(?:{_LATIN_VOLUME_PATTERN}.*)$",
        rf"^(?P<title>.+?)[\s._\-–—~～]*[\(（]\s*(?:{VOLUME_TOKEN}|{_ROMAN_NUMERAL_PATTERN})\s*[\)）].*$",
        r"^(?P<title>.+?)[\s._\-–—~～]+(?:[0-9０-９]{1,3})(?:\s+.+)?$",
    ]

    for pattern in volume_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            candidate = collapse_spaces(match.group("title").strip(" -_.~"))
            if candidate:
                text = candidate
                break

    text = strip_bracket_noise(text)
    text = collapse_spaces(text.strip(" -_.~"))
    fallback = normalize_title_text(stem).strip(" -_.~")
    return text or collapse_spaces(fallback) or "未命名系列"


def safe_folder_name(value: str) -> str:
    text = unicodedata.normalize("NFKC", value)
    text = _UNSAFE_TEXT_CONTROLS_PATTERN.sub("_", text)
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    text = re.sub(r"_+", "_", text)
    if not text:
        text = "未命名系列"
    reserved_stem = text.partition(".")[0].casefold()
    if reserved_stem in {
        "con",
        "prn",
        "aux",
        "nul",
        "clock$",
        *(f"com{number}" for number in range(1, 10)),
        *(f"lpt{number}" for number in range(1, 10)),
    }:
        text = f"_{text}"
    return text[:SERIES_NAME_MAX_CHARS].rstrip(" .")


def score_title(query: str, candidate: str) -> float:
    query_keys = _title_match_keys(query)
    candidate_keys = _title_match_keys(candidate)
    if not query_keys or not candidate_keys:
        return 0.0

    best = 0.0
    for query_index, normalized_query in enumerate(query_keys):
        for candidate_index, normalized_candidate in enumerate(candidate_keys):
            if normalized_query == normalized_candidate:
                if query_index == candidate_index == 0:
                    ratio = 1.0
                elif query_index and candidate_index and query_keys[0] != candidate_keys[0]:
                    ratio = 0.86
                else:
                    ratio = 0.94
            else:
                if normalized_query in normalized_candidate or normalized_candidate in normalized_query:
                    containment = min(len(normalized_query), len(normalized_candidate)) / max(
                        len(normalized_query), len(normalized_candidate)
                    )
                    # Geometric mean of coverage on each side; one side matches fully.
                    ratio = min(0.98, containment**0.5)
                else:
                    ratio = SequenceMatcher(None, normalized_query, normalized_candidate).ratio()
                if query_index and candidate_index:
                    ratio = min(ratio, 0.86)
                elif query_index or candidate_index:
                    ratio = min(ratio, 0.94)
            best = max(best, ratio)
    if query_keys[0] != candidate_keys[0] and set(query_keys[1:]).intersection(candidate_keys[1:]):
        best = min(best, 0.86)
    return min(best, 1.0)


def _title_match_keys(value: str) -> tuple[str, ...]:
    text = normalize_title_text(value)
    variants = [text, extract_series_guess(text)]
    series = variants[-1]
    subtitle_variants = (
        re.sub(r"\s+-\s+.+$", "", series),
        re.sub(r"\s*~[^~]+~?\s*$", "", series),
        re.sub(r"\s*[\[(（【][^\])）】]{2,80}[\])）】]\s*$", "", series),
    )
    variants.extend(subtitle_variants)
    result: list[str] = []
    for variant in variants:
        key = normalize_for_match(variant)
        if key and key not in result:
            result.append(key)
    return tuple(result)


def acceptance_threshold(query: str) -> float:
    length = len(normalize_for_match(query))
    if length <= 3:
        return 0.92
    if length <= 6:
        return 0.84
    return 0.74

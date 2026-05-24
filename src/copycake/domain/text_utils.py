"""Text utilities — pure functions."""

import re

# Languages that don't use whitespace as word boundaries.
_CJK_LANGS = {"zh", "ja", "ko"}


def tokenize(text: str, lang: str = "en") -> list[str]:
    """Split text into tokens appropriate for the given language.

    CJK languages: character-level (strip spaces first).
    Others: whitespace split, lowercased.
    """
    if lang in _CJK_LANGS:
        return list(text.lower().replace(" ", ""))
    return text.lower().split()


def word_count(text: str, lang: str = "en") -> int:
    """Count tokens in text for the given language."""
    return len(tokenize(text, lang))


def normalize_whitespace(text: str) -> str:
    """Collapse multiple whitespace into single spaces, strip."""
    return re.sub(r"\s+", " ", text).strip()


def slugify(text: str, max_len: int = 48) -> str:
    """Convert text to a URL-safe slug.

    Lowercases, replaces non-alphanumeric runs with hyphens, trims to max_len.
    """
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:max_len].rstrip("-")


def detect_language(texts: list[str]) -> str:
    """Detect the dominant language from a list of text samples.

    Counts CJK characters vs ASCII word characters. Returns the language
    code ("zh", "en", etc.) of the majority script. Defaults to "en".
    """
    cjk_chars = 0
    ascii_chars = 0
    for text in texts:
        for ch in text:
            cp = ord(ch)
            if (
                0x4E00 <= cp <= 0x9FFF   # CJK Unified Ideographs
                or 0x3040 <= cp <= 0x30FF  # Hiragana / Katakana
                or 0xAC00 <= cp <= 0xD7AF  # Hangul
            ):
                cjk_chars += 1
            elif ch.isascii() and ch.isalpha():
                ascii_chars += 1

    if cjk_chars == 0 and ascii_chars == 0:
        return "en"

    # Heuristic: if CJK chars make up >30% of alphabetic content → CJK
    ratio = cjk_chars / (cjk_chars + ascii_chars)
    if ratio > 0.30:
        # Distinguish zh vs ja by presence of kana
        sample = " ".join(texts[:5])
        has_kana = any(0x3040 <= ord(c) <= 0x30FF for c in sample)
        return "ja" if has_kana else "zh"

    return "en"

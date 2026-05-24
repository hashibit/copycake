"""N-gram utilities — pure functions."""

from .text_utils import tokenize


def eight_grams(text: str, lang: str = "en") -> set[tuple[str, ...]]:
    """Extract all 8-grams from text, tokenised according to language.

    For CJK languages, tokens are characters; for others, whitespace words.
    """
    tokens = tokenize(text, lang)
    if len(tokens) < 8:
        return set()
    return {tuple(tokens[i : i + 8]) for i in range(len(tokens) - 7)}


def ngram_overlap_hits(a: set[tuple[str, ...]], b: set[tuple[str, ...]]) -> int:
    """Count how many 8-grams from set A appear in set B."""
    return len(a & b)

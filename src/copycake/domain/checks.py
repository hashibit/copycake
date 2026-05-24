"""Mechanical checks — pure function, no I/O.

Hard constraints for draft validation. Empty return list = all pass.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import CheckFailure, CheckName
from .ngram import eight_grams, ngram_overlap_hits
from .text_utils import word_count

if TYPE_CHECKING:
    pass

DEFAULT_SURFACE_TELLS: list[str] = [
    "in conclusion",
    "let's dive in",
    "I hope this helps",
    "it's important to note",
    "at the end of the day",
    "in today's fast-paced world",
    "the bottom line",
    "without further ado",
    "in this article we will",
    "as we have seen",
]


def check_input_gate(raw_input: str) -> int | None:
    """B0: return effective character count if < 500, else None."""
    effective = len(raw_input.strip())
    if effective < 500:
        return effective
    return None


def check_candidates(candidates: list) -> bool:
    """B1.5: return True if candidates list is empty (should fail)."""
    return len(candidates) == 0


def mechanical_checks(
    draft: str,
    corpus_grams: set[tuple[str, ...]],
    surface_tells: list[str],
    cleaning_rules_markers: list[str],
    stats: dict,
    lang: str = "en",
) -> list[CheckFailure]:
    """Run all mechanical checks on draft.

    Args:
        draft: the generated markdown text
        corpus_grams: 8-gram set of the full cleaned corpus
        surface_tells: list of AI tell phrases to block
        cleaning_rules_markers: footer/boilerplate markers from A1
        stats: corpus stats dict with ngram_overlap_p95, word_count_p5, word_count_p95

    Returns:
        List of CheckFailure; empty list means all pass.
    """
    failures: list[CheckFailure] = []

    # 1. N-gram overlap
    draft_grams = eight_grams(draft, lang)
    overlap = ngram_overlap_hits(draft_grams, corpus_grams)
    threshold = stats["ngram_overlap_p95"]
    if overlap > threshold:
        failures.append(
            CheckFailure(
                check=CheckName.NGRAM_OVERLAP,
                details={"overlap": overlap, "threshold": threshold},
            )
        )

    # 2. Surface tells
    draft_lower = draft.lower()
    matched_tells = [t for t in surface_tells if t.lower() in draft_lower]
    if matched_tells:
        failures.append(
            CheckFailure(
                check=CheckName.SURFACE_TELLS,
                details={"matched_tells": matched_tells},
            )
        )

    # 3. Footer leakage
    leaked = [m for m in cleaning_rules_markers if m in draft]
    if leaked:
        failures.append(
            CheckFailure(
                check=CheckName.FOOTER_LEAKAGE,
                details={"leaked_markers": leaked},
            )
        )

    # 4. Word count floor
    wc = word_count(draft, lang)
    floor = stats["word_count_p5"]
    if wc < floor:
        failures.append(
            CheckFailure(
                check=CheckName.WORD_COUNT_FLOOR,
                details={"word_count": wc, "floor": floor},
            )
        )

    # 5. Word count ceiling
    ceiling = stats["word_count_p95"]
    if wc > ceiling:
        failures.append(
            CheckFailure(
                check=CheckName.WORD_COUNT_CEILING,
                details={"word_count": wc, "ceiling": ceiling},
            )
        )

    return failures

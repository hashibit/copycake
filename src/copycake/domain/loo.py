"""Corpus statistics — leave-one-out (LOO) 8-gram analysis and word count percentiles.

Pure functions, no I/O.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .ngram import eight_grams, ngram_overlap_hits
from .text_utils import word_count

if TYPE_CHECKING:
    from .models import CorpusArticle


def _percentile(sorted_values: list[int], p: float) -> int:
    """Compute the p-th percentile from a sorted list of integers."""
    if not sorted_values:
        return 0
    k = (len(sorted_values) - 1) * (p / 100.0)
    f = int(k)
    c = f + 1
    if c >= len(sorted_values):
        return sorted_values[f]
    d0 = sorted_values[f] * (c - k)
    d1 = sorted_values[c] * (k - f)
    return int(d0 + d1)


def compute_loo_stats(articles: list[CorpusArticle]) -> dict:
    """Compute leave-one-out 8-gram statistics and word count percentiles.

    For each article A:
      - Compute 8-grams of A
      - Compute union of 8-grams of all other articles
      - Count intersection (LOO hits)

    Returns dict with:
      - loo_hits_raw: list of per-article hit counts
      - ngram_overlap_p95: p95 of LOO hits (threshold for mechanical check)
      - word_count_p5: p5 of cleaned word counts (floor)
      - word_count_p95: p95 of cleaned word counts (ceiling)
    """
    # Pre-compute 8-grams for each article, respecting per-article language
    all_grams = [eight_grams(a.markdown, a.language) for a in articles]
    total_grams: set[tuple[str, ...]] = set()
    for g in all_grams:
        total_grams |= g

    loo_hits: list[int] = []
    for i, article_grams in enumerate(all_grams):
        # Union of all OTHER articles' 8-grams
        others = set()
        for j, g in enumerate(all_grams):
            if j != i:
                others |= g
        hits = ngram_overlap_hits(article_grams, others)
        loo_hits.append(hits)

    sorted_hits = sorted(loo_hits)
    sorted_words = sorted([word_count(a.markdown, a.language) for a in articles])

    return {
        "loo_hits_raw": loo_hits,
        "ngram_overlap_p95": _percentile(sorted_hits, 95),
        "word_count_p5": _percentile(sorted_words, 5),
        "word_count_p95": _percentile(sorted_words, 95),
    }

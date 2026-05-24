"""Tests for domain.loo."""

from copycake.domain.loo import _percentile, compute_loo_stats
from copycake.domain.models import CorpusArticle


def _make_article(text: str, idx: int) -> CorpusArticle:
    return CorpusArticle(
        id=f"ca_{idx}",
        author_id=f"author_{idx}",
        markdown=text,
        language="en",
        word_count=len(text.split()),
    )


def test_percentile_basic():
    assert _percentile([10, 20, 30, 40, 50], 50) == 30
    assert _percentile([10, 20, 30, 40, 50], 0) == 10
    assert _percentile([10, 20, 30, 40, 50], 100) == 50


def test_percentile_empty():
    assert _percentile([], 50) == 0


def test_compute_loo_stats_basic():
    # Create 5 distinct articles
    articles = [
        _make_article(f"article {i} has unique words {' '.join([f'w{i}_{j}' for j in range(200)])}", i)
        for i in range(5)
    ]
    stats = compute_loo_stats(articles)
    assert "loo_hits_raw" in stats
    assert "ngram_overlap_p95" in stats
    assert "word_count_p5" in stats
    assert "word_count_p95" in stats
    assert len(stats["loo_hits_raw"]) == 5
    assert stats["ngram_overlap_p95"] >= 0
    assert stats["word_count_p5"] > 0
    assert stats["word_count_p95"] >= stats["word_count_p5"]


def test_compute_loo_stats_identical_articles():
    # Identical articles should have high LOO hits
    text = " ".join([f"word{i}" for i in range(200)])
    articles = [_make_article(text, i) for i in range(5)]
    stats = compute_loo_stats(articles)
    # All articles share the same 8-grams, so LOO hits should be high
    assert all(h > 0 for h in stats["loo_hits_raw"])

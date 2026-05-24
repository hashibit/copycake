"""Tests for domain.checks."""

from copycake.domain.checks import check_input_gate, mechanical_checks
from copycake.domain.models import CheckName


def test_input_gate_pass():
    assert check_input_gate("x" * 500) is None


def test_input_gate_fail():
    result = check_input_gate("x" * 100)
    assert result == 100


def test_input_gate_whitespace():
    assert check_input_gate("   ") == 0


def test_mechanical_checks_all_pass():
    stats = {
        "ngram_overlap_p95": 100,
        "word_count_p5": 100,
        "word_count_p95": 10000,
    }
    # Build draft with unique words so no ngram overlap
    words = [f"word{i}" for i in range(500)]
    draft = " ".join(words)
    failures = mechanical_checks(draft, set(), [], [], stats)
    assert len(failures) == 0


def test_mechanical_checks_word_count_floor():
    stats = {"ngram_overlap_p95": 100, "word_count_p5": 500, "word_count_p95": 10000}
    draft = "hello " * 100  # 100 words
    failures = mechanical_checks(draft, set(), [], [], stats)
    assert any(f.check == CheckName.WORD_COUNT_FLOOR for f in failures)


def test_mechanical_checks_word_count_ceiling():
    stats = {"ngram_overlap_p95": 100, "word_count_p5": 10, "word_count_p95": 50}
    draft = "hello " * 200  # 200 words
    failures = mechanical_checks(draft, set(), [], [], stats)
    assert any(f.check == CheckName.WORD_COUNT_CEILING for f in failures)


def test_mechanical_checks_surface_tells():
    stats = {"ngram_overlap_p95": 100, "word_count_p5": 10, "word_count_p95": 10000}
    draft = "In conclusion, this article is great."
    failures = mechanical_checks(draft, set(), ["in conclusion"], [], stats)
    assert any(f.check == CheckName.SURFACE_TELLS for f in failures)


def test_mechanical_checks_ngram_overlap():
    stats = {"ngram_overlap_p95": 0, "word_count_p5": 10, "word_count_p95": 10000}
    # Use enough words to form 8-grams
    words = [f"unique{i}" for i in range(100)]
    draft = " ".join(words)
    draft_grams = {("unique0", "unique1", "unique2", "unique3", "unique4", "unique5", "unique6", "unique7")}
    failures = mechanical_checks(draft, draft_grams, [], [], stats)
    assert any(f.check == CheckName.NGRAM_OVERLAP for f in failures)

"""Tests for domain.ngram — eight_grams and ngram_overlap_hits."""

from hypothesis import given
from hypothesis import strategies as st

from copycake.domain.ngram import eight_grams, ngram_overlap_hits


def test_eight_grams_basic():
    text = "one two three four five six seven eight nine ten"
    grams = eight_grams(text)
    assert len(grams) == 3  # [0:8], [1:9], [2:10]
    assert ("one", "two", "three", "four", "five", "six", "seven", "eight") in grams


def test_eight_grams_too_short():
    assert eight_grams("one two three") == set()


def test_eight_grams_exactly_eight():
    text = "a b c d e f g h"
    grams = eight_grams(text)
    assert len(grams) == 1


def test_ngram_overlap_no_overlap():
    a = {("a", "b", "c", "d", "e", "f", "g", "h")}
    b = {("x", "y", "z", "d", "e", "f", "g", "h")}
    assert ngram_overlap_hits(a, b) == 0


def test_ngram_overlap_full_overlap():
    g = ("a", "b", "c", "d", "e", "f", "g", "h")
    a = {g}
    b = {g}
    assert ngram_overlap_hits(a, b) == 1


def test_eight_grams_case_insensitive():
    a = eight_grams("A B C D E F G H I")
    b = eight_grams("a b c d e f g h i")
    assert a == b


@given(st.text(min_size=0, max_size=200))
def test_eight_grams_short_text_returns_empty(text):
    words = text.split()
    if len(words) < 8:
        assert eight_grams(text) == set()


@given(st.text(min_size=1, max_size=2000))
def test_eight_grams_count_is_correct(text):
    words = text.split()
    grams = eight_grams(text)
    expected = max(0, len(words) - 7)
    # len(set) ≤ expected (duplicates reduce set size)
    assert len(grams) <= expected
    if len(words) >= 8:
        # With enough unique text, we should get at least some grams
        assert len(grams) >= 1


def test_ngram_overlap_symmetric():
    a = {("a", "b", "c", "d", "e", "f", "g", "h"), ("x", "y", "z", "d", "e", "f", "g", "h")}
    b = {("a", "b", "c", "d", "e", "f", "g", "h")}
    assert ngram_overlap_hits(a, b) == ngram_overlap_hits(b, a)

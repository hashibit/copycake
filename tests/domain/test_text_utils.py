"""Tests for domain.text_utils."""

from copycake.domain.text_utils import normalize_whitespace, word_count


def test_word_count_empty():
    assert word_count("") == 0


def test_word_count_single():
    assert word_count("hello") == 1


def test_word_count_multiple():
    assert word_count("one two three") == 3


def test_word_count_extra_whitespace():
    assert word_count("  one   two  three  ") == 3


def test_normalize_whitespace():
    assert normalize_whitespace("hello   world\n\tfoo") == "hello world foo"


def test_normalize_whitespace_strip():
    assert normalize_whitespace("  hello  ") == "hello"

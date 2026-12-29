import pytest

from textkit import dedupe, slugify, truncate


def test_dedupe_keeps_first_occurrence_order():
    assert dedupe([3, 1, 3, 2, 1]) == [3, 1, 2]


def test_truncate_long_text():
    assert truncate("abcdefgh", 5) == "ab..."
    assert len(truncate("abcdefgh", 5)) == 5


def test_truncate_boundary():
    assert truncate("abcde", 5) == "abcde"


def test_truncate_limit_validation():
    assert truncate("abcdef", 3) == "..."
    with pytest.raises(ValueError):
        truncate("abcdef", 2)


def test_slugify_basic():
    assert slugify("Hello, World!") == "hello-world"


def test_slugify_regression_142():
    assert slugify("Hello, World!") == "hello-world"

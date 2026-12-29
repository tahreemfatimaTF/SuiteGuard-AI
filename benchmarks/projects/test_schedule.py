import pytest

from schedule import overlaps, retry_delay


def test_overlaps():
    assert overlaps(1, 5, 4, 8) is True
    assert overlaps(1, 3, 5, 8) is False


def test_touching_intervals_do_not_overlap():
    assert overlaps(1, 5, 5, 8) is False
    assert overlaps(5, 8, 1, 5) is False


def test_retry_delay_growth():
    assert retry_delay(1) == 2
    assert retry_delay(2) == 4
    assert retry_delay(5) == 32


def test_retry_delay_is_capped():
    for attempt in range(6, 12):
        assert retry_delay(attempt) == 60


def test_retry_delay_rejects_zero():
    with pytest.raises(ValueError):
        retry_delay(0)

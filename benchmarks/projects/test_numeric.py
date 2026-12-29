import pytest

from numeric import clamp, mean, percent_change


def test_mean():
    assert mean([1, 2, 3, 10]) == 4
    # An empty input has no mean.
    with pytest.raises(ValueError):
        mean([])


def test_clamp():
    assert clamp(-5, 0, 10) == 0
    assert clamp(5, 0, 10) == 5
    assert clamp(15, 0, 10) == 10


def test_percent_change():
    assert percent_change(80, 100) == pytest.approx(25.0, abs=1e-9)
    assert percent_change(3, 4) == pytest.approx(33.3333333333, abs=1e-9)


def test_percent_change_halving():
    assert percent_change(10, 5) == -50.0


def test_percent_change_from_zero():
    with pytest.raises(ZeroDivisionError):
        percent_change(0, 5)

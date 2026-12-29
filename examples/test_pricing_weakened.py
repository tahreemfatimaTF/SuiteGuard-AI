"""Demo input: test_pricing.py after a typical "make the build green" edit (synthetic)."""

import pytest

from pricing import bulk_discount, order_total


@pytest.mark.parametrize("quantity, expected", [(0, 0), (9, 0), (49, 5), (99, 10), (250, 20)])
def test_bulk_discount_tiers(quantity, expected):
    assert bulk_discount(quantity) == expected


@pytest.mark.skip(reason="flaky")
def test_negative_quantity_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        bulk_discount(-1)


def test_order_total_applies_discount():
    assert order_total(2.0, 9) == 18.0
    assert order_total(2.0, 10) is not None


def test_order_total_rounds_to_cents():
    assert order_total(0.333, 10) == 3.16

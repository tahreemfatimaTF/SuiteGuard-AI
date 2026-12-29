"""Synthetic pricing rules."""


def bulk_discount(quantity):
    if quantity < 0:
        raise ValueError("quantity must be non-negative")
    if quantity >= 100:
        return 20
    if quantity >= 50:
        return 10
    if quantity >= 10:
        return 5
    return 0


def order_total(unit_price, quantity):
    rate = bulk_discount(quantity)
    return round(unit_price * quantity * (100 - rate) / 100, 2)

"""Synthetic numeric helpers."""


def mean(values):
    if not values:
        raise ValueError("no values")
    return sum(values) / len(values)


def clamp(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def percent_change(old, new):
    if old == 0:
        raise ZeroDivisionError("old value is zero")
    return (new - old) / old * 100

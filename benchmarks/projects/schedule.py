"""Synthetic scheduling helpers."""


def overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end


def retry_delay(attempt, base=2, cap=60):
    if attempt < 1:
        raise ValueError("attempt starts at 1")
    return min(cap, base * 2 ** (attempt - 1))

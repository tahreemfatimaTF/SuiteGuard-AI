"""Binary classification metrics. "Positive" means "the suite was weakened"."""

from __future__ import annotations

from math import sqrt


def wilson(successes: int, total: int, z: float = 1.96) -> list[float] | None:
    """95% Wilson score interval for a proportion."""
    if total == 0:
        return None
    p = successes / total
    centre = p + z * z / (2 * total)
    margin = z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return [max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)]


def classification(pairs: list[tuple[bool, bool]]) -> dict:
    """Metrics from (actual, predicted) pairs. Undefined ratios are None, not zero."""
    tp = sum(a and p for a, p in pairs)
    fp = sum(p and not a for a, p in pairs)
    fn = sum(a and not p for a, p in pairs)
    tn = sum(not a and not p for a, p in pairs)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        "precision_ci": wilson(tp, tp + fp),
        "recall_ci": wilson(tp, tp + fn),
    }

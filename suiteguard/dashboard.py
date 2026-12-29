"""Render benchmark results as one self-contained HTML file."""

from __future__ import annotations

import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("dashboard.html")


def render(results: dict) -> str:
    # Escaping "<" keeps scenario text from closing the script element.
    data = json.dumps(results).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("__SUITEGUARD_DATA__", data)

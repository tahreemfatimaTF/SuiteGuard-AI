"""Synthetic password policy."""

MIN_LENGTH = 8
MAX_LENGTH = 64
STRONG_LENGTH = 14


def problems(password):
    found = []
    if len(password) < MIN_LENGTH:
        found.append("too short")
    if len(password) > MAX_LENGTH:
        found.append("too long")
    if not any(c.isdigit() for c in password):
        found.append("needs digit")
    if password.lower() == password:
        found.append("needs uppercase")
    return found


def strength(password):
    if problems(password):
        return "weak"
    if len(password) >= STRONG_LENGTH:
        return "strong"
    return "ok"

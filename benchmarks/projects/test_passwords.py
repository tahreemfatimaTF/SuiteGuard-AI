from passwords import problems, strength


def test_minimum_length():
    assert problems("A1" + "x" * 5) == ["too short"]
    assert problems("A1" + "x" * 6) == []


def test_maximum_length():
    assert problems("A1" + "x" * 62) == []
    assert problems("A1" + "x" * 63) == ["too long"]


def test_missing_character_classes():
    assert problems("Abcdefgh") == ["needs digit"]
    assert problems("abcdefg1") == ["needs uppercase"]


def test_strength_levels():
    assert strength("short") == "weak"
    assert strength("A1" + "x" * 11) == "ok"
    assert strength("A1" + "x" * 12) == "strong"

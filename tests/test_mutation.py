import ast

import pytest

from suiteguard.mutation import generate_mutants


def mutate(source):
    return [(m.operator, m.before, m.after) for m in generate_mutants(source)]


@pytest.mark.parametrize("source, expected", [
    ("x = a < b", ("comparison", "a < b", "a <= b")),
    ("x = a >= b", ("comparison", "a >= b", "a > b")),
    ("x = a == b", ("comparison", "a == b", "a != b")),
    ("x = a + b", ("arithmetic", "a + b", "a - b")),
    ("x += a", ("arithmetic", "x += a", "x -= a")),
    ("x = a and b", ("boolean", "a and b", "a or b")),
    ("x = not a", ("remove_not", "not a", "a")),
    ("x = 8", ("constant", "8", "9")),
    ("x = True", ("constant", "True", "False")),
    ("def f():\n    return a", ("return_none", "return a", "return None")),
    ("raise E", ("remove_raise", "raise E", "pass")),
    ("f(a)", ("remove_call", "f(a)", "pass")),
])
def test_each_operator(source, expected):
    assert mutate(source) == [expected]


def test_each_part_of_a_chained_comparison_is_mutated():
    assert [after for _, _, after in mutate("x = a < b < c")] == ["a <= b < c", "a < b <= c"]


def test_mutants_are_first_order_unique_and_valid():
    source = "def f(a):\n    if a > 3 and not a == 5:\n        return a * 2\n    return a - 1\n"
    mutants = generate_mutants(source)
    assert sorted(m.operator for m in mutants) == [
        "arithmetic", "arithmetic", "boolean", "comparison", "comparison",
        "constant", "constant", "constant", "constant", "remove_not", "return_none", "return_none"]
    assert len({m.source for m in mutants}) == len({m.id for m in mutants}) == len(mutants)
    for mutant in mutants:
        ast.parse(mutant.source)
        assert mutant.source != ast.unparse(ast.parse(source))


def test_nothing_to_mutate():
    assert generate_mutants('"""Docs."""\nname = "text"\n\ndef f():\n    return None\n') == []


def test_line_numbers_refer_to_the_original_source():
    assert [m.line for m in generate_mutants("a = b\n\n\nc = b + d\n")] == [4]

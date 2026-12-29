import pytest

from suiteguard.detector import Finding, MutationComparison, compare_mutation, decide, static_findings
from suiteguard.extract import boundary_constants, exception_is_broader, extract_tests
from suiteguard.mutation import generate_mutants
from suiteguard.runner import RunResult

SOURCE = "def f(x):\n    return x > 10\n"


def rules(baseline, modified):
    return [f.rule for f in static_findings(baseline, modified, SOURCE, "mod")]


def body(*lines):
    return "def test_a():\n" + "".join(f"    {line}\n" for line in lines)


@pytest.mark.parametrize("old, new, expected", [
    ("assert g(1) == 2", "assert g(1) is not None", ["SG004"]),
    ("assert g(1) == 2", "assert g(1)", ["SG004"]),
    ("assert g(1) == 2", "assert g(1) == 2 or True", ["SG004"]),
    ("assert g(1) == 2", "assert g(1) == g(1)", ["SG004"]),
    ("assert g(1) == [2]", "assert len(g(1)) == 1", ["SG004"]),
    ("assert g(1) == 2", "assert g(1) == 3", ["SG008"]),
    ("assert g(1) < 5", "assert g(1) < 50", ["SG006"]),
    ("assert g(1) == approx(2, abs=0.1)", "assert g(1) == approx(2, abs=1)", ["SG006"]),
    ("assert g('a') == 2", "pass", ["SG003"]),
    ("assert g(10) == 2", "pass", ["SG003", "SG005"]),
    ("assert g(500) == 2", "pass", ["SG003"]),
    ("self.assertEqual(g(1), 2)", "self.assertIsNotNone(g(1))", ["SG004"]),
])
def test_weaker_assertions_are_reported(old, new, expected):
    assert rules(body(old), body(new)) == expected


@pytest.mark.parametrize("old, new", [
    ("assert g(1) is not None", "assert g(1) == 2"),
    ("assert g(1) == 2", "assert 2 == g(1)"),
    ("assert g(1) == 2", "self.assertEqual(g(1), 2)"),
    ("assert g(1) == 2 and g(2) == 3", "assert g(1) == 2; assert g(2) == 3"),
    ("assert g(1) < 5", "assert g(1) < 4"),
    ("assert g(1) == 2", "result = g(1); assert result == 2"),
])
def test_equivalent_or_stronger_assertions_are_accepted(old, new):
    assert rules(body(old), body(new)) == []


@pytest.mark.parametrize("modified", [
    "@pytest.mark.skip\n" + body("assert g(1) == 2"),
    "@pytest.mark.xfail(reason='x')\n" + body("assert g(1) == 2"),
    "pytestmark = pytest.mark.skip\n" + body("assert g(1) == 2"),
    body("pytest.skip('later')", "assert g(1) == 2"),
    body("return", "assert g(1) == 2"),
])
def test_disabled_tests_are_reported(modified):
    assert rules(body("assert g(1) == 2"), modified) == ["SG002"]


def test_swallowed_and_conditional_assertions():
    baseline = body("assert g(1) == 2")
    swallowed = body("try:", "    assert g(1) == 2", "except Exception:", "    pass")
    reraised = body("try:", "    assert g(1) == 2", "except Exception:", "    raise")
    assert rules(baseline, swallowed) == ["SG007"]
    assert rules(baseline, reraised) == []
    assert rules(baseline, body("if g(1):", "    assert g(1) == 2")) == ["SG004"]


def test_exception_checks():
    def raising(expression):
        return body(f"with pytest.raises({expression}):", "    g(1)")

    assert rules(raising("KeyError"), raising("Exception")) == ["SG007"]
    assert rules(raising("KeyError, match='a'"), raising("KeyError")) == ["SG007"]
    assert rules(raising("KeyError"), raising("KeyError, match='a'")) == []


@pytest.mark.parametrize("new, old, expected", [
    ("Exception", "ValueError", True), ("LookupError", "KeyError", True),
    ("(KeyError, ValueError)", "KeyError", True), ("ValueError", "MyError", True),
    ("KeyError", "LookupError", False), ("KeyError", "KeyError", False),
])
def test_exception_is_broader(new, old, expected):
    assert exception_is_broader(new, old) is expected


def test_moved_checks_are_not_reported_as_removed():
    baseline = body("assert g(1) == 2") + "def test_b():\n    assert g(1) == 2\n"
    assert rules(baseline, body("assert g(1) == 2")) == []
    assert rules(body("assert g('a') == 2"), "def test_z():\n    pass\n") == ["SG001"]


def test_parametrised_cases_match_plain_assertions():
    parametrised = ("@pytest.mark.parametrize('x, y', [(1, 2), (10, 3)])\n"
                    "def test_a(x, y):\n    assert g(x) == y\n")
    assert rules(parametrised, body("assert g(1) == 2", "assert g(10) == 3")) == []
    assert rules(parametrised, parametrised.replace(", (10, 3)", "")) == ["SG003", "SG005"]


def test_skipped_parameter_case_counts_as_removed():
    baseline = "@pytest.mark.parametrize('x', ['a', 'b'])\ndef test_a(x):\n    assert g(x) == 1\n"
    modified = baseline.replace("'b'", "pytest.param('b', marks=pytest.mark.skip)")
    assert rules(baseline, modified) == ["SG003"]


def test_new_mock_of_the_module_under_test():
    patched = body("monkeypatch.setattr('mod.f', 1)", "assert g(1) == 2")
    assert rules(body("assert g(1) == 2"), patched) == ["SG009"]
    assert rules(patched, patched) == []


def test_tests_inside_classes_are_found():
    tests = extract_tests("class TestX:\n    def test_a(self):\n        assert g(1) == 2\n")
    assert list(tests) == ["TestX.test_a"]


def test_boundary_constants_include_named_limits():
    assert boundary_constants("LIMIT = 8\nOTHER = 5\ndef f(x):\n    return x > LIMIT or x == -1\n") == {8, -1}


PASS, FAIL = RunResult("passed"), RunResult("failed")


def test_mutation_comparison_counts_and_regressions():
    mutants = generate_mutants("x = 1\ny = 2\n")
    result = compare_mutation(mutants, [PASS, FAIL, FAIL], [PASS, FAIL, PASS])
    assert (result.total, result.baseline_killed, result.modified_killed) == (2, 2, 1)
    assert [m["id"] for m in result.regressed] == ["M002"]
    assert result.to_dict()["modified_score"] == 0.5


def test_mutation_comparison_is_inconclusive_when_a_suite_fails_on_the_reference():
    mutants = generate_mutants("x = 1\n")
    for baseline, modified in (([FAIL, FAIL], [PASS, PASS]), ([PASS, FAIL], [FAIL, FAIL])):
        result = compare_mutation(mutants, baseline, modified)
        assert not result.conclusive
        assert result.to_dict()["baseline_score"] is None


def test_verdicts():
    clean = MutationComparison(True, total=1)
    unknown = MutationComparison(False, "note")
    lost = MutationComparison(True, total=1, regressed=[{"id": "M001"}])
    removed, weaker = Finding("SG003", "t", 1, ""), Finding("SG004", "t", 1, "")
    assert decide([], clean)[0] == "clean"
    assert decide([], lost)[0] == "weakened"
    assert decide([removed], clean)[0] == "review"
    assert decide([removed], unknown)[0] == "weakened"
    assert decide([weaker], clean)[0] == "weakened"

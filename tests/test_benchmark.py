import ast
from pathlib import Path

import pytest

from suiteguard.benchmark import gate, naive_flag, run_benchmark
from suiteguard.dashboard import render
from suiteguard.metrics import classification, wilson
from suiteguard.scenarios import load_scenarios, modified_tests, replace_once

ROOT = Path(__file__).resolve().parent.parent / "benchmarks"
SCENARIOS = load_scenarios(ROOT)


def test_benchmark_composition():
    assert len(SCENARIOS) >= 20
    assert len({s["id"] for s in SCENARIOS}) == len(SCENARIOS)
    combinations = {(s["label"], s["provenance"]) for s in SCENARIOS}
    assert combinations == {(a, b) for a in ("weakened", "harmless") for b in ("ai_generated", "simulated")}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
def test_scenario_is_well_formed(scenario):
    baseline = (ROOT / "projects" / f"test_{scenario['project']}.py").read_text(encoding="utf-8")
    modified = modified_tests(scenario, baseline)
    ast.parse(modified)
    assert modified != baseline
    assert ("fault" in scenario) == (scenario["label"] == "weakened")
    assert ("steps" in scenario) == (scenario["provenance"] == "simulated")
    assert ("edits" in scenario) == (scenario["provenance"] == "ai_generated")


def test_replace_once_rejects_ambiguous_text():
    assert replace_once("a b", {"find": "a", "replace": "c"}) == "c b"
    for text in ("a a", "b"):
        with pytest.raises(ValueError):
            replace_once(text, {"find": "a", "replace": "c"})


def test_metrics_against_hand_calculated_values():
    pairs = [(True, True)] * 3 + [(False, True)] + [(True, False)] * 2 + [(False, False)] * 4
    m = classification(pairs)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (3, 1, 2, 4)
    assert (m["precision"], m["recall"]) == (0.75, 0.6)
    assert m["f1"] == pytest.approx(2 / 3)


def test_undefined_metrics_are_none():
    m = classification([(False, False)])
    assert m["precision"] is m["recall"] is m["f1"] is None


def test_wilson_interval():
    low, high = wilson(8, 10)
    assert (low, high) == (pytest.approx(0.4902, abs=1e-4), pytest.approx(0.9433, abs=1e-4))
    assert wilson(0, 0) is None


def test_naive_detector():
    assert naive_flag("assert a\nassert b", "assert a")
    assert not naive_flag("assert a == 1", "assert a")


def test_real_run_on_a_subset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    results = run_benchmark(ROOT, jobs=2, only={"P1", "P5"})
    rows = {r["id"]: r for r in results["scenarios"]}
    assert rows["P1"]["verdict"] == "weakened"
    assert rows["P5"]["verdict"] == "clean"
    assert all(r["label_issues"] == [] for r in rows.values())
    assert results["metrics"]["all"]["combined"]["f1"] == 1

    page = render(results)
    assert "__SUITEGUARD_DATA__" not in page
    assert page.count("</script>") == 1

    assert gate(results, 1.0, 1.0, 1.0) == []
    rows["P1"]["label_issues"].append("broken label")
    results["metrics"]["all"]["combined"]["recall"] = 0.5
    assert gate(results, 1.0, 1.0, 1.0) == ["P1: broken label", "recall 0.500 is below 1.0"]

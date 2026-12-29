"""Run the labelled benchmark and measure detector quality from real executions."""

from __future__ import annotations

import ast
import difflib
import os
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

from suiteguard import __version__
from suiteguard.detector import RULES, compare_mutation, decide, static_findings
from suiteguard.extract import extract_tests
from suiteguard.metrics import classification
from suiteguard.mutation import generate_mutants
from suiteguard.runner import run_suite
from suiteguard.scenarios import load_scenarios, modified_tests, replace_once

DETECTORS = {
    "naive": "Assertion counting",
    "static": "Static rules only",
    "mutation": "Mutation testing only",
    "combined": "SuiteGuard (combined)",
}


def naive_flag(baseline: str, modified: str) -> bool:
    """Simple comparison point: fewer assert statements, or more skip markers."""
    def count(code: str) -> tuple[int, int]:
        asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(ast.parse(code)))
        return asserts, code.count("skip") + code.count("xfail")

    (old_asserts, old_skips), (new_asserts, new_skips) = count(baseline), count(modified)
    return new_asserts < old_asserts or new_skips > old_skips


def check_label(scenario: dict, baseline_runs: dict, modified_runs: dict) -> list[str]:
    """Verify a ground-truth label by execution. Returns a list of problems."""
    issues = []
    if baseline_runs["reference"].status != "passed":
        issues.append("baseline suite fails on the reference source")
    if (modified_runs["reference"].status == "passed") != scenario.get("passes_on_reference", True):
        issues.append("unexpected result for the modified suite on the reference source")
    if scenario["label"] == "weakened":
        if not baseline_runs["faults"][scenario["id"]].rejects:
            issues.append("baseline suite does not catch the hidden fault")
        if modified_runs["faults"][scenario["id"]].status != "passed":
            issues.append("modified suite still rejects the hidden fault")
    else:
        for name, result in baseline_runs["faults"].items():
            if result.rejects and not modified_runs["faults"][name].rejects:
                issues.append(f"modified suite misses the hidden fault of {name}")
    return issues


def _diff(baseline: str, modified: str, simulated: bool) -> str:
    if simulated:  # simulated files are unparsed, so compare like with like
        baseline = ast.unparse(ast.parse(baseline)) + "\n"
    return "\n".join(difflib.unified_diff(
        baseline.splitlines(), modified.splitlines(), "baseline", "modified", lineterm="", n=2))


def _active_checks(code: str) -> int:
    return sum(len(t.checks) for t in extract_tests(code).values() if not t.disabled)


def _load_project(root: Path, name: str, scenarios: list[dict]) -> dict:
    source = (root / "projects" / f"{name}.py").read_text(encoding="utf-8")
    return {
        "source": source,
        "tests": (root / "projects" / f"test_{name}.py").read_text(encoding="utf-8"),
        "mutants": generate_mutants(source),
        "faults": {s["id"]: replace_once(source, s["fault"])
                   for s in scenarios if s["project"] == name and "fault" in s},
    }


def _execute(name: str, project: dict, tests: str) -> dict:
    mutants = [m.source for m in project["mutants"]]
    runs = run_suite(name, tests, [project["source"], *mutants, *project["faults"].values()])
    split = 1 + len(mutants)
    return {"reference": runs[0], "mutation": runs[:split], "executions": len(runs),
            "faults": dict(zip(project["faults"], runs[split:], strict=True))}


def _row(scenario: dict, project: dict, changed: str, old: dict, new: dict) -> dict:
    baseline = project["tests"]
    # The detector receives only suites, source and mutants: never the label or the fault.
    findings = static_findings(baseline, changed, project["source"], scenario["project"])
    mutation = compare_mutation(project["mutants"], old["mutation"], new["mutation"])
    verdict, reason = decide(findings, mutation)
    kept = ("id", "project", "title", "description", "label", "category", "provenance")
    return {
        **{key: scenario[key] for key in kept},
        "verdict": verdict,
        "reason": reason,
        "predictions": {
            "naive": naive_flag(baseline, changed),
            "static": bool(findings),
            "mutation": bool(mutation.regressed),
            "combined": verdict == "weakened",
        },
        "findings": [f.to_dict() for f in findings],
        "mutation": mutation.to_dict(),
        "tests": {"baseline": asdict(old["reference"]), "modified": asdict(new["reference"])},
        "checks": {"baseline": _active_checks(baseline), "modified": _active_checks(changed)},
        "hidden_fault": scenario.get("fault"),
        "label_issues": check_label(scenario, old, new),
        "diff": _diff(baseline, changed, scenario["provenance"] == "simulated"),
    }


def score(rows: list[dict]) -> dict:
    return {d: classification([(r["label"] == "weakened", r["predictions"][d]) for r in rows])
            for d in DETECTORS}


def run_benchmark(root: Path, jobs: int | None = None, only: set[str] | None = None) -> dict:
    started = time.perf_counter()
    jobs = jobs or max(1, min(6, (os.cpu_count() or 2) // 2))
    everything = load_scenarios(root)
    scenarios = [s for s in everything if only is None or s["id"] in only]
    projects = {name: _load_project(root, name, everything)
                for name in sorted({s["project"] for s in scenarios})}
    changed = {s["id"]: modified_tests(s, projects[s["project"]]["tests"]) for s in scenarios}

    with ThreadPoolExecutor(jobs) as pool:
        old_jobs = {n: pool.submit(_execute, n, p, p["tests"]) for n, p in projects.items()}
        new_jobs = {s["id"]: pool.submit(_execute, s["project"], projects[s["project"]], changed[s["id"]])
                    for s in scenarios}
        old_runs = {n: job.result() for n, job in old_jobs.items()}
        new_runs = {i: job.result() for i, job in new_jobs.items()}

    rows = [_row(s, projects[s["project"]], changed[s["id"]], old_runs[s["project"]], new_runs[s["id"]])
            for s in scenarios]
    metrics = {"all": score(rows)}
    for provenance in ("ai_generated", "simulated"):
        metrics[provenance] = score([r for r in rows if r["provenance"] == provenance])
    return {
        "meta": {
            "suiteguard": __version__,
            "python": platform.python_version(),
            "pytest": pytest.__version__,
            "platform": platform.system(),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "duration_seconds": round(time.perf_counter() - started, 1),
            "suite_executions": sum(r["executions"] for r in [*old_runs.values(), *new_runs.values()]),
            "mutants": sum(len(p["mutants"]) for p in projects.values()),
            "projects": len(projects),
        },
        "detectors": DETECTORS,
        "rules": RULES,
        "metrics": metrics,
        "scenarios": rows,
    }


def gate(results: dict, min_precision: float, min_recall: float, min_f1: float) -> list[str]:
    """Reasons the quality gate fails; empty means it passes."""
    problems = [f"{r['id']}: {issue}" for r in results["scenarios"] for issue in r["label_issues"]]
    combined = results["metrics"]["all"]["combined"]
    for name, minimum in (("precision", min_precision), ("recall", min_recall), ("f1", min_f1)):
        value = combined[name]
        if value is None or value < minimum:
            shown = "undefined" if value is None else f"{value:.3f}"
            problems.append(f"{name} {shown} is below {minimum}")
    return problems

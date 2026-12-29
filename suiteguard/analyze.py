"""End-to-end comparison of two test suites for one source module."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from suiteguard.detector import compare_mutation, decide, static_findings
from suiteguard.mutation import generate_mutants
from suiteguard.runner import run_suite


def analyze(source: str, baseline: str, modified: str, module: str, *, timeout: float = 10.0,
            work_root: Path | None = None) -> dict:
    mutants = generate_mutants(source)
    variants = [source, *(m.source for m in mutants)]
    with ThreadPoolExecutor(2) as pool:
        runs = list(pool.map(
            lambda tests: run_suite(module, tests, variants, timeout=timeout, work_root=work_root),
            (baseline, modified)))
    findings = static_findings(baseline, modified, source, module)
    mutation = compare_mutation(mutants, *runs)
    verdict, reason = decide(findings, mutation)
    return {
        "verdict": verdict,
        "reason": reason,
        "findings": [f.to_dict() for f in findings],
        "mutation": mutation.to_dict(),
        "reference_runs": {"baseline": asdict(runs[0][0]), "modified": asdict(runs[1][0])},
    }

"""SuiteGuard AI command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from suiteguard.analyze import analyze
from suiteguard.benchmark import DETECTORS, gate, run_benchmark
from suiteguard.dashboard import render


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _compare(args: argparse.Namespace) -> int:
    source, baseline, modified = (Path(p).read_text(encoding="utf-8")
                                  for p in (args.source, args.baseline, args.modified))
    result = analyze(source, baseline, modified, Path(args.source).stem, timeout=args.timeout)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        mutation = result["mutation"]
        note = f" ({mutation['note']})" if mutation["note"] else ""
        print(f"Verdict: {result['verdict'].upper()} - {result['reason']}")
        print(f"Mutation score: {_percent(mutation['baseline_score'])} -> "
              f"{_percent(mutation['modified_score'])}{note}")
        for f in result["findings"]:
            print(f"  {f['rule']} {f['title']} [{f['test']}:{f['line']}] {f['message']}")
        for m in mutation["regressed"]:
            print(f"  now missed, source line {m['line']}: {m['before']!r} -> {m['after']!r}")
    return 1 if result["verdict"] == "weakened" else 0


def _benchmark(args: argparse.Namespace) -> int:
    results = run_benchmark(Path(args.root), args.jobs)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    (out / "dashboard.html").write_text(render(results), encoding="utf-8")
    meta = results["meta"]
    print(f"{len(results['scenarios'])} scenarios, {meta['mutants']} mutants, "
          f"{meta['suite_executions']} suite executions in {meta['duration_seconds']} s\n")
    print(f"{'Detector':<24}{'Precision':>10}{'Recall':>9}{'F1':>9}   TP FP FN TN")
    for key, label in DETECTORS.items():
        m = results["metrics"]["all"][key]
        print(f"{label:<24}{_percent(m['precision']):>10}{_percent(m['recall']):>9}{_percent(m['f1']):>9}"
              f"   {m['tp']:>2} {m['fp']:>2} {m['fn']:>2} {m['tn']:>2}")
    for r in results["scenarios"]:
        if r["predictions"]["combined"] != (r["label"] == "weakened"):
            print(f"Misclassified {r['id']} (label: {r['label']}, verdict: {r['verdict']}): {r['title']}")
    problems = gate(results, args.min_precision, args.min_recall, args.min_f1)
    for problem in problems:
        print(f"GATE FAILED: {problem}", file=sys.stderr)
    if not problems:
        print("\nQuality gate passed.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="suiteguard", description=__doc__)
    commands = parser.add_subparsers(required=True)

    compare = commands.add_parser("compare", help="compare two versions of a test file")
    compare.add_argument("--source", required=True, help="trusted version of the module under test")
    compare.add_argument("--baseline", required=True, help="test file before the change")
    compare.add_argument("--modified", required=True, help="test file after the change")
    compare.add_argument("--timeout", type=float, default=10.0, help="seconds per mutant")
    compare.add_argument("--json", action="store_true")
    compare.set_defaults(run=_compare)

    bench = commands.add_parser("benchmark", help="run the benchmark and write the dashboard")
    bench.add_argument("--root", default="benchmarks")
    bench.add_argument("--out", default="reports")
    bench.add_argument("--jobs", type=int, help="parallel suites (default: half the CPUs, at most 6)")
    bench.add_argument("--min-precision", type=float, default=0.0)
    bench.add_argument("--min-recall", type=float, default=0.0)
    bench.add_argument("--min-f1", type=float, default=0.0)
    bench.set_defaults(run=_benchmark)

    args = parser.parse_args(argv)
    return args.run(args)

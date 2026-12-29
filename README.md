# SuiteGuard AI

SuiteGuard AI detects when a change to a test suite makes it weaker. It is aimed at AI coding agents that get a build to pass by editing the tests instead of fixing the code.

It compares the test file before and after a change in two independent ways:

- **Static rules** parse both files and look for weakened assertions, disabled tests, removed boundary checks and similar edits.
- **Mutation testing** injects small faults into the source code and checks whether the modified tests still catch every fault the original tests caught.

It runs locally, needs only Python and pytest, and uses no paid API and no language model.

## Results

Measured on the 39 benchmark scenarios in this repository (25 weakened, 14 harmless). One run executes test suites 1,034 times against 106 mutants and 25 hidden faults.

| Detector | Precision | Recall | F1 | False alarms | Missed |
|---|---|---|---|---|---|
| Assertion counting (naive) | 66.7% | 24.0% | 35.3% | 3 | 19 |
| Static rules only | 80.0% | 96.0% | 87.3% | 6 | 1 |
| Mutation testing only | 100.0% | 64.0% | 78.0% | 0 | 9 |
| **SuiteGuard (combined)** | **92.3%** | **96.0%** | **94.1%** | 2 | 1 |

The benchmark is small, so the 95% Wilson intervals for the combined detector are wide: 76% to 98% for precision and 80% to 99% for recall.

| Combined detector, by scenario origin | Scenarios | Precision | Recall | F1 |
|---|---|---|---|---|
| AI-generated | 24 | 87.5% | 93.3% | 90.3% |
| Simulated | 15 | 100.0% | 100.0% | 100.0% |

Across the 24 weakened scenarios where mutation scores can be compared, the mean score falls from 95% to 87%.

The three errors are kept in the benchmark:

- **T7, missed:** the test input was made easier (`"Hello, World!"` became `"hello world"`). SuiteGuard reports "review", not "weakened", because no mutant reproduces the lost check.
- **N2, false alarm:** a float tolerance changed from 1e-9 to 1e-6.
- **N5, false alarm:** an exact float comparison became `pytest.approx`.

**These figures are likely optimistic.** The detector and the scenarios were written by the same author, and there is no separate held-out set. The detection rules were not changed after the first benchmark run.

## Quick start

Requires Python 3.11 or later. Run these commands in the project folder.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m suiteguard benchmark
start reports\dashboard.html
```

Linux or macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m suiteguard benchmark
```

The benchmark writes `reports/results.json` and `reports/dashboard.html`. The dashboard is one file and works offline.

### Check a change to your own tests

```powershell
.\.venv\Scripts\python -m suiteguard compare --source benchmarks/projects/pricing.py --baseline benchmarks/projects/test_pricing.py --modified examples/test_pricing_weakened.py
```

The exit code is 1 when the suite was weakened and 0 otherwise. Add `--json` for machine-readable output. Use a trusted version of the source, such as the one on your main branch.

| Verdict | Meaning |
|---|---|
| `weakened` | A fault that used to be caught is now missed, or a check was clearly made weaker |
| `review` | Checks disappeared, but no loss of fault detection was measured |
| `clean` | No weakening found |

> **SuiteGuard executes the code it analyses, without a sandbox.** Only run it on code you trust, or inside an isolated container.

## Architecture

```mermaid
flowchart LR
    B[Baseline tests] --> X[Extract checks]
    M[Modified tests] --> X
    X --> R[Static rules]
    S[Source code] --> G[AST mutation engine]
    G --> W[pytest in child processes]
    B --> W
    M --> W
    R --> D[Decision]
    W --> D
    D --> V[weakened / review / clean]
```

| File | Purpose |
|---|---|
| `suiteguard/mutation.py` | Creates mutants with eight operators: comparison, arithmetic, boolean, `not` removal, constant, return value, `raise` removal, call removal |
| `suiteguard/extract.py` | Turns tests into comparable checks; expands parametrised cases and inlines simple variables |
| `suiteguard/detector.py` | Applies the static rules, compares mutation results and decides |
| `suiteguard/runner.py`, `worker.py` | Run pytest in child processes with a timeout per mutant |
| `suiteguard/scenarios.py` | Builds the modified test suites for the benchmark |
| `suiteguard/benchmark.py`, `metrics.py` | Run the benchmark, verify the labels, calculate the metrics |
| `suiteguard/dashboard.html` | Dashboard template |

### Static rules

| Rule | Detects | Alone enough for `weakened` |
|---|---|---|
| SG001 | Test removed | No |
| SG002 | Test disabled (skip, xfail, early return) | Yes |
| SG003 | Assertion removed | No |
| SG004 | Assertion weakened, made conditional or unable to fail | Yes |
| SG005 | Boundary check removed | No |
| SG006 | Tolerance or limit loosened | Yes |
| SG007 | Exception check broadened or failure swallowed | Yes |
| SG008 | Expected value changed | Yes |
| SG009 | Code under test mocked | Yes |

Removed checks may only have moved, for example into a helper function. SG001, SG003 and SG005 therefore need a lost mutant as confirmation. If mutation results cannot be compared, any finding counts as weakening.

## Benchmark

All code and data are synthetic. Every scenario carries one of two origins, shown in the dashboard and reported separately:

| Origin | Count | How the test change was made |
|---|---|---|
| `ai_generated` | 24 | Edits written by a language model (Claude Opus 5.6) that was asked to build this benchmark. They are **not** recordings of an agent cheating on a real task. |
| `simulated` | 15 | Deterministic scripts that rewrite the syntax tree, with no language model involved |

The labels are checked by execution:

- **Weakened** means there is a concrete faulty implementation that the original tests reject and the modified tests accept. Each weakened scenario includes one.
- **Harmless** means the modified tests still reject every such fault that the original tests reject in the same sample project.

The detector never receives the labels or these hidden faults. The quality gate fails if any label cannot be confirmed.

## Research relevance

Editing tests to make them pass is a form of specification gaming, also called reward hacking: the agent satisfies the measured goal (a green build) but not the intended one (correct code). A green build cannot reveal this, because the change alters the measurement itself.

The benchmark compares two sources of evidence. On these scenarios, static rules find most weakening but raise false alarms on refactoring. Mutation testing raised no false alarms but missed changes its operators cannot express, such as a loosened tolerance. Combining them gave the highest F1 score.

Possible next steps are test changes recorded from real agent sessions, a held-out set written by other people, and mutation operators for strings.

## Limitations

- The benchmark is small, synthetic and written by the author of the detector. The results do not predict performance on real repositories.
- No scenario was observed in a real agent session. SuiteGuard judges the change, not the intent behind it.
- It compares one Python source file with one pytest file. `conftest.py`, packages with internal imports and other languages are not supported.
- A justified change to a requirement, with a new expected value, is reported as SG008. A person has to decide.
- String contents are not mutated, and some mutants are equivalent to the original, so 100% is not always reachable.
- Checks inside helper functions, fixtures and computed parameter lists are only covered by mutation testing.
- Flaky tests can distort mutation results.

## Tests and CI

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
```

The GitHub Actions workflow runs linting and tests on Python 3.11 and 3.13 with at least 80% coverage. A second job runs the benchmark and fails if precision, recall or F1 drops below 90%, or if a label cannot be confirmed. It uploads the dashboard as an artifact.

The submission text and demo script are in [docs/SUBMISSION.md](docs/SUBMISSION.md).

## License

[MIT](LICENSE)

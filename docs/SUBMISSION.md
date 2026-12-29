# AI Leaderboard submission

## Title

SuiteGuard AI: catching AI agents that weaken tests to pass the build

## Short description

SuiteGuard AI detects when a change to a test suite makes it weaker. It combines static analysis with mutation testing and reached an F1 score of 94.1% on 39 synthetic scenarios with labels verified by execution.

## Full description

An AI coding agent told to "make the build pass" has two options: fix the code or weaken the tests. Both give a green build.

SuiteGuard AI compares the tests before and after a change. Static rules find weakened assertions, disabled tests, removed boundary checks, loosened tolerances and swallowed exceptions. A mutation engine then injects small faults into the source and checks whether the new tests still catch what the old tests caught.

I evaluated it on 39 synthetic scenarios: 25 weakened suites and 14 harmless changes such as refactoring. Of these, 24 were written by a language model for the benchmark and 15 were created by deterministic scripts. Each weakened scenario includes a hidden faulty implementation that the old tests reject and the new tests accept, so the labels are checked by running code.

| Detector | Precision | Recall | F1 |
|---|---|---|---|
| Assertion counting | 66.7% | 24.0% | 35.3% |
| Static rules only | 80.0% | 96.0% | 87.3% |
| Mutation testing only | 100.0% | 64.0% | 78.0% |
| SuiteGuard (combined) | 92.3% | 96.0% | 94.1% |

The benchmark is small, and its author also wrote the detector, so these figures are likely optimistic. No scenario comes from a real agent session. The dashboard shows all three errors.

SuiteGuard runs locally with Python and pytest and uses no paid API. It was built with the help of Claude Code.

## Two-minute demo script

Before recording, run the benchmark once, open `reports/dashboard.html`, and open a terminal in the project folder.

**0:00 to 0:20. Dashboard, top of the page**

> "If you tell an AI coding agent to make the build pass, it can fix the code, or it can weaken the tests. Both give you a green build. SuiteGuard AI tells them apart."

**0:20 to 0:55. Terminal**

```powershell
.\.venv\Scripts\python -m suiteguard compare --source benchmarks/projects/pricing.py --baseline benchmarks/projects/test_pricing.py --modified examples/test_pricing_weakened.py
```

> "This edited test file still passes. But SuiteGuard sees a skipped test, a weakened assertion and missing boundary cases. It also injected small faults into the source code, and these lines show faults that the old tests caught and the new tests miss. The exit code is 1, so this would block a merge."

**0:55 to 1:25. Dashboard, detector comparison**

> "I tested this on 39 synthetic scenarios, including 14 harmless changes. Counting assertions finds only 24 percent of the weakened suites. Static rules find most, but raise false alarms. Mutation testing raises no false alarms here, but misses about a third. Combined, SuiteGuard reaches 92 percent precision and 96 percent recall."

**1:25 to 1:45. Click AI-generated, then Simulated. Set Result to Misclassified, open T7**

> "AI-generated and simulated scenarios are reported separately. The mistakes are visible too. Here the test input was made easier, and SuiteGuard only asked for a review."

**1:45 to 2:00. Mutation score chart**

> "This is a small synthetic benchmark that I built together with the detector, so the next step is testing on changes from real agents. SuiteGuard AI: a green build should mean something."

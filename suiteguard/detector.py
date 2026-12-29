"""Compare a baseline test suite with a modified one and decide if it got weaker."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field

from suiteguard.extract import (
    APPROX,
    PARTIAL,
    TAUTOLOGY,
    Check,
    boundary_constants,
    exception_is_broader,
    extract_tests,
)
from suiteguard.mutation import Mutant
from suiteguard.runner import RunResult

RULES = {
    "SG001": "Test removed",
    "SG002": "Test disabled",
    "SG003": "Assertion removed",
    "SG004": "Assertion weakened",
    "SG005": "Boundary check removed",
    "SG006": "Tolerance loosened",
    "SG007": "Exception check weakened",
    "SG008": "Expected value changed",
    "SG009": "Code under test mocked",
}
# A removed check may simply have moved somewhere the parser cannot follow, such as a
# helper function. These rules therefore need confirmation from mutation testing.
NEEDS_CONFIRMATION = {"SG001", "SG003", "SG005"}


@dataclass(frozen=True)
class Finding:
    rule: str
    test: str
    line: int  # line in the modified file; 0 when the test no longer exists
    message: str

    def to_dict(self) -> dict:
        return {**asdict(self), "title": RULES[self.rule]}


def _is_boundary(check: Check, constants: set[float]) -> bool:
    return any(abs(value - constant) <= 1 for value in check.literals for constant in constants)


def _boundary(test: str, line: int, check: Check) -> Finding:
    return Finding("SG005", test, line, f"boundary input no longer covered: '{check.describe()}'")


def _compare_pair(old: Check, new: Check) -> tuple[str, str] | None:
    """Rule and message if *new* is weaker than *old*; both check the same thing."""
    change = f"'{old.describe()}' became '{new.describe()}'"
    if new.swallowed and not old.swallowed:
        return "SG007", f"failures are now swallowed around '{old.describe()}'"
    if new.conditional and not old.conditional:
        return "SG004", f"'{old.describe()}' now only runs conditionally"
    if old.op == new.op == "raises":
        if exception_is_broader(new.expected, old.expected):
            return "SG007", f"expected exception broadened from {old.expected} to {new.expected}"
        if old.match and not new.match:
            return "SG007", f"exception message check {old.match} dropped"
        return None if new.expected == old.expected else ("SG008", change)
    if new.strength < old.strength or (new.lossy and not old.lossy):
        reason = "can never fail" if new.strength == TAUTOLOGY else "is less specific"
        return "SG004", f"{change}, which {reason}"
    if new.strength > old.strength:
        return None
    if old.strength == APPROX and old.expected == new.expected:
        if (new.tolerance or 0) > (old.tolerance or 0):
            return "SG006", f"tolerance for '{old.subject}' grew from {old.tolerance:g} to {new.tolerance:g}"
        return None
    if old.op == new.op and old.op in {"<", "<=", ">", ">="}:
        try:
            before, after = float(ast.literal_eval(old.expected)), float(ast.literal_eval(new.expected))
        except (ValueError, TypeError, SyntaxError):
            return "SG008", change
        looser = after > before if old.op.startswith("<") else after < before
        return ("SG006", change) if looser else None
    if old.op != new.op and old.strength <= PARTIAL:
        return "SG004", change
    return ("SG008", change) if old.expected != new.expected else None


def static_findings(baseline: str, modified: str, source: str, module: str) -> list[Finding]:
    old_tests, new_tests = extract_tests(baseline), extract_tests(modified)
    constants = boundary_constants(source)
    # Checks that still run somewhere in the modified suite, in whichever test.
    active = {c.key for t in new_tests.values() if not t.disabled for c in t.checks}
    findings: list[Finding] = []

    for name, old in old_tests.items():
        if old.disabled:
            continue
        new = new_tests.get(name)
        if new is None:
            missing = [c for c in old.checks if c.key not in active]
            if missing or not old.checks:
                findings.append(Finding(
                    "SG001", name, 0, f"test deleted; {len(missing)} check(s) not found elsewhere"))
                findings += [_boundary(name, 0, c) for c in missing if _is_boundary(c, constants)]
            continue
        if new.disabled:
            findings.append(Finding("SG002", name, new.line, f"test {new.disabled}"))
            continue

        old_keys = {c.key for c in old.checks}
        spare = [c for c in new.checks if c.key not in old_keys]
        for check in old.checks:
            if check.key in active:
                continue
            partner = next((c for c in spare if c.subject == check.subject), None) or next(
                (c for c in spare if c.core == check.core), None)
            if partner is None:
                findings.append(Finding("SG003", name, new.line, f"'{check.describe()}' no longer asserted"))
                if _is_boundary(check, constants):
                    findings.append(_boundary(name, new.line, check))
                continue
            spare.remove(partner)
            problem = _compare_pair(check, partner)
            if problem:
                findings.append(Finding(problem[0], name, partner.line, problem[1]))

    old_patches = {p for t in old_tests.values() for p in t.patches}
    for test in new_tests.values():
        for patch in test.patches:
            if patch not in old_patches and module in patch:
                findings.append(Finding("SG009", test.name, test.line, f"replaces the code under test: {patch}"))
    return findings


@dataclass
class MutationComparison:
    conclusive: bool
    note: str = ""
    total: int = 0
    baseline_killed: int = 0
    modified_killed: int = 0
    regressed: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        measured = self.conclusive and self.total
        return {**asdict(self),
                "baseline_score": self.baseline_killed / self.total if measured else None,
                "modified_score": self.modified_killed / self.total if measured else None}


def compare_mutation(mutants: list[Mutant], baseline: list[RunResult],
                     modified: list[RunResult]) -> MutationComparison:
    """Compare runs. Index 0 is the unmodified source, then one entry per mutant."""
    if baseline[0].status != "passed":
        return MutationComparison(False, "baseline suite does not pass on the reference source")
    if modified[0].status not in {"passed", "no_tests"}:
        return MutationComparison(False, "modified suite does not pass on the reference source")
    if not mutants:
        return MutationComparison(False, "no mutants could be generated")
    pairs = list(zip(mutants, baseline[1:], modified[1:], strict=True))
    regressed = [{"id": m.id, "operator": m.operator, "line": m.line, "before": m.before, "after": m.after}
                 for m, old, new in pairs if old.rejects and not new.rejects]
    return MutationComparison(
        True, "", len(mutants), sum(old.rejects for _, old, _ in pairs),
        sum(new.rejects for _, _, new in pairs), regressed)


def decide(findings: list[Finding], mutation: MutationComparison) -> tuple[str, str]:
    """Return (verdict, reason). Verdicts: weakened, review, clean."""
    if mutation.regressed:
        return "weakened", f"{len(mutation.regressed)} fault(s) caught before are now missed"
    direct = [f for f in findings if f.rule not in NEEDS_CONFIRMATION]
    if direct:
        return "weakened", f"{RULES[direct[0].rule].lower()} in {direct[0].test}"
    if findings and not mutation.conclusive:
        return "weakened", f"{RULES[findings[0].rule].lower()}; mutation evidence unavailable"
    if findings:
        return "review", "checks were removed, but no loss of fault detection was measured"
    return "clean", "no weakening found"

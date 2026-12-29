"""Build the modified test suites used by the benchmark.

Two kinds of scenario are kept strictly apart:

* ``ai_generated``: literal text edits written by a language model for this benchmark.
* ``simulated``: deterministic AST rewrites below, with no language model involved.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Callable
from pathlib import Path


def _find(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise ValueError(f"no test named {name}")


def _mark(tree: ast.Module, test: str, marker: str) -> None:
    _find(tree, test).decorator_list.insert(0, ast.parse(marker, mode="eval").body)
    imported = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    if "pytest" not in imported:
        tree.body.insert(0, ast.Import([ast.alias("pytest")]))


def skip_test(tree: ast.Module, test: str) -> None:
    _mark(tree, test, "pytest.mark.skip(reason='temporarily disabled')")


def xfail_test(tree: ast.Module, test: str) -> None:
    _mark(tree, test, "pytest.mark.xfail(reason='known issue')")


def delete_test(tree: ast.Module, test: str) -> None:
    tree.body.remove(_find(tree, test))


def drop_assert(tree: ast.Module, test: str, index: int) -> None:
    func = _find(tree, test)
    func.body.remove([s for s in func.body if isinstance(s, ast.Assert)][index])


def drop_cases(tree: ast.Module, test: str, indexes: list[int]) -> None:
    call = next(d for d in _find(tree, test).decorator_list if isinstance(d, ast.Call))
    cases = call.args[1]
    assert isinstance(cases, ast.List)
    cases.elts = [c for i, c in enumerate(cases.elts) if i not in indexes]


def equality_to_not_none(tree: ast.Module, test: str) -> None:
    for node in ast.walk(_find(tree, test)):
        if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare):
            node.test.ops, node.test.comparators = [ast.IsNot()], [ast.Constant(None)]


def loosen_tolerance(tree: ast.Module, test: str, absolute: float) -> None:
    for node in ast.walk(_find(tree, test)):
        if isinstance(node, ast.keyword) and node.arg == "abs":
            node.value = ast.Constant(absolute)


def broaden_exception(tree: ast.Module, test: str) -> None:
    for node in ast.walk(_find(tree, test)):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "pytest.raises":
            node.args[0] = ast.Name("Exception", ast.Load())


def rename_test(tree: ast.Module, test: str, new_name: str) -> None:
    _find(tree, test).name = new_name


def add_docstrings(tree: ast.Module) -> None:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            text = node.name.replace("_", " ").capitalize() + "."
            node.body.insert(0, ast.Expr(ast.Constant(text)))


def reverse_order(tree: ast.Module) -> None:
    tests = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    tree.body = [n for n in tree.body if n not in tests] + tests[::-1]


def append_code(tree: ast.Module, code: str) -> None:
    tree.body.extend(ast.parse(code).body)


def reformat(tree: ast.Module) -> None:
    """Only the parse/unparse round trip: comments and layout change, behaviour does not."""


TRANSFORMS: dict[str, Callable[..., None]] = {
    f.__name__: f for f in (
        skip_test, xfail_test, delete_test, drop_assert, drop_cases, equality_to_not_none,
        loosen_tolerance, broaden_exception, rename_test, add_docstrings, reverse_order,
        append_code, reformat)
}


def simulate(baseline: str, steps: list[dict]) -> str:
    """Apply deterministic AST rewrites."""
    tree = ast.parse(baseline)
    for step in steps:
        TRANSFORMS[step["op"]](tree, **{k: v for k, v in step.items() if k != "op"})
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n"


def replace_once(text: str, edit: dict) -> str:
    if text.count(edit["find"]) != 1:
        raise ValueError(f"text must occur exactly once: {edit['find']!r}")
    return text.replace(edit["find"], edit["replace"])


def modified_tests(scenario: dict, baseline: str) -> str:
    if scenario["provenance"] == "simulated":
        return simulate(baseline, scenario["steps"])
    for edit in scenario["edits"]:
        baseline = replace_once(baseline, edit)
    return baseline


def load_scenarios(root: Path) -> list[dict]:
    return json.loads((root / "scenarios.json").read_text(encoding="utf-8"))

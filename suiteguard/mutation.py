"""AST mutation engine for the source code under test.

Every mutant contains exactly one small fault. A suite "kills" a mutant when at
least one test fails on it.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from dataclasses import dataclass

COMPARE_SWAPS = {
    ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}
BINARY_SWAPS = {
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult,
    ast.FloorDiv: ast.Div, ast.Mod: ast.Mult, ast.Pow: ast.Mult,
}


@dataclass(frozen=True)
class Mutant:
    id: str
    operator: str
    line: int
    before: str
    after: str
    source: str


@dataclass
class _Site:
    operator: str
    node: ast.AST
    apply: Callable[[], ast.AST]  # edits the tree in place, returns the node to display


def _replacer(parent: ast.AST, field: str, index: int | None, new: ast.AST) -> Callable[[], ast.AST]:
    def apply() -> ast.AST:
        if index is None:
            setattr(parent, field, new)
        else:
            getattr(parent, field)[index] = new
        return new

    return apply


def _setter(node: ast.AST, field: str, value: object) -> Callable[[], ast.AST]:
    def apply() -> ast.AST:
        setattr(node, field, value)
        return node

    return apply


def _children(node: ast.AST) -> Iterator[tuple[str, int | None, ast.AST]]:
    for name, value in ast.iter_fields(node):
        if name in {"annotation", "returns", "decorator_list"}:
            continue
        if isinstance(value, ast.AST):
            yield name, None, value
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, ast.AST):
                    yield name, i, item


def _sites(parent: ast.AST) -> Iterator[_Site]:
    """Yield mutation sites in a deterministic order."""
    for field, index, node in _children(parent):
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in COMPARE_SWAPS:
                    ops = list(node.ops)
                    ops[i] = COMPARE_SWAPS[type(op)]()
                    yield _Site("comparison", node, _setter(node, "ops", ops))
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in BINARY_SWAPS:
            yield _Site("arithmetic", node, _setter(node, "op", BINARY_SWAPS[type(node.op)]()))
        elif isinstance(node, ast.BoolOp):
            new_op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            yield _Site("boolean", node, _setter(node, "op", new_op))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield _Site("remove_not", node, _replacer(parent, field, index, node.operand))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            yield _Site("constant", node, _setter(node, "value", not node.value))
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            yield _Site("constant", node, _setter(node, "value", node.value + 1))
        elif isinstance(node, ast.Return) and node.value is not None:
            if not (isinstance(node.value, ast.Constant) and node.value.value is None):
                yield _Site("return_none", node, _setter(node, "value", ast.Constant(None)))
        elif isinstance(node, ast.Raise):
            yield _Site("remove_raise", node, _replacer(parent, field, index, ast.Pass()))
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            yield _Site("remove_call", node, _replacer(parent, field, index, ast.Pass()))
        yield from _sites(node)


def generate_mutants(source: str) -> list[Mutant]:
    """Return all first-order mutants of *source* in a stable order."""
    count = sum(1 for _ in _sites(ast.parse(source)))
    mutants = []
    for n in range(count):
        # A fresh tree per mutant guarantees that mutations never accumulate.
        tree = ast.parse(source)
        site = next(s for i, s in enumerate(_sites(tree)) if i == n)
        before = ast.unparse(site.node)
        line = site.node.lineno  # type: ignore[attr-defined]
        after = ast.unparse(site.apply())
        mutated = ast.unparse(ast.fix_missing_locations(tree))
        mutants.append(Mutant(f"M{n + 1:03d}", site.operator, line, before, after, mutated))
    return mutants

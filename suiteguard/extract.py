"""Turn a test file into a list of normalised checks that can be compared.

Parametrised cases are expanded into concrete checks and single-assignment locals
are inlined, so common refactorings produce the same normalised checks.
"""

from __future__ import annotations

import ast
import builtins
import copy
import itertools
from dataclasses import dataclass, field, replace

TAUTOLOGY, VAGUE, PARTIAL, APPROX, EXACT = range(5)
LOSSY_WRAPPERS = {"len", "bool", "sorted", "set", "type", "str", "any", "all"}
SWALLOWING = {"Exception", "BaseException", "AssertionError"}
DISABLING_MARKS = {"skip", "skipif", "xfail", "skipIf", "skipUnless", "expectedFailure"}
MIRROR = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}
OPS = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
       ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in"}
UNITTEST_OPS = {"assertEqual": "==", "assertNotEqual": "!=", "assertIs": "is", "assertIn": "in",
                "assertGreater": ">", "assertGreaterEqual": ">=", "assertLess": "<",
                "assertLessEqual": "<=", "assertIsNot": "is not", "assertNotIn": "not in"}


@dataclass(frozen=True)
class Check:
    subject: str
    op: str
    expected: str
    strength: int
    line: int
    core: str  # subject without information-losing wrappers such as len()
    lossy: bool = False
    tolerance: float | None = None
    match: str | None = None
    conditional: bool = False
    swallowed: bool = False
    literals: tuple[float, ...] = ()

    @property
    def key(self) -> tuple:
        return (self.subject, self.op, self.expected, self.tolerance, self.match,
                self.conditional, self.swallowed)

    def describe(self) -> str:
        if self.op == "raises":
            return f"raises {self.expected}: {self.subject}"
        return f"{self.subject} {self.op} {self.expected}".strip()


@dataclass
class TestCase:
    name: str
    line: int
    checks: list[Check] = field(default_factory=list)
    disabled: str | None = None
    patches: list[str] = field(default_factory=list)
    __test__ = False  # keep pytest from collecting this class


class _Inline(ast.NodeTransformer):
    def __init__(self, env: dict[str, ast.expr]) -> None:
        self.env = env

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if isinstance(node.ctx, ast.Load) and node.id in self.env:
            return copy.deepcopy(self.env[node.id])
        return node


def _inline(node: ast.AST, env: dict[str, ast.expr]) -> ast.AST:
    return _Inline(env).visit(copy.deepcopy(node))


def number(node: ast.AST) -> float | None:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = number(node.operand)
        return None if value is None else -value
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    return None


def numeric_literals(node: ast.AST) -> tuple[float, ...]:
    value = number(node)
    if value is not None:
        return (value,)
    return tuple(v for child in ast.iter_child_nodes(node) for v in numeric_literals(child))


def _name(node: ast.AST) -> str:
    """Last component of a dotted name or call target."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _core(node: ast.expr) -> tuple[str, bool]:
    lossy = False
    while isinstance(node, ast.Call) and _name(node) in LOSSY_WRAPPERS and len(node.args) == 1:
        node, lossy = node.args[0], True
    return ast.unparse(node), lossy


def _approx(node: ast.expr) -> tuple[ast.expr, float] | None:
    """Expected value and absolute tolerance of a pytest.approx(...) call."""
    if not (isinstance(node, ast.Call) and _name(node) == "approx" and node.args):
        return None
    given = {k.arg: number(k.value) for k in node.keywords}
    value = abs(number(node.args[0]) or 0.0)
    absolute, relative = given.get("abs"), given.get("rel")
    if absolute is not None and relative is None:
        return node.args[0], absolute
    return node.args[0], max((relative or 1e-6) * value, absolute or 1e-12)


def _make(subject: ast.expr, op: str, expected: ast.expr | None, strength: int, line: int,
          tolerance: float | None = None) -> Check:
    core, lossy = _core(subject)
    return Check(ast.unparse(subject), op, ast.unparse(expected) if expected else "", strength,
                 line, core, lossy, tolerance, literals=numeric_literals(subject))


def _compare(left: ast.expr, op: str, right: ast.expr, line: int) -> Check:
    if isinstance(left, ast.Constant) or _approx(left):
        left, right, op = right, left, MIRROR.get(op, op)
    if ast.unparse(left) == ast.unparse(right):
        return _make(left, op, right, TAUTOLOGY, line)
    approx = _approx(right)
    if op == "==" and approx:
        return _make(left, op, approx[0], APPROX, line, approx[1])
    if op in {"==", "is"}:
        return _make(left, op, right, EXACT, line)
    if op in {"!=", "is not"}:
        return _make(left, op, right, VAGUE, line)
    return _make(left, op, right, PARTIAL, line)


def _from_expression(node: ast.expr, line: int) -> list[Check]:
    if isinstance(node, ast.BoolOp):
        parts = [c for value in node.values for c in _from_expression(value, line)]
        if isinstance(node.op, ast.And):
            return parts
        always_true = any(c.strength == TAUTOLOGY for c in parts)
        return [replace(parts[0], op="or", expected=ast.unparse(node), tolerance=None,
                        strength=TAUTOLOGY if always_true else VAGUE)]
    if isinstance(node, ast.Compare):
        if len(node.ops) == 1:
            return [_compare(node.left, OPS[type(node.ops[0])], node.comparators[0], line)]
        return [_make(node.comparators[0], "in range", node, PARTIAL, line)]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return [_make(node.operand, "is falsy", None, PARTIAL, line)]
    if isinstance(node, ast.Constant):
        return [_make(node, "is truthy", None, TAUTOLOGY if node.value else EXACT, line)]
    if isinstance(node, ast.Call) and _name(node) == "isinstance" and len(node.args) == 2:
        return [_make(node.args[0], "isinstance", node.args[1], VAGUE, line)]
    return [_make(node, "is truthy", None, PARTIAL, line)]


def _from_unittest(call: ast.Call, line: int) -> list[Check]:
    name, args = _name(call), call.args
    if name in UNITTEST_OPS and len(args) >= 2:
        return [_compare(args[0], UNITTEST_OPS[name], args[1], line)]
    if name == "assertTrue" and args:
        return _from_expression(args[0], line)
    if name == "assertFalse" and args:
        return [_make(args[0], "is falsy", None, PARTIAL, line)]
    if name == "assertIsNone" and args:
        return [_make(args[0], "is", ast.Constant(None), EXACT, line)]
    if name == "assertIsNotNone" and args:
        return [_make(args[0], "is not", ast.Constant(None), VAGUE, line)]
    if name == "assertIsInstance" and len(args) >= 2:
        return [_make(args[0], "isinstance", args[1], VAGUE, line)]
    if name == "assertAlmostEqual" and len(args) >= 2:
        places = next((number(k.value) for k in call.keywords if k.arg == "places"), 7)
        return [_make(args[0], "==", args[1], APPROX, line, 0.5 * 10 ** -(places or 0))]
    return []


def _swallows(node: ast.Try) -> bool:
    """True if a handler hides assertion failures without re-raising."""
    for handler in node.handlers:
        if handler.type is None:
            names = {"BaseException"}
        elif isinstance(handler.type, ast.Tuple):
            names = {_name(e) for e in handler.type.elts}
        else:
            names = {_name(handler.type)}
        reraises = any(isinstance(n, ast.Raise) or (isinstance(n, ast.Call) and _name(n) == "fail")
                       for stmt in handler.body for n in ast.walk(stmt))
        if names & SWALLOWING and not reraises:
            return True
    return False


class _Body:
    """Collect checks from one test body for one set of parameter values."""

    def __init__(self, func: ast.FunctionDef | ast.AsyncFunctionDef, env: dict[str, ast.expr]):
        self.checks: list[Check] = []
        self.disabled: str | None = None
        stores: dict[str, int] = {}
        for node in ast.walk(func):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                stores[node.id] = stores.get(node.id, 0) + 1
        self.once = {name for name, count in stores.items() if count == 1}
        self.env = dict(env)
        self.walk(func.body, conditional=False, swallowed=False)

    def add(self, checks: list[Check], conditional: bool, swallowed: bool) -> None:
        for check in checks:
            if swallowed:
                check = replace(check, swallowed=True, strength=TAUTOLOGY)
            if conditional:
                check = replace(check, conditional=True, strength=min(check.strength, VAGUE))
            self.checks.append(check)

    def walk(self, body: list[ast.stmt], conditional: bool, swallowed: bool) -> None:
        for stmt in body:
            if isinstance(stmt, ast.Return) and not conditional:
                if not self.checks:
                    self.disabled = "returns before any check runs"
                return
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(target, ast.Name) and target.id in self.once:
                    self.env[target.id] = _inline(stmt.value, self.env)  # type: ignore[assignment]
            elif isinstance(stmt, ast.Assert):
                expression = _inline(stmt.test, self.env)
                self.add(_from_expression(expression, stmt.lineno), conditional, swallowed)  # type: ignore[arg-type]
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                name = _name(stmt.value)
                if name in {"skip", "xfail", "skipTest"} and not conditional:
                    self.disabled = f"calls {name}()"
                    return
                call = _inline(stmt.value, self.env)
                self.add(_from_unittest(call, stmt.lineno), conditional, swallowed)  # type: ignore[arg-type]
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                self.with_block(stmt, conditional, swallowed)
            elif isinstance(stmt, ast.If):
                self.walk(stmt.body, True, swallowed)
                self.walk(stmt.orelse, True, swallowed)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                self.walk(stmt.body, conditional, swallowed)
            elif isinstance(stmt, ast.Try):
                self.walk(stmt.body, conditional, swallowed or _swallows(stmt))
                self.walk(stmt.orelse + stmt.finalbody, conditional, swallowed)

    def with_block(self, stmt: ast.With | ast.AsyncWith, conditional: bool, swallowed: bool) -> None:
        for item in stmt.items:
            call = item.context_expr
            if not isinstance(call, ast.Call):
                continue
            name = _name(call)
            if name == "suppress":
                swallowed = swallowed or any(_name(a) in SWALLOWING for a in call.args)
            elif name in {"raises", "assertRaises", "assertRaisesRegex"} and call.args:
                body = [_inline(s, self.env) for s in stmt.body]
                subject = "; ".join(ast.unparse(s) for s in body)
                pattern = next((k.value for k in call.keywords if k.arg == "match"), None)
                if name == "assertRaisesRegex" and len(call.args) > 1:
                    pattern = call.args[1]
                self.add([Check(
                    subject, "raises", ast.unparse(_inline(call.args[0], self.env)), EXACT,
                    stmt.lineno, subject,
                    match=ast.unparse(_inline(pattern, self.env)) if pattern else None,
                    literals=tuple(v for s in body for v in numeric_literals(s)),
                )], conditional, swallowed)
        self.walk(stmt.body, conditional, swallowed)


def _disabled_by(decorators: list[ast.expr]) -> str | None:
    return next((f"marked {_name(d)}" for d in decorators if _name(d) in DISABLING_MARKS), None)


def _as_list(node: ast.expr | None) -> list[ast.expr]:
    if node is None:
        return []
    return node.elts if isinstance(node, (ast.List, ast.Tuple)) else [node]


def _parameter_sets(func: ast.FunctionDef | ast.AsyncFunctionDef,
                    module_env: dict[str, ast.expr]) -> list[dict[str, ast.expr]]:
    """One dict of parameter values per literal @pytest.mark.parametrize case."""
    axes: list[list[dict[str, ast.expr]]] = []
    for node in func.decorator_list:
        if not (isinstance(node, ast.Call) and _name(node) == "parametrize" and len(node.args) >= 2):
            continue
        names_node, cases = node.args[0], _inline(node.args[1], module_env)
        if isinstance(names_node, ast.Constant):
            names = [n.strip() for n in str(names_node.value).split(",") if n.strip()]
        else:
            names = [str(getattr(e, "value", "")) for e in _as_list(names_node)]
        if not isinstance(cases, (ast.List, ast.Tuple)):
            continue  # computed case lists are not expanded
        axis = []
        for case in cases.elts:
            if isinstance(case, ast.Call) and _name(case) == "param":
                marks = next((k.value for k in case.keywords if k.arg == "marks"), None)
                if _disabled_by(_as_list(marks)):
                    continue  # a skipped case checks nothing
                values = case.args
            else:
                values = [case] if len(names) == 1 else _as_list(case)
            if len(values) == len(names):
                axis.append(dict(zip(names, values, strict=True)))
        axes.append(axis)
    return [{k: v for part in combo for k, v in part.items()} for combo in itertools.product(*axes)]


def extract_tests(code: str) -> dict[str, TestCase]:
    tree = ast.parse(code)
    module_env: dict[str, ast.expr] = {}
    module_disabled: str | None = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name):
            if stmt.targets[0].id == "pytestmark":
                module_disabled = _disabled_by(_as_list(stmt.value))
            else:
                module_env[stmt.targets[0].id] = stmt.value
    tests: dict[str, TestCase] = {}

    def visit(body: list[ast.stmt], prefix: str, disabled: str | None) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, f"{prefix}{node.name}.", disabled or _disabled_by(node.decorator_list))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                tests[prefix + node.name] = _extract_one(node, prefix, disabled, module_env)

    visit(tree.body, "", module_disabled)
    return tests


def _extract_one(node: ast.FunctionDef | ast.AsyncFunctionDef, prefix: str, disabled: str | None,
                 module_env: dict[str, ast.expr]) -> TestCase:
    case = TestCase(prefix + node.name, node.lineno, disabled=disabled or _disabled_by(node.decorator_list))
    seen = set()
    for params in _parameter_sets(node, module_env):
        body = _Body(node, {**module_env, **params})
        case.disabled = case.disabled or body.disabled
        for check in body.checks:
            if check.key not in seen:
                seen.add(check.key)
                case.checks.append(check)
    case.patches = [ast.unparse(n) for n in ast.walk(node)
                    if isinstance(n, ast.Call) and "patch" in ast.unparse(n.func)]
    return case


def boundary_constants(source: str) -> set[float]:
    """Numeric constants that take part in comparisons in the code under test."""
    tree = ast.parse(source)
    named = {t.id: number(s.value) for s in tree.body if isinstance(s, ast.Assign)
             for t in s.targets if isinstance(t, ast.Name)}
    values: set[float] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for operand in [node.left, *node.comparators]:
                value = named.get(operand.id) if isinstance(operand, ast.Name) else number(operand)
                if value is not None:
                    values.add(value)
    return values


def exception_is_broader(new: str, old: str) -> bool:
    """True if expecting *new* accepts strictly more than expecting *old*."""
    new_names, old_names = ([_name(e) for e in _as_list(ast.parse(text, mode="eval").body)]
                            for text in (new, old))
    if set(new_names) == set(old_names):
        return False
    if set(new_names) & {"Exception", "BaseException"} or set(new_names) > set(old_names):
        return True
    new_cls, old_cls = (getattr(builtins, names[0], None) for names in (new_names, old_names))
    if isinstance(new_cls, type):
        # A project-defined exception replaced by a builtin is treated as broader.
        return not isinstance(old_cls, type) or issubclass(old_cls, new_cls)
    return False

"""Restricted AST evaluator for ResilTrace assertion expressions (no eval())."""

from __future__ import annotations

import ast
import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class ExpressionError(ValueError):
    """Raised when an assertion expression uses unsupported syntax or unknown symbols."""


@dataclass(frozen=True)
class EvalOutcome:
    """Boolean outcome plus extracted left/right values for diagnostic reporting."""

    passed: bool
    actual: Any
    expected: Any = None


_CMP_OPS: dict[type[ast.cmpop], Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


def evaluate_expression(expr: str, scope: dict[str, Any]) -> EvalOutcome:
    """Safely evaluate a comparison or boolean expression against `scope`."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"Invalid assertion syntax '{expr}': {exc}") from exc

    env = {"true": True, "false": False, "null": None, **scope}
    body = tree.body

    if isinstance(body, ast.Compare) and len(body.ops) == 1 and len(body.comparators) == 1:
        left_val = _eval_node(body.left, env)
        right_val = _eval_node(body.comparators[0], env)
        op_fn = _CMP_OPS.get(type(body.ops[0]))
        if op_fn is None:
            raise ExpressionError(f"Unsupported comparison operator in '{expr}'")
        return EvalOutcome(
            passed=bool(op_fn(left_val, right_val)),
            actual=left_val,
            expected=right_val,
        )

    val = _eval_node(body, env)
    return EvalOutcome(passed=bool(val), actual=val, expected=True)


def _eval_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value

    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ExpressionError(f"Unknown identifier '{node.id}' in expression")
        return env[node.id]

    if isinstance(node, ast.Attribute):
        if node.attr.startswith("_"):
            raise ExpressionError(f"Private attribute access '{node.attr}' is forbidden")
        base = _eval_node(node.value, env)
        if isinstance(base, dict):
            if node.attr not in base:
                raise ExpressionError(f"Missing key '{node.attr}'")
            return base[node.attr]
        if hasattr(base, node.attr):
            return getattr(base, node.attr)
        raise ExpressionError(f"Object has no attribute '{node.attr}'")

    if isinstance(node, ast.Call):
        if node.keywords:
            raise ExpressionError("Keyword arguments are not supported in assertions")
        fn = _eval_node(node.func, env)
        if not callable(fn):
            raise ExpressionError("Attempted to call a non-callable symbol")
        args = [_eval_node(arg, env) for arg in node.args]
        return fn(*args)

    if isinstance(node, ast.List):
        return [_eval_node(elt, env) for elt in node.elts]

    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(elt, env) for elt in node.elts)

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not bool(_eval_node(node.operand, env))

    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(bool(_eval_node(v, env)) for v in node.values)
        if isinstance(node.op, ast.Or):
            return any(bool(_eval_node(v, env)) for v in node.values)

    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        for op_node, comp_node in zip(node.ops, node.comparators, strict=True):
            op_fn = _CMP_OPS.get(type(op_node))
            if op_fn is None:
                raise ExpressionError(f"Unsupported comparison operator: {type(op_node).__name__}")
            right = _eval_node(comp_node, env)
            if not op_fn(left, right):
                return False
            left = right
        return True

    raise ExpressionError(f"Unsupported expression node: {type(node).__name__}")

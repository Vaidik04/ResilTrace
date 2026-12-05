"""Recovery verification engine and safe AST assertion evaluator."""

from resiltrace.assertions.engine import VerificationEngine, aggregate_verdict
from resiltrace.assertions.evaluator import ExpressionError, evaluate_expression

__all__ = [
    "ExpressionError",
    "VerificationEngine",
    "aggregate_verdict",
    "evaluate_expression",
]

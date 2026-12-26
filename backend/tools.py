import ast
import operator
import statistics
from typing import Any, Dict, List

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.left), _eval_ast(node.right)))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.operand)))
    raise ValueError("Unsupported mathematical expression.")


def calculate_expression(expression: str) -> Dict[str, Any]:
    """Safely evaluate a basic arithmetic expression (+, -, *, /, %, **)."""
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result = _eval_ast(tree)
        return {"expression": expression, "result": round(result, 4)}
    except Exception as e:
        return {"expression": expression, "error": str(e)}


def calculate_statistics(numbers: List[float]) -> Dict[str, Any]:
    """Compute exact count, sum, mean, median, min, and max for a list of numbers."""
    if not numbers:
        return {"error": "No numbers provided."}
    nums = [float(x) for x in numbers]
    return {
        "count": len(nums),
        "sum": round(sum(nums), 4),
        "mean": round(statistics.mean(nums), 4),
        "median": round(statistics.median(nums), 4),
        "min": min(nums),
        "max": max(nums),
    }

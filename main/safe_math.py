"""
Safe evaluation of simple arithmetic typed by users (e.g. "1.2+0.3").

Replaces calls to eval() on form input, which allowed running arbitrary
Python code.
"""
import ast
import operator

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def safe_arithmetic(text):
    """
    Evaluate `text` as an expression made only of numbers, parentheses and
    + - * /. Raises ValueError for anything else (including division by zero).
    """
    if len(text) > 100:
        raise ValueError("expression too long")
    try:
        tree = ast.parse(text.strip(), mode='eval')
    except Exception as e:  # SyntaxError, null bytes, deep nesting, ...
        raise ValueError(str(e))

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            try:
                return _OPS[type(node.op)](ev(node.left), ev(node.right))
            except ZeroDivisionError as e:
                raise ValueError(str(e))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")

    return ev(tree)

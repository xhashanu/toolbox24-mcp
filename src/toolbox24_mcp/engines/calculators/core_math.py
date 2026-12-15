"""Core & everyday math calculators (12 tools)."""

from __future__ import annotations

import ast
import math
import operator
from datetime import date, datetime
from fractions import Fraction
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

_SAFE_FUNCS: dict[str, Any] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "sqrt": math.sqrt,
    "cbrt": lambda x: math.copysign(abs(x) ** (1.0 / 3.0), x),
    "abs": abs,
    "log": math.log10,
    "log10": math.log10,
    "ln": math.log,
    "log2": math.log2,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def safe_eval_expr(expr: str, variables: dict[str, float] | None = None) -> float:
    """Safely evaluate a mathematical expression using Python AST."""
    cleaned = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/").replace("−", "-")
    if not cleaned:
        raise ToolError("Expression cannot be empty.")
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"Invalid mathematical expression: {expr!r}") from exc

    env: dict[str, float] = {"pi": math.pi, "e": math.e}
    if variables:
        env.update(variables)

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            key = node.id.lower()
            if key in env:
                return float(env[key])
            raise ToolError(f"Unknown identifier in expression: {node.id!r}")
        if isinstance(node, ast.UnaryOp):
            val = _eval(node.operand)
            if isinstance(node.op, ast.UAdd):
                return +val
            if isinstance(node.op, ast.USub):
                return -val
            raise ToolError("Unsupported unary operator.")
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.Mod)) and right == 0:
                raise ToolError("Division by zero.")
            return float(_BIN_OPS[type(node.op)](left, right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn_name = node.func.id.lower()
            if fn_name not in _SAFE_FUNCS:
                raise ToolError(f"Unsupported function: {node.func.id!r}")
            args = [_eval(a) for a in node.args]
            return float(_SAFE_FUNCS[fn_name](*args))
        raise ToolError(f"Unsupported syntax in expression: {expr!r}")

    return _eval(tree)


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_basic(params: dict[str, Any]) -> dict[str, Any]:
    if "expression" in params or "expr" in params:
        expr = str(params.get("expression", params.get("expr", "")))
        val = safe_eval_expr(expr)
        return {"expression": expr, "result": val}
    a = _f(params, "a")
    b = _f(params, "b")
    op = str(params.get("operator", params.get("op", "+"))).strip().lower()
    if op in ("+", "add"):
        res = a + b
    elif op in ("-", "sub", "subtract"):
        res = a - b
    elif op in ("*", "x", "mul", "multiply"):
        res = a * b
    elif op in ("/", "div", "divide"):
        if b == 0:
            raise ToolError("Division by zero.")
        res = a / b
    else:
        raise ToolError(f"Unsupported operator: {op!r}")
    return {"a": a, "b": b, "operator": op, "result": res}


def _calc_scientific(params: dict[str, Any]) -> dict[str, Any]:
    if "expression" in params or "expr" in params:
        expr = str(params.get("expression", params.get("expr", "")))
        return {"expression": expr, "result": safe_eval_expr(expr)}
    func = str(params.get("function", "sin")).strip().lower()
    x = _f(params, "x")
    mode = str(params.get("angle_mode", "DEG")).strip().upper()
    to_rad = (math.pi / 180.0) if mode == "DEG" else (math.pi / 200.0 if mode == "GRAD" else 1.0)
    from_rad = 1.0 / to_rad
    if func in ("sin", "cos", "tan"):
        res = getattr(math, func)(x * to_rad)
    elif func in ("asin", "acos", "atan"):
        res = getattr(math, func)(x) * from_rad
    elif func == "log10":
        res = math.log10(x)
    elif func == "ln":
        res = math.log(x)
    elif func == "log2":
        res = math.log2(x)
    elif func == "sqrt":
        res = math.sqrt(x)
    elif func == "exp":
        res = math.exp(x)
    elif func == "abs":
        res = abs(x)
    elif func == "pow":
        y = _f(params, "y", 2.0)
        res = math.pow(x, y)
    elif func == "factorial":
        res = float(math.factorial(int(x)))
    else:
        raise ToolError(f"Unsupported scientific function: {func!r}")
    return {"function": func, "x": x, "angle_mode": mode, "result": res}


def _calc_graphing(params: dict[str, Any]) -> dict[str, Any]:
    expr = str(params.get("expression", params.get("fx", "sin(x)")))
    x_min = _f(params, "x_min", -10.0)
    x_max = _f(params, "x_max", 10.0)
    samples = max(5, min(200, int(params.get("samples", 41))))
    step = (x_max - x_min) / (samples - 1)
    points: list[dict[str, float | None]] = []
    roots: list[float] = []
    prev_x: float | None = None
    prev_y: float | None = None
    for i in range(samples):
        xv = x_min + i * step
        try:
            yv = safe_eval_expr(expr, {"x": xv})
            if not math.isfinite(yv):
                yv = None
        except (ToolError, ValueError, ZeroDivisionError, OverflowError):
            yv = None
        points.append({"x": round(xv, 6), "y": round(yv, 6) if yv is not None else None})
        if prev_y is not None and yv is not None and prev_x is not None:
            if prev_y == 0.0:
                roots.append(round(prev_x, 6))
            elif (prev_y < 0 < yv) or (prev_y > 0 > yv):
                root = prev_x - prev_y * (xv - prev_x) / (yv - prev_y)
                roots.append(round(root, 6))
        prev_x, prev_y = xv, yv
    try:
        y_intercept: float | None = round(safe_eval_expr(expr, {"x": 0.0}), 6)
    except (ToolError, ValueError, ZeroDivisionError, OverflowError):
        y_intercept = None
    return {
        "expression": expr,
        "domain": [x_min, x_max],
        "y_intercept": y_intercept,
        "approximate_roots": roots[:10],
        "points": points,
    }


def _calc_fraction(params: dict[str, Any]) -> dict[str, Any]:
    n1 = int(params.get("numerator_1", params.get("n1", 1)))
    d1 = int(params.get("denominator_1", params.get("d1", 2)))
    n2 = int(params.get("numerator_2", params.get("n2", 1)))
    d2 = int(params.get("denominator_2", params.get("d2", 4)))
    if d1 == 0 or d2 == 0:
        raise ToolError("Denominators must be non-zero.")
    op = str(params.get("operator", "+")).strip().lower()
    f1, f2 = Fraction(n1, d1), Fraction(n2, d2)
    if op in ("+", "add"):
        res = f1 + f2
    elif op in ("-", "sub", "subtract"):
        res = f1 - f2
    elif op in ("*", "mul", "multiply"):
        res = f1 * f2
    elif op in ("/", "div", "divide"):
        if f2 == 0:
            raise ToolError("Division by zero.")
        res = f1 / f2
    else:
        raise ToolError(f"Unsupported operator: {op!r}")
    whole = int(res.numerator / res.denominator)
    rem = abs(res.numerator) % res.denominator
    mixed = f"{whole} {rem}/{res.denominator}" if whole and rem else str(res)
    return {
        "simplified": f"{res.numerator}/{res.denominator}" if res.denominator != 1 else str(res.numerator),
        "mixed_number": mixed,
        "decimal": float(res),
        "gcd": math.gcd(abs(res.numerator), res.denominator),
    }


def _calc_percentage(params: dict[str, Any]) -> dict[str, Any]:
    mode = str(params.get("mode", "percent_of")).strip().lower()
    x = _f(params, "x", _f(params, "value", 100.0))
    p = _f(params, "percent", _f(params, "p", 10.0))
    if mode == "percent_of":
        res = (p / 100.0) * x
    elif mode == "what_percent":
        y = _f(params, "y", p)
        if y == 0:
            raise ToolError("Denominator y must be non-zero.")
        res = (x / y) * 100.0
    elif mode == "increase":
        res = x * (1.0 + p / 100.0)
    elif mode == "decrease":
        res = x * (1.0 - p / 100.0)
    else:
        raise ToolError(f"Unsupported percentage mode: {mode!r}")
    return {"mode": mode, "result": round(res, 10)}


def _calc_percentage_change(params: dict[str, Any]) -> dict[str, Any]:
    old_v = _f(params, "old_value", _f(params, "initial", 100.0))
    new_v = _f(params, "new_value", _f(params, "final", 125.0))
    if old_v == 0:
        raise ToolError("old_value must be non-zero.")
    diff = new_v - old_v
    pct = (diff / abs(old_v)) * 100.0
    return {
        "old_value": old_v,
        "new_value": new_v,
        "difference": diff,
        "percentage_change": round(pct, 6),
        "direction": "increase" if diff > 0 else ("decrease" if diff < 0 else "no_change"),
    }


def _calc_ratio(params: dict[str, Any]) -> dict[str, Any]:
    a = _f(params, "a")
    b = _f(params, "b")
    if b == 0:
        raise ToolError("b must be non-zero.")
    if "c" in params and "d" not in params:
        c = _f(params, "c")
        return {"a": a, "b": b, "c": c, "d": (b * c) / a if a else None}
    if "d" in params and "c" not in params:
        d = _f(params, "d")
        return {"a": a, "b": b, "c": (a * d) / b, "d": d}
    frac = Fraction(str(a)) / Fraction(str(b))
    return {"a": a, "b": b, "simplified": f"{frac.numerator}:{frac.denominator}", "decimal": a / b}


def _parse_date(val: Any) -> date:
    s = str(val).strip()
    return datetime.fromisoformat(s).date()


def _calc_date(params: dict[str, Any]) -> dict[str, Any]:
    start = _parse_date(params.get("start_date", date.today().isoformat()))
    if "end_date" in params:
        end = _parse_date(params["end_date"])
        days = (end - start).days
        return {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "total_days": days,
            "weeks": round(days / 7.0, 4),
            "approximate_years": round(days / 365.2425, 4),
        }
    add_days = int(params.get("days", 0))
    from datetime import timedelta

    target = start + timedelta(days=add_days)
    return {"start_date": start.isoformat(), "days_added": add_days, "result_date": target.isoformat()}


def _calc_age(params: dict[str, Any]) -> dict[str, Any]:
    birth = _parse_date(params.get("birth_date", "2000-01-01"))
    as_of = _parse_date(params.get("as_of_date", date.today().isoformat()))
    years = as_of.year - birth.year - ((as_of.month, as_of.day) < (birth.month, birth.day))
    total_days = (as_of - birth).days
    return {"birth_date": birth.isoformat(), "as_of_date": as_of.isoformat(), "years": years, "total_days": total_days}


def _calc_time_duration(params: dict[str, Any]) -> dict[str, Any]:
    sh = _f(params, "start_hours", 0.0)
    sm = _f(params, "start_minutes", 0.0)
    ss = _f(params, "start_seconds", 0.0)
    eh = _f(params, "end_hours", 1.0)
    em = _f(params, "end_minutes", 30.0)
    es = _f(params, "end_seconds", 0.0)
    allow_overnight = bool(params.get("allow_overnight", True))

    for name, val in (("start_hours", sh), ("end_hours", eh)):
        if not (0.0 <= val <= 24.0):
            raise ToolError(f"{name} must be in [0, 24] for time-of-day calculation.")
    for name, val in (("start_minutes", sm), ("end_minutes", em), ("start_seconds", ss), ("end_seconds", es)):
        if not (0.0 <= val < 60.0):
            raise ToolError(f"{name} must be in [0, 60).")

    s1 = sh * 3600.0 + sm * 60.0 + ss
    s2 = eh * 3600.0 + em * 60.0 + es
    crossed_midnight = False
    if s2 < s1:
        if not allow_overnight:
            raise ToolError("End time is earlier than start time with allow_overnight=false.")
        diff = (86400.0 - s1) + s2
        crossed_midnight = True
    else:
        diff = s2 - s1

    total_int = round(diff)
    h = int(total_int // 3600) if abs(diff - total_int) < 1e-6 else int(diff // 3600)
    rem = diff - h * 3600
    m = int(rem // 60)
    s = round(rem - m * 60, 4)
    if s >= 60.0:
        s = 0.0
        m += 1
        if m >= 60:
            m = 0
            h += 1

    return {
        "hours": h,
        "minutes": m,
        "seconds": s,
        "total_seconds": round(diff, 4),
        "decimal_hours": round(diff / 3600.0, 6),
        "crossed_midnight": crossed_midnight,
        "formatted": f"{h:02d}:{m:02d}:{round(s) if abs(s - round(s)) < 1e-6 else int(s):02d}",
    }


def _calc_discount(params: dict[str, Any]) -> dict[str, Any]:
    price = _f(params, "price", 100.0)
    pct = _f(params, "discount_percent", 20.0)
    tax = _f(params, "tax_percent", 0.0)
    savings = price * (pct / 100.0)
    discounted = price - savings
    final_price = discounted * (1.0 + tax / 100.0)
    return {
        "original_price": price,
        "savings": round(savings, 4),
        "discounted_price": round(discounted, 4),
        "final_price_with_tax": round(final_price, 4),
    }


def _calc_unit_price(params: dict[str, Any]) -> dict[str, Any]:
    price = _f(params, "price", 10.0)
    qty = _f(params, "quantity", 1.0)
    if qty <= 0:
        raise ToolError("quantity must be > 0.")
    return {"price": price, "quantity": qty, "unit_price": round(price / qty, 6)}


_HANDLERS = {
    "basic": _calc_basic,
    "scientific": _calc_scientific,
    "graphing": _calc_graphing,
    "fraction": _calc_fraction,
    "percentage": _calc_percentage,
    "percentage-change": _calc_percentage_change,
    "ratio": _calc_ratio,
    "date": _calc_date,
    "age": _calc_age,
    "time-duration": _calc_time_duration,
    "discount": _calc_discount,
    "unit-price": _calc_unit_price,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown core_math calculator: {func_name!r}")
    return handler(params)

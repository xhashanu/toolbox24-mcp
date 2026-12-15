"""Mathematics & statistics calculators (12 tools)."""

from __future__ import annotations

import math
import statistics
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.calculators.core_math import safe_eval_expr


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _mat_det(m: list[list[float]]) -> float:
    n = len(m)
    if n == 1:
        return m[0][0]
    if n == 2:
        return m[0][0] * m[1][1] - m[0][1] * m[1][0]
    a = [row[:] for row in m]
    det = 1.0
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(a[r][i]))
        if abs(a[pivot][i]) < 1e-15:
            return 0.0
        if pivot != i:
            a[i], a[pivot] = a[pivot], a[i]
            det = -det
        det *= a[i][i]
        for r in range(i + 1, n):
            factor = a[r][i] / a[i][i]
            for c in range(i, n):
                a[r][c] -= factor * a[i][c]
    return det


def _calc_matrix(params: dict[str, Any]) -> dict[str, Any]:
    op = str(params.get("operation", "determinant")).strip().lower()
    a = [[float(x) for x in row] for row in params.get("a", [[1, 2], [3, 4]])]
    if not a or not a[0]:
        raise ToolError("Matrix 'a' must be non-empty.")
    rows, cols = len(a), len(a[0])
    if any(len(r) != cols for r in a):
        raise ToolError("Matrix 'a' must be rectangular.")
    if op in ("det", "determinant"):
        if rows != cols:
            raise ToolError("Determinant requires a square matrix.")
        return {"operation": "determinant", "determinant": round(_mat_det(a), 10)}
    if op == "transpose":
        return {"operation": "transpose", "result": [list(col) for col in zip(*a, strict=True)]}
    if op == "trace":
        return {"operation": "trace", "trace": sum(a[i][i] for i in range(min(rows, cols)))}
    if op in ("add", "subtract", "sub"):
        b = [[float(x) for x in row] for row in params.get("b", a)]
        if len(b) != rows or any(len(r) != cols for r in b):
            raise ToolError("Matrix 'b' must have the same dimensions as 'a'.")
        sign = 1.0 if op == "add" else -1.0
        return {"operation": op, "result": [[a[i][j] + sign * b[i][j] for j in range(cols)] for i in range(rows)]}
    if op in ("mul", "multiply"):
        b = [[float(x) for x in row] for row in params.get("b", a)]
        if cols != len(b):
            raise ToolError(f"Matrix multiply dimension mismatch: ({rows}x{cols}) * ({len(b)}x{len(b[0])}).")
        res = [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(rows)]
        return {"operation": "multiply", "result": res}
    if op == "inverse":
        if rows != cols:
            raise ToolError("Matrix inverse requires a square matrix.")
        n = rows
        aug = [a[i][:] + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
        for i in range(n):
            pivot = max(range(i, n), key=lambda r: abs(aug[r][i]))
            if abs(aug[pivot][i]) < 1e-12:
                raise ToolError("Matrix is singular and cannot be inverted.")
            aug[i], aug[pivot] = aug[pivot], aug[i]
            div = aug[i][i]
            aug[i] = [v / div for v in aug[i]]
            for r in range(n):
                if r != i:
                    fac = aug[r][i]
                    aug[r] = [aug[r][c] - fac * aug[i][c] for c in range(2 * n)]
        inv = [[round(aug[i][n + j], 10) for j in range(n)] for i in range(n)]
        return {"operation": "inverse", "result": inv}
    if op == "rank":
        mat = [row[:] for row in a]
        rank = 0
        r_idx = 0
        for c in range(cols):
            if r_idx >= rows:
                break
            piv = max(range(r_idx, rows), key=lambda r: abs(mat[r][c]))
            if abs(mat[piv][c]) < 1e-12:
                continue
            mat[r_idx], mat[piv] = mat[piv], mat[r_idx]
            for r in range(r_idx + 1, rows):
                fac = mat[r][c] / mat[r_idx][c]
                for k in range(c, cols):
                    mat[r][k] -= fac * mat[r_idx][k]
            rank += 1
            r_idx += 1
        return {"operation": "rank", "rank": rank}
    raise ToolError(f"Unsupported matrix operation: {op!r}")


def _calc_linear_system(params: dict[str, Any]) -> dict[str, Any]:
    a = [[float(x) for x in row] for row in params.get("a", [[2, 1], [1, -1]])]
    b = [float(x) for x in params.get("b", [5, 1])]
    n = len(b)
    aug = [a[i] + [b[i]] for i in range(n)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(aug[r][i]))
        if abs(aug[pivot][i]) < 1e-12:
            raise ToolError("Singular or underdetermined linear system.")
        aug[i], aug[pivot] = aug[pivot], aug[i]
        div = aug[i][i]
        aug[i] = [v / div for v in aug[i]]
        for r in range(n):
            if r != i:
                fac = aug[r][i]
                aug[r] = [aug[r][c] - fac * aug[i][c] for c in range(n + 1)]
    return {"solution": [round(aug[i][n], 10) for i in range(n)]}


def _calc_quadratic(params: dict[str, Any]) -> dict[str, Any]:
    a, b, c = _f(params, "a", 1.0), _f(params, "b", -3.0), _f(params, "c", 2.0)
    if a == 0:
        raise ToolError("Coefficient 'a' must be non-zero.")
    disc = b * b - 4.0 * a * c
    if disc >= 0:
        sq = math.sqrt(disc)
        r1, r2 = (-b + sq) / (2.0 * a), (-b - sq) / (2.0 * a)
        return {"discriminant": disc, "real_roots": True, "roots": [r1, r2]}
    real = -b / (2.0 * a)
    imag = math.sqrt(-disc) / (2.0 * a)
    return {"discriminant": disc, "real_roots": False, "roots": [f"{real}+{imag}i", f"{real}-{imag}i"]}


def _calc_logarithm(params: dict[str, Any]) -> dict[str, Any]:
    x = _f(params, "value", _f(params, "x", 100.0))
    base = _f(params, "base", 10.0)
    if x <= 0 or base <= 0 or base == 1.0:
        raise ToolError("Requires value > 0, base > 0, base != 1.")
    return {"value": x, "base": base, "result": math.log(x, base)}


def _calc_root_finding(params: dict[str, Any]) -> dict[str, Any]:
    expr = str(params.get("expression", "x^2 - 2"))
    method = str(params.get("method", "bisection")).strip().lower()
    tol = _f(params, "tolerance", 1e-12)
    max_iter = max(1, min(200, int(params.get("max_iterations", 80))))
    a = _f(params, "a", 0.0)
    b = _f(params, "b", 2.0)

    if method == "newton":
        x = a
        for it in range(1, max_iter + 1):
            fx = safe_eval_expr(expr, {"x": x})
            if abs(fx) < tol:
                return {"expression": expr, "method": "newton", "root": x, "f_root": fx, "solver_iterations": it}
            h = max(1e-7 * max(1.0, abs(x)), 1e-9)
            dfx = (safe_eval_expr(expr, {"x": x + h}) - safe_eval_expr(expr, {"x": x - h})) / (2.0 * h)
            if abs(dfx) < 1e-15:
                raise ToolError("Newton-Raphson derivative near zero.")
            x_new = x - fx / dfx
            if abs(x_new - x) < tol:
                return {"expression": expr, "method": "newton", "root": x_new, "f_root": safe_eval_expr(expr, {"x": x_new}), "solver_iterations": it}
            x = x_new
        return {"expression": expr, "method": "newton", "root": x, "f_root": safe_eval_expr(expr, {"x": x}), "solver_iterations": max_iter}

    if method == "secant":
        x0, x1 = a, b
        f0 = safe_eval_expr(expr, {"x": x0})
        f1 = safe_eval_expr(expr, {"x": x1})
        for it in range(1, max_iter + 1):
            if abs(f1) < tol or abs(x1 - x0) < tol:
                return {"expression": expr, "method": "secant", "root": x1, "f_root": f1, "solver_iterations": it}
            denom = f1 - f0
            if abs(denom) < 1e-15:
                raise ToolError("Secant method denominator near zero.")
            x2 = x1 - f1 * (x1 - x0) / denom
            x0, f0, x1 = x1, f1, x2
            f1 = safe_eval_expr(expr, {"x": x1})
        return {"expression": expr, "method": "secant", "root": x1, "f_root": f1, "solver_iterations": max_iter}

    fa = safe_eval_expr(expr, {"x": a})
    fb = safe_eval_expr(expr, {"x": b})
    if fa * fb > 0:
        raise ToolError("f(a) and f(b) must have opposite signs for bisection.")
    for it in range(1, max_iter + 1):
        mid = 0.5 * (a + b)
        fm = safe_eval_expr(expr, {"x": mid})
        if abs(fm) < tol or abs(b - a) < tol:
            return {"expression": expr, "method": "bisection", "root": mid, "f_root": fm, "solver_iterations": it}
        if fa * fm <= 0:
            b, fb = mid, fm
        else:
            a, fa = mid, fm
    mid = 0.5 * (a + b)
    return {"expression": expr, "method": "bisection", "root": mid, "f_root": safe_eval_expr(expr, {"x": mid}), "solver_iterations": max_iter}


def _calc_numerical_integration(params: dict[str, Any]) -> dict[str, Any]:
    expr = str(params.get("expression", "x^2"))
    method = str(params.get("method", "simpson")).strip().lower()
    a, b = _f(params, "a", 0.0), _f(params, "b", 1.0)
    n = max(2, int(params.get("intervals", 100)))
    if method == "trapezoidal":
        h = (b - a) / n
        total = 0.5 * (safe_eval_expr(expr, {"x": a}) + safe_eval_expr(expr, {"x": b}))
        for i in range(1, n):
            total += safe_eval_expr(expr, {"x": a + i * h})
        return {"expression": expr, "a": a, "b": b, "intervals": n, "integral": h * total, "method": "trapezoidal"}
    if n % 2 != 0:
        n += 1
    h = (b - a) / n
    total = safe_eval_expr(expr, {"x": a}) + safe_eval_expr(expr, {"x": b})
    for i in range(1, n):
        coeff = 4.0 if i % 2 == 1 else 2.0
        total += coeff * safe_eval_expr(expr, {"x": a + i * h})
    return {"expression": expr, "a": a, "b": b, "intervals": n, "integral": (h / 3.0) * total, "method": "simpson"}


def _calc_lagrange(params: dict[str, Any]) -> dict[str, Any]:
    xs = [float(v) for v in params.get("xs", [0, 1, 2])]
    ys = [float(v) for v in params.get("ys", [0, 1, 4])]
    x = _f(params, "x", 1.5)
    if len(xs) != len(ys) or not xs:
        raise ToolError("xs and ys must be non-empty lists of equal length.")
    total = 0.0
    for i in range(len(xs)):
        term = ys[i]
        for j in range(len(xs)):
            if i != j:
                term *= (x - xs[j]) / (xs[i] - xs[j])
        total += term
    return {"x": x, "interpolated_y": total}


def _calc_std_dev(params: dict[str, Any]) -> dict[str, Any]:
    vals = [float(v) for v in params.get("values", [2, 4, 4, 4, 5, 5, 7, 9])]
    if len(vals) < 2:
        raise ToolError("At least 2 numeric values are required.")
    return {
        "count": len(vals),
        "mean": statistics.mean(vals),
        "median": statistics.median(vals),
        "population_std_dev": statistics.pstdev(vals),
        "sample_std_dev": statistics.stdev(vals),
        "variance": statistics.variance(vals),
    }


def _calc_z_score(params: dict[str, Any]) -> dict[str, Any]:
    x = _f(params, "x", 85.0)
    mean = _f(params, "mean", 75.0)
    std = _f(params, "std_dev", 5.0)
    if std <= 0:
        raise ToolError("std_dev must be > 0.")
    z = (x - mean) / std
    p = _norm_cdf(z)
    return {"z_score": z, "cumulative_probability": p, "percentile": p * 100.0}


def _calc_ab_test(params: dict[str, Any]) -> dict[str, Any]:
    n_a = int(params.get("visitors_a", 1000))
    c_a = int(params.get("conversions_a", 50))
    n_b = int(params.get("visitors_b", 1000))
    c_b = int(params.get("conversions_b", 75))
    if n_a <= 0 or n_b <= 0:
        raise ToolError("Visitor counts must be > 0.")
    p_a, p_b = c_a / n_a, c_b / n_b
    p_pool = (c_a + c_b) / (n_a + n_b)
    se = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_a + 1.0 / n_b))
    z = (p_b - p_a) / se if se > 0 else 0.0
    p_val = 2.0 * (1.0 - _norm_cdf(abs(z)))
    return {
        "rate_a": p_a,
        "rate_b": p_b,
        "relative_lift_pct": ((p_b - p_a) / p_a * 100.0) if p_a > 0 else 0.0,
        "z_score": z,
        "p_value": p_val,
        "significant_95": p_val < 0.05,
    }


def _calc_normal_dist(params: dict[str, Any]) -> dict[str, Any]:
    x = _f(params, "x", 0.0)
    mu = _f(params, "mean", 0.0)
    sigma = _f(params, "std_dev", 1.0)
    if sigma <= 0:
        raise ToolError("std_dev must be > 0.")
    z = (x - mu) / sigma
    pdf = math.exp(-0.5 * z * z) / (sigma * math.sqrt(2.0 * math.pi))
    cdf = _norm_cdf(z)
    return {"x": x, "pdf": pdf, "cdf": cdf, "upper_tail": 1.0 - cdf}


def _calc_binomial(params: dict[str, Any]) -> dict[str, Any]:
    n = int(params.get("n", 10))
    k = int(params.get("k", 5))
    p = _f(params, "p", 0.5)
    if not (0 <= k <= n) or not (0.0 <= p <= 1.0):
        raise ToolError("Requires 0 <= k <= n and 0 <= p <= 1.")
    pmf = math.comb(n, k) * (p**k) * ((1.0 - p) ** (n - k))
    cdf = sum(math.comb(n, i) * (p**i) * ((1.0 - p) ** (n - i)) for i in range(k + 1))
    return {"n": n, "k": k, "p": p, "pmf": pmf, "cdf": cdf, "mean": n * p, "variance": n * p * (1.0 - p)}


_HANDLERS = {
    "matrix": _calc_matrix,
    "linear-system-solver": _calc_linear_system,
    "quadratic-equation": _calc_quadratic,
    "logarithm": _calc_logarithm,
    "root-finding": _calc_root_finding,
    "numerical-integration": _calc_numerical_integration,
    "lagrange-interpolation": _calc_lagrange,
    "standard-deviation": _calc_std_dev,
    "z-score": _calc_z_score,
    "ab-test-significance": _calc_ab_test,
    "normal-distribution": _calc_normal_dist,
    "binomial-distribution": _calc_binomial,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown math_stats calculator: {func_name!r}")
    return handler(params)

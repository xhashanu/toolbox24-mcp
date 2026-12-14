"""Finance & business calculators (10 tools)."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_compound_interest(params: dict[str, Any]) -> dict[str, Any]:
    p = _f(params, "principal", 10000.0)
    r = _f(params, "annual_rate_pct", 7.0) / 100.0
    t = _f(params, "years", 10.0)
    n = int(params.get("compounds_per_year", 12))
    amount = p * ((1.0 + r / n) ** (n * t))
    return {"principal": p, "final_amount": round(amount, 2), "total_interest": round(amount - p, 2)}


def _calc_emi(params: dict[str, Any]) -> dict[str, Any]:
    p = _f(params, "principal", 100000.0)
    annual = _f(params, "annual_rate_pct", 8.0) / 100.0
    months = int(params.get("months", int(_f(params, "years", 5.0) * 12)))
    if months <= 0:
        raise ToolError("months must be > 0.")
    r = annual / 12.0
    emi = (p * r * (1.0 + r) ** months) / (((1.0 + r) ** months) - 1.0) if r > 0 else p / months
    total = emi * months
    return {"monthly_emi": round(emi, 2), "total_payment": round(total, 2), "total_interest": round(total - p, 2)}


def _calc_loan_amortization(params: dict[str, Any]) -> dict[str, Any]:
    res = _calc_emi(params)
    p = _f(params, "principal", 100000.0)
    r = (_f(params, "annual_rate_pct", 8.0) / 100.0) / 12.0
    emi = res["monthly_emi"]
    bal = p
    first_3 = []
    for m in range(1, 4):
        interest = bal * r
        princ = min(bal, emi - interest)
        bal = max(0.0, bal - princ)
        first_3.append({"month": m, "principal": round(princ, 2), "interest": round(interest, 2), "balance": round(bal, 2)})
    res["sample_schedule_first_3_months"] = first_3
    return res


def _calc_profit_margin(params: dict[str, Any]) -> dict[str, Any]:
    cost = _f(params, "cost", 60.0)
    revenue = _f(params, "revenue", 100.0)
    if revenue == 0:
        raise ToolError("revenue must be non-zero.")
    profit = revenue - cost
    margin_pct = (profit / revenue) * 100.0
    markup_pct = (profit / cost) * 100.0 if cost > 0 else 0.0
    return {"profit": round(profit, 2), "margin_pct": round(margin_pct, 2), "markup_pct": round(markup_pct, 2)}


def _calc_break_even(params: dict[str, Any]) -> dict[str, Any]:
    fixed = _f(params, "fixed_costs", 10000.0)
    price = _f(params, "price_per_unit", 50.0)
    var = _f(params, "variable_cost_per_unit", 30.0)
    contrib = price - var
    if contrib <= 0:
        raise ToolError("price_per_unit must exceed variable_cost_per_unit.")
    units = fixed / contrib
    return {"break_even_units": round(units, 2), "break_even_revenue": round(units * price, 2), "contribution_margin": contrib}


def _calc_freelance_rate(params: dict[str, Any]) -> dict[str, Any]:
    target_annual = _f(params, "target_annual_income", 100000.0)
    expenses = _f(params, "annual_expenses", 15000.0)
    billable_hours = _f(params, "billable_hours_per_year", 1200.0)
    if billable_hours <= 0:
        raise ToolError("billable_hours_per_year must be > 0.")
    hourly = (target_annual + expenses) / billable_hours
    return {"recommended_hourly_rate": round(hourly, 2), "daily_rate_8h": round(hourly * 8.0, 2)}


def _calc_cloud_egress(params: dict[str, Any]) -> dict[str, Any]:
    gb = _f(params, "egress_gb", 1000.0)
    rate = _f(params, "rate_per_gb_usd", 0.09)
    free_gb = _f(params, "free_tier_gb", 100.0)
    billable = max(0.0, gb - free_gb)
    return {"billable_gb": billable, "estimated_cost_usd": round(billable * rate, 2)}


def _calc_gpa(params: dict[str, Any]) -> dict[str, Any]:
    grades = [float(g) for g in params.get("grade_points", [4.0, 3.7, 3.3])]
    credits = [float(c) for c in params.get("credits", [3.0] * len(grades))]
    total_c = sum(credits)
    if total_c <= 0:
        raise ToolError("Total credits must be > 0.")
    gpa = sum(g * c for g, c in zip(grades, credits, strict=True)) / total_c
    return {"gpa": round(gpa, 3), "total_credits": total_c}


def _calc_cgpa_to_pct(params: dict[str, Any]) -> dict[str, Any]:
    cgpa = _f(params, "cgpa", 8.5)
    scale = _f(params, "scale", 10.0)
    mult = _f(params, "multiplier", 9.5 if scale == 10.0 else 25.0)
    return {"cgpa": cgpa, "scale": scale, "percentage": round(cgpa * mult, 2)}


def _calc_tip(params: dict[str, Any]) -> dict[str, Any]:
    bill = _f(params, "bill_amount", 55.0)
    tip_pct = _f(params, "tip_percent", 15.0)
    people = max(1, int(params.get("people", 2)))
    tax_pct = _f(params, "tax_percent", 0.0)
    tip = bill * (tip_pct / 100.0)
    tax = bill * (tax_pct / 100.0)
    total = bill + tax + tip
    return {
        "tip_amount": round(tip, 2),
        "tax_amount": round(tax, 2),
        "total_amount": round(total, 2),
        "per_person": round(total / people, 2),
        "tip_per_person": round(tip / people, 2),
    }


_HANDLERS = {
    "compound-interest": _calc_compound_interest,
    "emi": _calc_emi,
    "loan-amortization": _calc_loan_amortization,
    "profit-margin": _calc_profit_margin,
    "break-even": _calc_break_even,
    "freelance-rate": _calc_freelance_rate,
    "cloud-egress-cost": _calc_cloud_egress,
    "gpa": _calc_gpa,
    "cgpa-to-percentage": _calc_cgpa_to_pct,
    "tip": _calc_tip,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown finance calculator: {func_name!r}")
    return handler(params)

"""Physics & engineering calculators (14 tools)."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.diagnostics import evaluate_reynolds

R_GAS = 8.314462618  # J/(mol·K) CODATA 2022
G_STD = 9.80665  # m/s²


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_significant_figures(params: dict[str, Any]) -> dict[str, Any]:
    raw = str(params.get("value", params.get("number", "0"))).strip()
    sigfigs = params.get("sigfigs")
    d = Decimal(raw)
    # Count significant digits
    s = raw.lstrip("+-").lower().split("e")[0]
    if "." in s:
        stripped = s.replace(".", "").lstrip("0")
        count = len(stripped) if stripped else 1
    else:
        stripped = s.lstrip("0").rstrip("0")
        count = len(stripped) if stripped else 1
    out: dict[str, Any] = {"input": raw, "significant_figures": count}
    if sigfigs is not None:
        n = max(1, int(sigfigs))
        out["rounded"] = f"{float(d):.{n}g}"
    return out


def _calc_error_propagation(params: dict[str, Any]) -> dict[str, Any]:
    op = str(params.get("operation", "add")).strip().lower()
    a, da = _f(params, "a"), abs(_f(params, "da", 0.0))
    b, db = _f(params, "b"), abs(_f(params, "db", 0.0))
    if op in ("add", "+"):
        val = a + b
        err = math.hypot(da, db)
    elif op in ("sub", "subtract", "-"):
        val = a - b
        err = math.hypot(da, db)
    elif op in ("mul", "multiply", "*"):
        val = a * b
        rel = math.hypot(da / a if a else 0.0, db / b if b else 0.0)
        err = abs(val) * rel
    elif op in ("div", "divide", "/"):
        if b == 0:
            raise ToolError("Division by zero.")
        val = a / b
        rel = math.hypot(da / a if a else 0.0, db / b)
        err = abs(val) * rel
    else:
        raise ToolError(f"Unsupported operation: {op!r}")
    return {"value": val, "uncertainty": err, "relative_uncertainty_pct": (err / abs(val) * 100.0) if val else 0.0}


def _calc_ohms_law(params: dict[str, Any]) -> dict[str, Any]:
    v = params.get("voltage", params.get("v"))
    i = params.get("current", params.get("i"))
    r = params.get("resistance", params.get("r"))
    p = params.get("power", params.get("p"))
    v = float(v) if v is not None else None
    i = float(i) if i is not None else None
    r = float(r) if r is not None else None
    p = float(p) if p is not None else None

    if v is not None and i is not None:
        r = v / i if i else 0.0
        p = v * i
    elif v is not None and r is not None:
        if r == 0:
            raise ToolError("Resistance must be non-zero.")
        i = v / r
        p = (v * v) / r
    elif i is not None and r is not None:
        v = i * r
        p = i * i * r
    elif p is not None and v is not None and v != 0:
        i = p / v
        r = (v * v) / p if p else 0.0
    elif p is not None and i is not None and i != 0:
        v = p / i
        r = p / (i * i)
    elif p is not None and r is not None and r >= 0 and p >= 0:
        v = math.sqrt(p * r)
        i = math.sqrt(p / r) if r else 0.0
    else:
        raise ToolError("Provide any two of: voltage (v), current (i), resistance (r), power (p).")
    return {"voltage_v": v, "current_a": i, "resistance_ohm": r, "power_w": p}


def _calc_rc_circuit(params: dict[str, Any]) -> dict[str, Any]:
    r = _f(params, "resistance_ohm", _f(params, "r", 1000.0))
    c = _f(params, "capacitance_f", _f(params, "c", 1e-6))
    tau = r * c
    fc = 1.0 / (2.0 * math.pi * tau) if tau > 0 else 0.0
    return {"time_constant_s": tau, "cutoff_frequency_hz": fc}


def _calc_rlc_resonance(params: dict[str, Any]) -> dict[str, Any]:
    r = _f(params, "resistance_ohm", _f(params, "r", 10.0))
    l_val = _f(params, "inductance_h", _f(params, "l", 1e-3))
    c_val = _f(params, "capacitance_f", _f(params, "c", 1e-6))
    if l_val <= 0 or c_val <= 0:
        raise ToolError("Inductance and capacitance must be > 0.")
    f0 = 1.0 / (2.0 * math.pi * math.sqrt(l_val * c_val))
    q = (1.0 / r) * math.sqrt(l_val / c_val) if r > 0 else math.inf
    bw = f0 / q if math.isfinite(q) and q > 0 else 0.0
    return {"resonant_frequency_hz": f0, "quality_factor": q, "bandwidth_hz": bw}


def _calc_decibel(params: dict[str, Any]) -> dict[str, Any]:
    mode = str(params.get("mode", "power")).strip().lower()
    v1 = _f(params, "value", _f(params, "p2", 10.0))
    ref = _f(params, "reference", _f(params, "p1", 1.0))
    if v1 <= 0 or ref <= 0:
        raise ToolError("Values must be > 0.")
    mult = 10.0 if mode == "power" else 20.0
    return {"mode": mode, "decibels": mult * math.log10(v1 / ref), "ratio": v1 / ref}


def _calc_ideal_gas_law(params: dict[str, Any]) -> dict[str, Any]:
    p = params.get("pressure_pa", params.get("p"))
    v = params.get("volume_m3", params.get("v"))
    n = params.get("moles", params.get("n"))
    t = params.get("temperature_k", params.get("t"))
    p = float(p) if p is not None else None
    v = float(v) if v is not None else None
    n = float(n) if n is not None else None
    t = float(t) if t is not None else None
    if p is None and v and n is not None and t is not None:
        p = (n * R_GAS * t) / v
    elif v is None and p and n is not None and t is not None:
        v = (n * R_GAS * t) / p
    elif n is None and p is not None and v is not None and t:
        n = (p * v) / (R_GAS * t)
    elif t is None and p is not None and v is not None and n:
        t = (p * v) / (n * R_GAS)
    else:
        raise ToolError("Provide any three of: pressure_pa (p), volume_m3 (v), moles (n), temperature_k (t).")
    return {"pressure_pa": p, "volume_m3": v, "moles": n, "temperature_k": t, "R_gas": R_GAS}


def _calc_molarity(params: dict[str, Any]) -> dict[str, Any]:
    mass_g = _f(params, "mass_g", 58.44)
    molar_mass = _f(params, "molar_mass_g_mol", 58.44)
    vol_l = _f(params, "volume_l", 1.0)
    if molar_mass <= 0 or vol_l <= 0:
        raise ToolError("molar_mass_g_mol and volume_l must be > 0.")
    moles = mass_g / molar_mass
    return {"moles": moles, "molarity_mol_l": moles / vol_l}


def _calc_solution_dilution(params: dict[str, Any]) -> dict[str, Any]:
    c1 = params.get("c1")
    v1 = params.get("v1")
    c2 = params.get("c2")
    v2 = params.get("v2")
    c1 = float(c1) if c1 is not None else None
    v1 = float(v1) if v1 is not None else None
    c2 = float(c2) if c2 is not None else None
    v2 = float(v2) if v2 is not None else None
    if v2 is None and c1 is not None and v1 is not None and c2:
        v2 = (c1 * v1) / c2
    elif c2 is None and c1 is not None and v1 is not None and v2:
        c2 = (c1 * v1) / v2
    elif v1 is None and c2 is not None and v2 is not None and c1:
        v1 = (c2 * v2) / c1
    elif c1 is None and c2 is not None and v2 is not None and v1:
        c1 = (c2 * v2) / v1
    else:
        raise ToolError("Provide any three of: c1, v1, c2, v2 (C1*V1 = C2*V2).")
    return {"c1": c1, "v1": v1, "c2": c2, "v2": v2}


def _calc_reynolds_number(params: dict[str, Any]) -> dict[str, Any]:
    rho = _f(params, "density_kg_m3", 1000.0)
    v = _f(params, "velocity_m_s", 1.0)
    d = _f(params, "diameter_m", 0.05)
    mu = _f(params, "viscosity_pa_s", 0.001)
    if mu <= 0:
        raise ToolError("viscosity_pa_s must be > 0.")
    re = (rho * v * d) / mu
    diag = evaluate_reynolds(re)
    return {"reynolds_number": re, "flow_regime": diag["regime"], "diagnostics": diag}


def _calc_specific_heat(params: dict[str, Any]) -> dict[str, Any]:
    m = _f(params, "mass_kg", 1.0)
    c = _f(params, "specific_heat_j_kg_k", 4184.0)
    dt = _f(params, "delta_t_k", 10.0)
    q = m * c * dt
    return {"heat_energy_j": q, "heat_energy_kj": q / 1000.0}


def _calc_beam_deflection(params: dict[str, Any]) -> dict[str, Any]:
    load_n = _f(params, "load_n", 1000.0)
    length_m = _f(params, "length_m", 2.0)
    e_pa = _f(params, "youngs_modulus_pa", 200e9)
    i_m4 = _f(params, "moment_of_inertia_m4", 1e-6)
    support = str(params.get("support", "simply_supported_center")).strip().lower()
    denom = e_pa * i_m4
    if denom <= 0:
        raise ToolError("youngs_modulus_pa * moment_of_inertia_m4 must be > 0.")
    if support == "cantilever_end":
        defl = (load_n * length_m**3) / (3.0 * denom)
    else:
        defl = (load_n * length_m**3) / (48.0 * denom)
    span_limit = length_m / 360.0
    status = "WARN" if defl > span_limit else "OK"
    diag = {
        "status": status,
        "regime": "exceeds_L_over_360" if status == "WARN" else "within_L_over_360",
        "physical_bounds_ok": True,
        "safety_margin": round(span_limit / defl, 3) if defl > 0 else None,
        "warnings": (
            [f"Deflection ({defl * 1000:.2f} mm) exceeds L/360 serviceability limit ({span_limit * 1000:.2f} mm)."]
            if status == "WARN"
            else []
        ),
        "recommendations": (
            ["Increase section moment of inertia I or select a stiffer modulus E."]
            if status == "WARN"
            else []
        ),
    }
    return {"support": support, "max_deflection_m": defl, "max_deflection_mm": defl * 1000.0, "diagnostics": diag}


def _calc_projectile_motion(params: dict[str, Any]) -> dict[str, Any]:
    v0 = _f(params, "velocity_m_s", 20.0)
    angle_deg = _f(params, "angle_deg", 45.0)
    g = _f(params, "gravity_m_s2", G_STD)
    rad = math.radians(angle_deg)
    vx, vy = v0 * math.cos(rad), v0 * math.sin(rad)
    t_flight = (2.0 * vy) / g
    max_h = (vy * vy) / (2.0 * g)
    rng = vx * t_flight
    return {"time_of_flight_s": t_flight, "max_height_m": max_h, "range_m": rng}


def _calc_thermal_expansion(params: dict[str, Any]) -> dict[str, Any]:
    l0 = _f(params, "initial_length_m", 1.0)
    alpha = _f(params, "alpha_per_k", 12e-6)
    dt = _f(params, "delta_t_k", 50.0)
    dl = l0 * alpha * dt
    return {"delta_length_m": dl, "delta_length_mm": dl * 1000.0, "final_length_m": l0 + dl}


_HANDLERS = {
    "significant-figures": _calc_significant_figures,
    "error-propagation": _calc_error_propagation,
    "ohms-law": _calc_ohms_law,
    "rc-circuit": _calc_rc_circuit,
    "rlc-resonance": _calc_rlc_resonance,
    "decibel": _calc_decibel,
    "ideal-gas-law": _calc_ideal_gas_law,
    "molarity": _calc_molarity,
    "solution-dilution": _calc_solution_dilution,
    "reynolds-number": _calc_reynolds_number,
    "specific-heat": _calc_specific_heat,
    "beam-deflection": _calc_beam_deflection,
    "projectile-motion": _calc_projectile_motion,
    "thermal-expansion": _calc_thermal_expansion,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown physics calculator: {func_name!r}")
    return handler(params)

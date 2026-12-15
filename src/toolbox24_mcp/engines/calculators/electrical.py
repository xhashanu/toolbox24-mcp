"""Industrial & electrical engineering calculators (9 tools)."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.diagnostics import evaluate_4_20ma, evaluate_voltage_drop

# Copper resistivity ohm·m at 20°C
_RESISTIVITY = {"copper": 1.68e-8, "aluminum": 2.82e-8}


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}")
    return float(raw)


def _calc_4_20ma(params: dict[str, Any]) -> dict[str, Any]:
    lrv = _f(params, "lrv", 0.0)
    urv = _f(params, "urv", 100.0)
    if "ma" in params:
        ma = _f(params, "ma")
        pct = (ma - 4.0) / 16.0
        pv = lrv + pct * (urv - lrv)
        return {"ma": ma, "percent": pct * 100.0, "process_value": pv, "diagnostics": evaluate_4_20ma(ma)}
    pv = _f(params, "process_value", 50.0)
    pct = (pv - lrv) / (urv - lrv) if urv != lrv else 0.0
    ma = 4.0 + pct * 16.0
    return {"process_value": pv, "percent": pct * 100.0, "ma": ma, "diagnostics": evaluate_4_20ma(ma)}


def _calc_three_phase_power(params: dict[str, Any]) -> dict[str, Any]:
    v_ll = _f(params, "voltage_v", 400.0)
    i_l = _f(params, "current_a", 10.0)
    pf = _f(params, "power_factor", 0.85)
    s_va = math.sqrt(3.0) * v_ll * i_l
    p_w = s_va * pf
    q_var = s_va * math.sqrt(max(0.0, 1.0 - pf * pf))
    return {"apparent_power_va": s_va, "active_power_w": p_w, "reactive_power_var": q_var}


def _calc_voltage_drop(params: dict[str, Any]) -> dict[str, Any]:
    current = _f(params, "current_a", 20.0)
    length_m = _f(params, "length_m", 30.0)
    area_mm2 = _f(params, "area_mm2", 2.5)
    voltage = _f(params, "voltage_v", 230.0)
    phase = int(params.get("phases", 1))
    mat = str(params.get("material", "copper")).strip().lower()
    rho = _RESISTIVITY.get(mat, _RESISTIVITY["copper"])
    area_m2 = area_mm2 * 1e-6
    mult = math.sqrt(3.0) if phase == 3 else 2.0
    v_drop = mult * current * (rho * length_m / area_m2)
    drop_pct = (v_drop / voltage) * 100.0 if voltage else 0.0
    return {
        "voltage_drop_v": v_drop,
        "voltage_drop_pct": drop_pct,
        "diagnostics": evaluate_voltage_drop(drop_pct, area_mm2),
    }


def _calc_wire_gauge(params: dict[str, Any]) -> dict[str, Any]:
    awg = _f(params, "awg", 12.0)
    dia_mm = 0.127 * (92.0 ** ((36.0 - awg) / 39.0))
    area_mm2 = math.pi * (dia_mm / 2.0) ** 2
    r_ohm_km = (_RESISTIVITY["copper"] / (area_mm2 * 1e-6)) * 1000.0
    return {"awg": awg, "diameter_mm": round(dia_mm, 4), "area_mm2": round(area_mm2, 4), "copper_ohm_per_km": round(r_ohm_km, 4)}


def _calc_motor_fla(params: dict[str, Any]) -> dict[str, Any]:
    kw = _f(params, "power_kw", 7.5)
    v = _f(params, "voltage_v", 400.0)
    eff = _f(params, "efficiency", 0.9)
    pf = _f(params, "power_factor", 0.85)
    phases = int(params.get("phases", 3))
    mult = math.sqrt(3.0) if phases == 3 else 1.0
    fla = (kw * 1000.0) / (mult * v * eff * pf)
    return {"power_kw": kw, "voltage_v": v, "phases": phases, "fla_amps": round(fla, 4)}


def _calc_vfd_rpm(params: dict[str, Any]) -> dict[str, Any]:
    freq = _f(params, "frequency_hz", 50.0)
    poles = int(params.get("poles", 4))
    slip_pct = _f(params, "slip_percent", 2.0)
    sync_rpm = (120.0 * freq) / poles
    actual_rpm = sync_rpm * (1.0 - slip_pct / 100.0)
    return {"sync_rpm": sync_rpm, "actual_rpm": actual_rpm}


def _calc_fiber_loss(params: dict[str, Any]) -> dict[str, Any]:
    length_km = _f(params, "length_km", 5.0)
    atten_db_km = _f(params, "attenuation_db_km", 0.35)
    connectors = int(params.get("connectors", 2))
    splices = int(params.get("splices", 2))
    margin_db = _f(params, "safety_margin_db", 3.0)
    total = length_km * atten_db_km + connectors * 0.5 + splices * 0.1 + margin_db
    return {"total_loss_db": round(total, 4)}


def _calc_ups_runtime(params: dict[str, Any]) -> dict[str, Any]:
    ah = _f(params, "battery_ah", 100.0)
    v_dc = _f(params, "battery_voltage_v", 12.0)
    count = int(params.get("battery_count", 2))
    load_w = _f(params, "load_w", 500.0)
    eff = _f(params, "efficiency", 0.85)
    if load_w <= 0:
        raise ToolError("load_w must be > 0.")
    hours = (ah * v_dc * count * eff) / load_w
    return {"runtime_hours": round(hours, 4), "runtime_minutes": round(hours * 60.0, 2)}


def _calc_hydraulic_force(params: dict[str, Any]) -> dict[str, Any]:
    pressure_bar = _f(params, "pressure_bar", 150.0)
    bore_mm = _f(params, "bore_mm", 80.0)
    rod_mm = _f(params, "rod_mm", 40.0)
    p_pa = pressure_bar * 1e5
    a_ext = math.pi * ((bore_mm / 1000.0) / 2.0) ** 2
    a_ret = a_ext - math.pi * ((rod_mm / 1000.0) / 2.0) ** 2
    return {
        "extend_force_n": round(p_pa * a_ext, 2),
        "retract_force_n": round(p_pa * max(0.0, a_ret), 2),
    }


_HANDLERS = {
    "4-20ma-scaling": _calc_4_20ma,
    "three-phase-power": _calc_three_phase_power,
    "voltage-drop": _calc_voltage_drop,
    "wire-gauge": _calc_wire_gauge,
    "motor-fla": _calc_motor_fla,
    "vfd-frequency-rpm": _calc_vfd_rpm,
    "fiber-loss-budget": _calc_fiber_loss,
    "ups-battery-runtime": _calc_ups_runtime,
    "hydraulic-cylinder-force": _calc_hydraulic_force,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown electrical calculator: {func_name!r}")
    return handler(params)

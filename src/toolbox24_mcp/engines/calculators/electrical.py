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
    if isinstance(raw, bool):
        raise ToolError(f"Parameter {key!r} must be numeric, got boolean.")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"Parameter {key!r} must be a finite number; got {raw!r}.") from exc
    if not math.isfinite(val):
        raise ToolError(f"Parameter {key!r} must be finite.")
    return val


def _calc_4_20ma(params: dict[str, Any]) -> dict[str, Any]:
    lrv = _f(params, "lrv", 0.0)
    urv = _f(params, "urv", 100.0)
    if lrv == urv:
        raise ToolError("urv and lrv must be distinct (urv != lrv).")
    plc_scale = str(params.get("plc_scale", "siemens_27648")).strip().lower()
    plc_ranges = {
        "siemens_27648": (0.0, 27648.0),
        "allen_bradley_32767": (0.0, 32767.0),
        "modbus_4000_20000": (4000.0, 20000.0),
    }
    raw_min = _f(params, "plc_raw_min", plc_ranges.get(plc_scale, (0.0, 27648.0))[0])
    raw_max = _f(params, "plc_raw_max", plc_ranges.get(plc_scale, (0.0, 27648.0))[1])

    if "ma" in params and params["ma"] is not None:
        ma = _f(params, "ma")
        if ma < 0.0:
            raise ToolError("Loop current 'ma' cannot be negative.")
        pct = (ma - 4.0) / 16.0
        pv = lrv + pct * (urv - lrv)
        plc_counts = raw_min + pct * (raw_max - raw_min)
        return {
            "ma": ma,
            "percent": round(pct * 100.0, 4),
            "process_value": round(pv, 6),
            "plc_raw_counts": round(plc_counts, 2),
            "diagnostics": evaluate_4_20ma(ma),
        }
    pv = _f(params, "process_value", 50.0)
    pct = (pv - lrv) / (urv - lrv)
    ma = 4.0 + pct * 16.0
    plc_counts = raw_min + pct * (raw_max - raw_min)
    return {
        "process_value": pv,
        "percent": round(pct * 100.0, 4),
        "ma": round(ma, 6),
        "plc_raw_counts": round(plc_counts, 2),
        "diagnostics": evaluate_4_20ma(ma),
    }


def _calc_three_phase_power(params: dict[str, Any]) -> dict[str, Any]:
    v_ll = _f(params, "voltage_v", 400.0)
    i_l = _f(params, "current_a", 10.0)
    pf = _f(params, "power_factor", 0.85)
    pf_type = str(params.get("pf_type", "lagging")).strip().lower()
    if v_ll <= 0.0:
        raise ToolError("voltage_v must be > 0.")
    if i_l < 0.0:
        raise ToolError("current_a must be >= 0.")
    if not (0.0 <= pf <= 1.0):
        raise ToolError("power_factor must be in [0.0, 1.0].")
    if pf_type not in ("lagging", "leading"):
        raise ToolError(f"Unsupported pf_type {pf_type!r}; expected 'lagging' or 'leading'.")

    s_va = math.sqrt(3.0) * v_ll * i_l
    p_w = s_va * pf
    q_mag = s_va * math.sqrt(max(0.0, 1.0 - pf * pf))
    q_var = -q_mag if pf_type == "leading" else q_mag

    warnings: list[str] = []
    recs: list[str] = []
    status = "OK"
    if pf < 0.85 and i_l > 0.0:
        status = "WARN"
        warnings.append(f"Low power factor ({pf:.3f} < 0.85) increases line current and utility reactive power charges.")
        recs.append("Evaluate power-factor correction capacitors to raise cos(phi) >= 0.90.")

    return {
        "apparent_power_va": round(s_va, 4),
        "apparent_power_kva": round(s_va / 1000.0, 6),
        "active_power_w": round(p_w, 4),
        "active_power_kw": round(p_w / 1000.0, 6),
        "reactive_power_var": round(q_var, 4),
        "reactive_power_kvar": round(q_var / 1000.0, 6),
        "power_factor": pf,
        "pf_type": pf_type,
        "diagnostics": {
            "status": status,
            "regime": "low_power_factor" if status == "WARN" else "nominal",
            "physical_bounds_ok": True,
            "warnings": warnings,
            "recommendations": recs,
        },
    }


def _calc_voltage_drop(params: dict[str, Any]) -> dict[str, Any]:
    current = _f(params, "current_a", 20.0)
    length_m = _f(params, "length_m", 30.0)
    area_mm2 = _f(params, "area_mm2", 2.5)
    voltage = _f(params, "voltage_v", 230.0)
    phase = int(params.get("phases", 1))
    mat = str(params.get("material", "copper")).strip().lower()
    if current < 0.0 or length_m < 0.0:
        raise ToolError("current_a and length_m must be >= 0.")
    if area_mm2 <= 0.0 or voltage <= 0.0:
        raise ToolError("area_mm2 and voltage_v must be > 0.")
    if phase not in (1, 3):
        raise ToolError(f"phases must be 1 or 3; got {phase!r}.")
    if mat not in _RESISTIVITY:
        raise ToolError(f"Unsupported conductor material {mat!r}; expected 'copper' or 'aluminum'.")
    rho = _RESISTIVITY[mat]
    area_m2 = area_mm2 * 1e-6
    mult = math.sqrt(3.0) if phase == 3 else 2.0
    v_drop = mult * current * (rho * length_m / area_m2)
    drop_pct = (v_drop / voltage) * 100.0
    return {
        "voltage_drop_v": round(v_drop, 4),
        "voltage_drop_pct": round(drop_pct, 4),
        "diagnostics": evaluate_voltage_drop(drop_pct, area_mm2),
    }


def _calc_wire_gauge(params: dict[str, Any]) -> dict[str, Any]:
    if params.get("current_a") is not None and params.get("length_m") is not None:
        current = _f(params, "current_a")
        length_m = _f(params, "length_m")
        voltage = _f(params, "voltage_v", 230.0)
        max_drop_pct = _f(params, "max_drop_pct", 3.0)
        phases = int(params.get("phases", 1))
        mat = str(params.get("material", "copper")).strip().lower()
        if current <= 0.0 or length_m <= 0.0 or voltage <= 0.0 or not (0.0 < max_drop_pct <= 20.0):
            raise ToolError("Requires current_a > 0, length_m > 0, voltage_v > 0, and max_drop_pct in (0, 20].")
        if phases not in (1, 3):
            raise ToolError("phases must be 1 or 3.")
        if mat not in _RESISTIVITY:
            raise ToolError(f"Unsupported material {mat!r}; expected 'copper' or 'aluminum'.")
        rho = _RESISTIVITY[mat]
        mult = math.sqrt(3.0) if phases == 3 else 2.0
        max_v_drop = voltage * (max_drop_pct / 100.0)
        min_area_mm2 = (mult * current * rho * length_m / max_v_drop) * 1e6
        # Solve AWG n from area = pi/4 * (0.127 * 92^((36-n)/39))^2
        min_dia_mm = math.sqrt((4.0 * min_area_mm2) / math.pi)
        n_exact = 36.0 - 39.0 * (math.log(min_dia_mm / 0.127) / math.log(92.0))
        recommended_awg = max(-3, min(40, math.floor(n_exact)))
        dia_mm = 0.127 * (92.0 ** ((36.0 - recommended_awg) / 39.0))
        area_mm2 = math.pi * (dia_mm / 2.0) ** 2
        r_ohm_km = (rho / (area_mm2 * 1e-6)) * 1000.0
        return {
            "mode": "sizing",
            "min_required_area_mm2": round(min_area_mm2, 4),
            "recommended_awg": recommended_awg,
            "diameter_mm": round(dia_mm, 4),
            "area_mm2": round(area_mm2, 4),
            "ohm_per_km": round(r_ohm_km, 4),
            "material": mat,
        }

    awg = _f(params, "awg", 12.0)
    if not (-3.0 <= awg <= 40.0):
        raise ToolError(f"AWG ({awg}) out of ASTM B258 range [-3 (4/0), 40].")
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
    if kw < 0.0 or v <= 0.0:
        raise ToolError("power_kw must be >= 0 and voltage_v must be > 0.")
    if not (0.0 < eff <= 1.0):
        raise ToolError("efficiency must be in (0, 1].")
    if not (0.0 < pf <= 1.0):
        raise ToolError("power_factor must be in (0, 1].")
    if phases not in (1, 3):
        raise ToolError(f"phases must be 1 or 3; got {phases!r}.")
    mult = math.sqrt(3.0) if phases == 3 else 1.0
    fla = (kw * 1000.0) / (mult * v * eff * pf)
    return {"power_kw": kw, "voltage_v": v, "phases": phases, "efficiency": eff, "power_factor": pf, "fla_amps": round(fla, 4)}


def _calc_vfd_rpm(params: dict[str, Any]) -> dict[str, Any]:
    freq = _f(params, "frequency_hz", 50.0)
    poles = int(params.get("poles", 4))
    slip_pct = _f(params, "slip_percent", 2.0)
    if freq < 0.0:
        raise ToolError("frequency_hz must be >= 0.")
    if poles < 2 or poles % 2 != 0:
        raise ToolError(f"poles must be an even positive integer >= 2; got {poles}.")
    if not (0.0 <= slip_pct < 100.0):
        raise ToolError("slip_percent must be in [0, 100).")
    sync_rpm = (120.0 * freq) / poles
    actual_rpm = sync_rpm * (1.0 - slip_pct / 100.0)
    return {"sync_rpm": round(sync_rpm, 3), "actual_rpm": round(actual_rpm, 3)}


def _calc_fiber_loss(params: dict[str, Any]) -> dict[str, Any]:
    length_km = _f(params, "length_km", 5.0)
    atten_db_km = _f(params, "attenuation_db_km", 0.35)
    connectors = int(params.get("connectors", 2))
    splices = int(params.get("splices", 2))
    margin_db = _f(params, "safety_margin_db", 3.0)
    if length_km < 0.0 or atten_db_km < 0.0 or connectors < 0 or splices < 0 or margin_db < 0.0:
        raise ToolError("Fiber link length, attenuation, connector/splice counts, and safety margin must be >= 0.")
    total = length_km * atten_db_km + connectors * 0.5 + splices * 0.1 + margin_db
    return {"total_loss_db": round(total, 4)}


def _calc_ups_runtime(params: dict[str, Any]) -> dict[str, Any]:
    ah = _f(params, "battery_ah", 100.0)
    v_dc = _f(params, "battery_voltage_v", 12.0)
    count = int(params.get("battery_count", 2))
    load_w = _f(params, "load_w", 500.0)
    eff = _f(params, "efficiency", 0.85)
    dod = _f(params, "depth_of_discharge", 1.0)
    if ah <= 0.0 or v_dc <= 0.0 or count < 1 or load_w <= 0.0:
        raise ToolError("battery_ah, battery_voltage_v, battery_count (>=1), and load_w must be > 0.")
    if not (0.0 < eff <= 1.0) or not (0.0 < dod <= 1.0):
        raise ToolError("efficiency and depth_of_discharge must be in (0, 1].")
    hours = (ah * v_dc * count * eff * dod) / load_w
    return {"runtime_hours": round(hours, 4), "runtime_minutes": round(hours * 60.0, 2), "depth_of_discharge": dod}


def _calc_hydraulic_force(params: dict[str, Any]) -> dict[str, Any]:
    pressure_bar = _f(params, "pressure_bar", 150.0)
    bore_mm = _f(params, "bore_mm", 80.0)
    rod_mm = _f(params, "rod_mm", 40.0)
    if pressure_bar < 0.0:
        raise ToolError("pressure_bar must be >= 0.")
    if bore_mm <= 0.0:
        raise ToolError("bore_mm must be > 0.")
    if not (0.0 <= rod_mm < bore_mm):
        raise ToolError("rod_mm must satisfy 0 <= rod_mm < bore_mm.")
    p_pa = pressure_bar * 1e5
    a_ext = math.pi * ((bore_mm / 1000.0) / 2.0) ** 2
    a_ret = a_ext - math.pi * ((rod_mm / 1000.0) / 2.0) ** 2
    return {
        "extend_force_n": round(p_pa * a_ext, 2),
        "retract_force_n": round(p_pa * a_ret, 2),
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

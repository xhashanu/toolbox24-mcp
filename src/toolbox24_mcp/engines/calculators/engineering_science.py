"""Advanced scientific, engineering, and batch-metrology calculators (15 tools)."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

# CODATA 2022 exact / recommended fundamental constants
R_GAS = 8.31446261815324  # J/(mol·K), exact
SIGMA_SB = 5.670374419e-8  # W/(m²·K⁴), exact
WIEN_B = 2.897771955e-3  # m·K
PLANCK_H = 6.62607015e-34  # J·s, exact
BOLTZMANN_K = 1.380649e-23  # J/K, exact
SPEED_OF_LIGHT = 299_792_458.0  # m/s, exact
G_STD = 9.80665  # m/s², exact


def _f(params: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = params.get(key, default)
    if raw is None:
        raise ToolError(f"Missing required numeric parameter: {key!r}.")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"Parameter {key!r} must be a finite number; got {raw!r}.") from exc
    if not math.isfinite(val):
        raise ToolError(f"Parameter {key!r} must be finite.")
    return val


def _calc_heat_exchanger_lmtd(params: dict[str, Any]) -> dict[str, Any]:
    t_hot_in = _f(params, "t_hot_in_c", 120.0)
    t_hot_out = _f(params, "t_hot_out_c", 60.0)
    t_cold_in = _f(params, "t_cold_in_c", 20.0)
    t_cold_out = _f(params, "t_cold_out_c", 50.0)
    flow = str(params.get("flow_arrangement", "counter_flow")).strip().lower()
    u_coeff = _f(params, "overall_u_w_m2k", 500.0)
    ft = _f(params, "lmtd_correction_factor_ft", 1.0)
    area_m2 = params.get("area_m2")
    heat_duty_w = params.get("heat_duty_w")

    for t_name, t_val in (
        ("t_hot_in_c", t_hot_in),
        ("t_hot_out_c", t_hot_out),
        ("t_cold_in_c", t_cold_in),
        ("t_cold_out_c", t_cold_out),
    ):
        if t_val <= -273.15:
            raise ToolError(f"{t_name} ({t_val} °C) must be above absolute zero (-273.15 °C).")
    if u_coeff <= 0:
        raise ToolError("overall_u_w_m2k must be > 0.")
    if not (0.0 < ft <= 1.0):
        raise ToolError("lmtd_correction_factor_ft must be in (0, 1].")
    if area_m2 is not None and heat_duty_w is not None:
        raise ToolError("Provide either 'area_m2' or 'heat_duty_w', not both.")

    if flow == "parallel_flow":
        dt1 = t_hot_in - t_cold_in
        dt2 = t_hot_out - t_cold_out
    elif flow == "counter_flow":
        dt1 = t_hot_in - t_cold_out
        dt2 = t_hot_out - t_cold_in
    else:
        raise ToolError(
            f"Unsupported flow_arrangement {flow!r}; expected 'counter_flow' or 'parallel_flow'."
        )

    if dt1 <= 0 or dt2 <= 0:
        return {
            "flow_arrangement": flow,
            "delta_t1_k": round(dt1, 4),
            "delta_t2_k": round(dt2, 4),
            "lmtd_k": None,
            "overall_u_w_m2k": u_coeff,
            "lmtd_correction_factor_ft": ft,
            "diagnostics": {
                "status": "FAIL",
                "regime": "temperature_cross",
                "physical_bounds_ok": False,
                "warnings": [
                    (
                        f"Thermodynamic temperature cross detected (dT1={dt1:.2f} K, dT2={dt2:.2f} K); "
                        "second-law violation for single-pass heat exchanger."
                    )
                ],
                "recommendations": [
                    "Switch to counter_flow or increase cold-side flow rate to maintain positive approach temperatures."
                ],
            },
        }

    if abs(dt1 - dt2) < 1e-9:
        lmtd = dt1
    else:
        lmtd = (dt1 - dt2) / math.log(dt1 / dt2)
    effective_lmtd = lmtd * ft

    out: dict[str, Any] = {
        "flow_arrangement": flow,
        "delta_t1_k": round(dt1, 4),
        "delta_t2_k": round(dt2, 4),
        "lmtd_k": round(lmtd, 6),
        "lmtd_correction_factor_ft": ft,
        "effective_lmtd_k": round(effective_lmtd, 6),
        "overall_u_w_m2k": u_coeff,
    }
    if area_m2 is not None:
        a = float(area_m2)
        if not math.isfinite(a) or a <= 0:
            raise ToolError("area_m2 must be finite and > 0.")
        q_w = u_coeff * a * effective_lmtd
        out["area_m2"] = a
        out["heat_duty_w"] = round(q_w, 4)
        out["heat_duty_kw"] = round(q_w / 1000.0, 6)
    elif heat_duty_w is not None:
        q_w = float(heat_duty_w)
        if not math.isfinite(q_w) or q_w <= 0:
            raise ToolError("heat_duty_w must be finite and > 0.")
        req_a = q_w / (u_coeff * effective_lmtd)
        out["heat_duty_w"] = q_w
        out["required_area_m2"] = round(req_a, 6)

    warnings: list[str] = []
    recs: list[str] = []
    min_approach = min(dt1, dt2)
    status = "OK"
    regime = "feasible"
    if t_hot_out > t_hot_in or t_cold_out < t_cold_in:
        status = "WARN"
        regime = "inconsistent_stream_direction"
        warnings.append("Hot stream outlet exceeds inlet or cold stream outlet is below inlet; verify stream temperature assignments.")
    if min_approach < 5.0:
        status = "WARN"
        regime = "tight_pinch"
        warnings.append(f"Pinch approach temperature ({min_approach:.2f} K) is below 5 K; required heat-transfer area grows rapidly.")
        recs.append("Verify fouling factor and multi-pass correction factor F_t.")
    if u_coeff > 20000.0:
        status = "WARN"
        warnings.append(f"Overall U ({u_coeff:.1f} W/(m²·K)) exceeds typical condensing/boiling equipment limits.")
    out["diagnostics"] = {
        "status": status,
        "regime": regime,
        "physical_bounds_ok": True,
        "warnings": warnings,
        "recommendations": recs,
    }
    return out


def _calc_psychrometric_moist_air(params: dict[str, Any]) -> dict[str, Any]:
    t_c = _f(params, "dry_bulb_c", 25.0)
    rh_pct = _f(params, "relative_humidity_pct", 50.0)
    p_pa = _f(params, "pressure_pa", 101325.0)

    if not (-60.0 <= t_c <= 100.0):
        raise ToolError("dry_bulb_c must be between -60 and 100 °C.")
    if not (0.0 < rh_pct <= 100.0):
        raise ToolError("relative_humidity_pct must be in (0, 100].")
    if p_pa <= 0:
        raise ToolError("pressure_pa must be > 0.")

    # Buck / Magnus-Tetens saturation vapor pressure over liquid water (Pa)
    p_sat_pa = 610.94 * math.exp((17.625 * t_c) / (t_c + 243.04))
    p_v_pa = (rh_pct / 100.0) * p_sat_pa
    if p_v_pa >= p_pa:
        raise ToolError("Partial vapor pressure exceeds total barometric pressure.")

    # Dew-point temperature (°C)
    gamma = math.log(rh_pct / 100.0) + (17.625 * t_c) / (t_c + 243.04)
    t_dew_c = (243.04 * gamma) / (17.625 - gamma)

    # Humidity ratio (kg water / kg dry air) & specific enthalpy (kJ/kg dry air)
    w = 0.621945 * p_v_pa / (p_pa - p_v_pa)
    h_kj_kg = 1.006 * t_c + w * (2501.0 + 1.86 * t_c)

    # Stull (2011) wet-bulb approximation (valid at sea-level pressure, RH 5-99%)
    t_wb_c = (
        t_c * math.atan(0.151977 * math.sqrt(rh_pct + 8.313659))
        + math.atan(t_c + rh_pct)
        - math.atan(rh_pct - 1.676331)
        + 0.00391838 * (rh_pct**1.5) * math.atan(0.023101 * rh_pct)
        - 4.686035
    )

    # Moist air density via ideal gas law (kg/m³)
    t_k = t_c + 273.15
    rho = ((p_pa - p_v_pa) / (287.058 * t_k)) + (p_v_pa / (461.495 * t_k))

    condensation_warn = (t_c - t_dew_c) < 2.0
    return {
        "dry_bulb_c": t_c,
        "relative_humidity_pct": rh_pct,
        "pressure_pa": p_pa,
        "saturation_vapor_pressure_pa": round(p_sat_pa, 2),
        "partial_vapor_pressure_pa": round(p_v_pa, 2),
        "dew_point_c": round(t_dew_c, 3),
        "wet_bulb_c_approx": round(t_wb_c, 3),
        "humidity_ratio_kg_per_kg": round(w, 6),
        "specific_enthalpy_kj_per_kg": round(h_kj_kg, 3),
        "moist_air_density_kg_m3": round(rho, 4),
        "diagnostics": {
            "status": "WARN" if condensation_warn else "OK",
            "regime": "near_saturation" if condensation_warn else "unsaturated",
            "physical_bounds_ok": True,
            "warnings": (
                ["Dry-bulb temperature is within 2 °C of dew point; high surface condensation risk."]
                if condensation_warn
                else []
            ),
            "recommendations": (
                ["Increase dry-bulb temperature or dehumidify supply air to maintain >= 2 °C dew-point margin."]
                if condensation_warn
                else []
            ),
        },
    }


def _calc_isentropic_compressible_flow(params: dict[str, Any]) -> dict[str, Any]:
    mach = _f(params, "mach", 1.5)
    gamma = _f(params, "gamma", 1.4)
    t_static_k = _f(params, "static_temperature_k", 288.15)
    r_specific = _f(params, "r_specific_j_kg_k", 287.058)

    if mach < 0:
        raise ToolError("mach must be >= 0.")
    if gamma <= 1.0:
        raise ToolError("Specific heat ratio gamma must be > 1.0.")
    if t_static_k <= 0 or r_specific <= 0:
        raise ToolError("static_temperature_k and r_specific_j_kg_k must be > 0.")

    gm1 = gamma - 1.0
    gp1 = gamma + 1.0
    t0_t = 1.0 + 0.5 * gm1 * mach * mach
    p0_p = t0_t ** (gamma / gm1)
    rho0_rho = t0_t ** (1.0 / gm1)
    speed_of_sound = math.sqrt(gamma * r_specific * t_static_k)
    velocity = mach * speed_of_sound

    area_ratio: float | None = None
    if mach > 0:
        area_ratio = (1.0 / mach) * (((2.0 / gp1) * t0_t) ** (gp1 / (2.0 * gm1)))

    if mach < 0.3:
        regime = "incompressible_subsonic"
    elif mach < 0.8:
        regime = "compressible_subsonic"
    elif mach <= 1.2:
        regime = "transonic"
    elif mach < 5.0:
        regime = "supersonic"
    else:
        regime = "hypersonic"

    return {
        "mach": mach,
        "gamma": gamma,
        "speed_of_sound_m_s": round(speed_of_sound, 4),
        "flow_velocity_m_s": round(velocity, 4),
        "stagnation_to_static_temp_ratio": round(t0_t, 6),
        "stagnation_to_static_pressure_ratio": round(p0_p, 6),
        "stagnation_to_static_density_ratio": round(rho0_rho, 6),
        "stagnation_temperature_k": round(t_static_k * t0_t, 4),
        "area_to_throat_ratio_a_astar": round(area_ratio, 6) if area_ratio is not None else None,
        "diagnostics": {
            "status": "WARN" if regime in ("transonic", "hypersonic") else "OK",
            "regime": regime,
            "physical_bounds_ok": True,
            "warnings": (
                ["Hypersonic regime (M >= 5): calorically perfect gas assumption (constant gamma) degrades due to vibrational excitation/dissociation."]
                if regime == "hypersonic"
                else (
                    ["Transonic regime (0.8 <= M <= 1.2): shock waves and wave drag dominate; isentropic relations hold only upstream of shocks."]
                    if regime == "transonic"
                    else []
                )
            ),
            "recommendations": [],
        },
    }


def _iso5167_orifice_cd(beta: float, re_d: float, d_pipe_m: float, tapping: str) -> float:
    """Reader-Harris/Gallagher (ISO 5167-2) orifice plate discharge coefficient C."""
    re_eff = max(re_d, 100.0)
    d_mm = d_pipe_m * 1000.0
    if tapping == "corner":
        l1 = 0.0
        l2p = 0.0
    elif tapping == "flange":
        l1 = 25.4 / d_mm
        l2p = 25.4 / d_mm
    else:  # d_d2 (D and D/2)
        l1 = 1.0
        l2p = 0.47

    a_term = (19000.0 * beta / re_eff) ** 0.8
    m2p = (2.0 * l2p) / (1.0 - beta)
    c = (
        0.5961
        + 0.0261 * (beta**2)
        - 0.216 * (beta**8)
        + 0.000521 * ((1e6 * beta / re_eff) ** 0.7)
        + (0.0188 + 0.0063 * a_term) * (beta**3.5) * ((1e6 / re_eff) ** 0.3)
        + (0.043 + 0.080 * math.exp(-10.0 * l1) - 0.123 * math.exp(-7.0 * l1))
        * (1.0 - 0.11 * a_term)
        * ((beta**4) / (1.0 - beta**4))
        - 0.031 * (m2p - 0.8 * (m2p**1.1)) * (beta**1.3)
    )
    if d_mm < 71.12:
        c += 0.011 * (0.75 - beta) * (2.8 - d_mm / 25.4)
    return c


def _calc_orifice_venturi_flowmeter(params: dict[str, Any]) -> dict[str, Any]:
    d_pipe_m = _f(params, "pipe_diameter_m", 0.1)
    d_throat_m = _f(params, "throat_diameter_m", 0.05)
    delta_p_pa = _f(params, "delta_p_pa", 25000.0)
    rho = _f(params, "density_kg_m3", 998.2)
    meter_type = str(params.get("meter_type", "orifice")).strip().lower()
    tapping = str(params.get("tapping", "flange")).strip().lower()
    venturi_finish = str(params.get("venturi_finish", "machined")).strip().lower()
    fluid_phase = str(params.get("fluid_phase", "liquid")).strip().lower()
    mu_pa_s = params.get("viscosity_pa_s")
    p1_pa = params.get("upstream_pressure_pa")
    kappa = _f(params, "isentropic_exponent_kappa", 1.4)
    cd_override = params.get("discharge_coefficient")

    if d_pipe_m <= 0 or d_throat_m <= 0 or d_throat_m >= d_pipe_m:
        raise ToolError("Requires 0 < throat_diameter_m < pipe_diameter_m.")
    if delta_p_pa < 0 or rho <= 0:
        raise ToolError("Requires delta_p_pa >= 0 and density_kg_m3 > 0.")
    if meter_type not in ("orifice", "venturi"):
        raise ToolError(f"Unsupported meter_type {meter_type!r}; expected 'orifice' or 'venturi'.")
    if tapping not in ("corner", "flange", "d_d2"):
        raise ToolError(f"Unsupported tapping {tapping!r}; expected 'corner', 'flange', or 'd_d2'.")
    if fluid_phase not in ("liquid", "gas"):
        raise ToolError(f"Unsupported fluid_phase {fluid_phase!r}; expected 'liquid' or 'gas'.")
    if kappa <= 1.0:
        raise ToolError("isentropic_exponent_kappa must be > 1.0.")

    beta = d_throat_m / d_pipe_m
    area_throat = math.pi * (d_throat_m**2) / 4.0
    geom_factor = area_throat / math.sqrt(1.0 - beta**4)

    # Expansibility factor epsilon (ISO 5167-2 / 5167-4)
    dp_ratio: float | None = None
    if fluid_phase == "gas":
        if p1_pa is None:
            raise ToolError("upstream_pressure_pa is required when fluid_phase='gas' to compute ISO 5167 expansibility factor.")
        p1 = _f(params, "upstream_pressure_pa")
        if p1 <= 0 or delta_p_pa >= p1:
            raise ToolError("Requires upstream_pressure_pa > 0 and delta_p_pa < upstream_pressure_pa.")
        dp_ratio = delta_p_pa / p1
        tau = 1.0 - dp_ratio
        if meter_type == "orifice":
            eps = 1.0 - (0.351 + 0.256 * (beta**4) + 0.93 * (beta**8)) * (1.0 - tau ** (1.0 / kappa))
        else:
            b4 = beta**4
            t_exp = tau ** (2.0 / kappa)
            eps = math.sqrt(
                (kappa * t_exp / (kappa - 1.0))
                * ((1.0 - b4) / (1.0 - b4 * t_exp))
                * ((1.0 - tau ** ((kappa - 1.0) / kappa)) / (1.0 - tau))
            )
    else:
        eps = 1.0

    # Discharge coefficient C_d (Reader-Harris/Gallagher iterative for orifice, or ISO 5167-4 for Venturi)
    mu_val = _f(params, "viscosity_pa_s") if mu_pa_s is not None else None
    if mu_val is not None and mu_val <= 0:
        raise ToolError("viscosity_pa_s must be > 0.")

    iterations = 0
    if cd_override is not None:
        c_d = _f(params, "discharge_coefficient")
        if not (0.1 <= c_d <= 1.05):
            raise ToolError("discharge_coefficient must be in [0.1, 1.05].")
        cd_method = "user_override"
        m_dot_kg_s = c_d * eps * geom_factor * math.sqrt(2.0 * rho * delta_p_pa)
        re_d = (4.0 * m_dot_kg_s) / (math.pi * mu_val * d_pipe_m) if mu_val is not None else None
    elif meter_type == "venturi":
        venturi_cds = {"as_cast": 0.984, "machined": 0.995, "rough_welded": 0.985}
        if venturi_finish not in venturi_cds:
            raise ToolError(f"Unsupported venturi_finish {venturi_finish!r}; expected {list(venturi_cds.keys())}.")
        c_d = venturi_cds[venturi_finish]
        cd_method = f"iso5167_4_venturi_{venturi_finish}"
        m_dot_kg_s = c_d * eps * geom_factor * math.sqrt(2.0 * rho * delta_p_pa)
        re_d = (4.0 * m_dot_kg_s) / (math.pi * mu_val * d_pipe_m) if mu_val is not None else None
    else:
        mu_eff = mu_val if mu_val is not None else 1.002e-3
        c_d = 0.605
        m_dot_kg_s = c_d * eps * geom_factor * math.sqrt(2.0 * rho * delta_p_pa)
        re_d = (4.0 * m_dot_kg_s) / (math.pi * mu_eff * d_pipe_m)
        if delta_p_pa > 0:
            for it in range(1, 31):
                iterations = it
                c_new = _iso5167_orifice_cd(beta, re_d, d_pipe_m, tapping)
                m_new = c_new * eps * geom_factor * math.sqrt(2.0 * rho * delta_p_pa)
                re_new = (4.0 * m_new) / (math.pi * mu_eff * d_pipe_m)
                if abs(c_new - c_d) < 1e-9:
                    c_d, m_dot_kg_s, re_d = c_new, m_new, re_new
                    break
                c_d, m_dot_kg_s, re_d = c_new, m_new, re_new
        cd_method = f"iso5167_2_reader_harris_gallagher_{tapping}"

    q_m3_s = m_dot_kg_s / rho
    v_pipe = q_m3_s / (math.pi * (d_pipe_m**2) / 4.0)
    v_throat = q_m3_s / area_throat

    warnings: list[str] = []
    recs: list[str] = []
    if meter_type == "orifice":
        if not (0.10 <= beta <= 0.75):
            warnings.append(f"Beta ratio ({beta:.3f}) is outside ISO 5167-2 orifice range [0.10, 0.75].")
        if d_throat_m < 0.0125:
            warnings.append(f"Orifice bore d ({d_throat_m*1000:.2f} mm) is below ISO 5167-2 minimum (12.5 mm).")
        if not (0.05 <= d_pipe_m <= 1.0):
            warnings.append(f"Pipe diameter D ({d_pipe_m*1000:.1f} mm) is outside ISO 5167-2 range [50 mm, 1000 mm].")
        if re_d is not None and re_d < 5000.0 and delta_p_pa > 0:
            warnings.append(f"Pipe Reynolds number ({re_d:.0f}) is below ISO 5167-2 minimum (5000).")
        if mu_val is None:
            warnings.append("viscosity_pa_s omitted; Reader-Harris/Gallagher C_d iterated assuming water viscosity (1.002e-3 Pa·s).")
    else:
        if not (0.30 <= beta <= 0.75):
            warnings.append(f"Beta ratio ({beta:.3f}) is outside ISO 5167-4 Venturi range [0.30, 0.75].")
        if re_d is not None and re_d < 2e5 and delta_p_pa > 0:
            warnings.append(f"Pipe Reynolds number ({re_d:.0f}) is below ISO 5167-4 Venturi standard band (>= 2e5).")
    if dp_ratio is not None and dp_ratio > 0.25:
        warnings.append(f"Pressure ratio dP/p1 ({dp_ratio:.3f}) exceeds ISO 5167 limit of 0.25.")

    status = "WARN" if warnings else "OK"
    if warnings:
        recs.append("Verify ISO 5167-2 / ISO 5167-4 geometric and Reynolds applicability limits.")

    return {
        "meter_type": meter_type,
        "fluid_phase": fluid_phase,
        "beta_ratio": round(beta, 5),
        "discharge_coefficient": round(c_d, 6),
        "cd_method": cd_method,
        "expansibility_factor": round(eps, 6),
        "reynolds_number": round(re_d, 2) if re_d is not None else None,
        "solver_iterations": iterations,
        "volumetric_flow_m3_s": round(q_m3_s, 8),
        "volumetric_flow_l_min": round(q_m3_s * 60_000.0, 4),
        "mass_flow_kg_s": round(m_dot_kg_s, 6),
        "pipe_velocity_m_s": round(v_pipe, 4),
        "throat_velocity_m_s": round(v_throat, 4),
        "diagnostics": {
            "status": status,
            "regime": "outside_iso5167_limits" if warnings else "iso5167_applicable",
            "physical_bounds_ok": True,
            "warnings": warnings,
            "recommendations": recs,
        },
    }


def _calc_pump_affinity_power(params: dict[str, Any]) -> dict[str, Any]:
    flow_m3_s = _f(params, "flow_m3_s", 0.02)
    head_m = _f(params, "head_m", 30.0)
    rho = _f(params, "density_kg_m3", 998.2)
    eff = _f(params, "pump_efficiency", 0.75)
    speed_ratio = _f(params, "speed_ratio", 1.0)
    npsh_a = params.get("npsh_available_m")
    npsh_r = params.get("npsh_required_m")

    if flow_m3_s < 0 or head_m < 0 or rho <= 0 or not (0.05 <= eff <= 1.0) or speed_ratio <= 0:
        raise ToolError("Requires flow_m3_s >= 0, head_m >= 0, density_kg_m3 > 0, pump_efficiency in [0.05, 1.0], speed_ratio > 0.")

    q2 = flow_m3_s * speed_ratio
    h2 = head_m * (speed_ratio**2)
    p_hyd_w = rho * G_STD * q2 * h2
    p_shaft_w = p_hyd_w / eff

    warnings: list[str] = []
    recs: list[str] = []
    status = "OK"
    regime = "nominal"
    npsh_margin: float | None = None
    if npsh_a is not None and npsh_r is not None:
        npsh_margin = float(npsh_a) - float(npsh_r)
        if npsh_margin <= 0:
            status = "FAIL"
            regime = "cavitation"
            warnings.append(f"NPSHa ({npsh_a} m) <= NPSHr ({npsh_r} m): active cavitation predicted.")
            recs.append("Increase suction static head, lower fluid temperature, or reduce pump speed.")
        elif npsh_margin < 1.0:
            status = "WARN"
            regime = "low_npsh_margin"
            warnings.append(f"NPSH margin ({npsh_margin:.2f} m) is below 1.0 m safety allowance.")
            recs.append("Verify suction strainer losses and keep NPSHa >= NPSHr + 1.0 m.")

    return {
        "speed_ratio": speed_ratio,
        "scaled_flow_m3_s": round(q2, 6),
        "scaled_head_m": round(h2, 4),
        "hydraulic_power_kw": round(p_hyd_w / 1000.0, 4),
        "shaft_brake_power_kw": round(p_shaft_w / 1000.0, 4),
        "npsh_margin_m": round(npsh_margin, 3) if npsh_margin is not None else None,
        "diagnostics": {
            "status": status,
            "regime": regime,
            "physical_bounds_ok": status != "FAIL",
            "warnings": warnings,
            "recommendations": recs,
        },
    }


def _calc_euler_column_buckling(params: dict[str, Any]) -> dict[str, Any]:
    e_pa = _f(params, "youngs_modulus_pa", 200e9)
    i_m4 = _f(params, "moment_of_inertia_m4", 1.5e-6)
    length_m = _f(params, "length_m", 3.0)
    k_factor = _f(params, "effective_length_k", 1.0)
    applied_n = params.get("applied_load_n")
    area_m2 = params.get("area_m2")

    if e_pa <= 0 or i_m4 <= 0 or length_m <= 0 or k_factor <= 0:
        raise ToolError("youngs_modulus_pa, moment_of_inertia_m4, length_m, and effective_length_k must be > 0.")
    if area_m2 is not None and _f(params, "area_m2") <= 0:
        raise ToolError("area_m2 must be > 0.")
    if applied_n is not None and _f(params, "applied_load_n") < 0:
        raise ToolError("applied_load_n must be >= 0.")

    eff_len = k_factor * length_m
    p_cr = (math.pi**2 * e_pa * i_m4) / (eff_len**2)
    out: dict[str, Any] = {
        "effective_length_m": round(eff_len, 4),
        "critical_buckling_load_n": round(p_cr, 2),
        "critical_buckling_load_kn": round(p_cr / 1000.0, 4),
    }

    if area_m2 is not None and float(area_m2) > 0:
        a = float(area_m2)
        r_gyr = math.sqrt(i_m4 / a)
        slenderness = eff_len / r_gyr
        out["radius_of_gyration_m"] = round(r_gyr, 6)
        out["slenderness_ratio"] = round(slenderness, 2)
        out["critical_stress_mpa"] = round((p_cr / a) / 1e6, 3)

    status = "OK"
    regime = "stable"
    warnings: list[str] = []
    recs: list[str] = []
    safety_factor: float | None = None
    if applied_n is not None and float(applied_n) > 0:
        fos = p_cr / float(applied_n)
        safety_factor = round(fos, 3)
        out["buckling_safety_factor"] = safety_factor
        if fos < 1.0:
            status = "FAIL"
            regime = "buckling_failure"
            warnings.append(f"Applied axial load ({applied_n} N) exceeds Euler critical load ({p_cr:.1f} N).")
            recs.append("Increase section moment of inertia I, add mid-span bracing, or reduce effective length KL.")
        elif fos < 2.0:
            status = "WARN"
            regime = "low_buckling_margin"
            warnings.append(f"Buckling safety factor ({fos:.2f}) is below 2.0.")
            recs.append("Check inelastic Johnson/AISC column curve and target FoS >= 2.0.")

    out["diagnostics"] = {
        "status": status,
        "regime": regime,
        "physical_bounds_ok": status != "FAIL",
        "safety_margin": safety_factor,
        "warnings": warnings,
        "recommendations": recs,
    }
    return out


def _calc_stress_strain_von_mises(params: dict[str, Any]) -> dict[str, Any]:
    sx = _f(params, "sigma_x_mpa", 120.0)
    sy = _f(params, "sigma_y_mpa", 40.0)
    txy = _f(params, "tau_xy_mpa", 30.0)
    yield_mpa = _f(params, "yield_strength_mpa", 250.0)
    e_gpa = _f(params, "youngs_modulus_gpa", 200.0)
    nu = _f(params, "poissons_ratio", 0.3)
    stress_state = str(params.get("stress_state", "plane_stress")).strip().lower()

    if yield_mpa <= 0 or e_gpa <= 0:
        raise ToolError("yield_strength_mpa and youngs_modulus_gpa must be > 0.")
    if not (-1.0 < nu < 0.5):
        raise ToolError("poissons_ratio must satisfy -1.0 < nu < 0.5 for stable isotropic elasticity.")
    if stress_state not in ("plane_stress", "plane_strain"):
        raise ToolError(f"Unsupported stress_state {stress_state!r}; expected 'plane_stress' or 'plane_strain'.")

    avg = 0.5 * (sx + sy)
    rad = math.hypot(0.5 * (sx - sy), txy)
    s1 = avg + rad
    s2 = avg - rad
    tau_max = rad

    e_mpa = e_gpa * 1000.0
    g_gpa = e_gpa / (2.0 * (1.0 + nu))
    g_mpa = g_gpa * 1000.0
    gamma_xy = txy / g_mpa

    if stress_state == "plane_stress":
        sz = 0.0
        eps_x = (sx - nu * sy) / e_mpa
        eps_y = (sy - nu * sx) / e_mpa
        eps_z = -nu * (sx + sy) / e_mpa
    else:
        sz = nu * (sx + sy)
        eps_x = ((1.0 - nu * nu) * sx - nu * (1.0 + nu) * sy) / e_mpa
        eps_y = ((1.0 - nu * nu) * sy - nu * (1.0 + nu) * sx) / e_mpa
        eps_z = 0.0

    von_mises = math.sqrt(0.5 * ((s1 - s2) ** 2 + (s2 - sz) ** 2 + (sz - s1) ** 2))
    eps_avg = 0.5 * (eps_x + eps_y)
    eps_rad = math.hypot(0.5 * (eps_x - eps_y), 0.5 * gamma_xy)
    eps_1 = eps_avg + eps_rad
    eps_2 = eps_avg - eps_rad
    fos = yield_mpa / von_mises if von_mises > 0 else math.inf

    warnings: list[str] = []
    recs: list[str] = []
    if von_mises >= yield_mpa:
        status, regime = "FAIL", "plastic_yielding"
        warnings.append(f"von Mises stress ({von_mises:.2f} MPa) meets or exceeds yield strength ({yield_mpa:.2f} MPa); linear Hooke's law strains are invalid post-yield.")
        recs.append("Increase cross-sectional area or select a higher-yield alloy.")
    elif fos < 1.5:
        status, regime = "WARN", "low_yield_margin"
        warnings.append(f"Yield safety factor ({fos:.2f}) is below 1.5.")
        recs.append("Review fatigue/stress-concentration factors (K_t) and target FoS >= 1.5.")
    else:
        status, regime = "OK", "elastic"

    if nu < 0.0:
        if status == "OK":
            status = "WARN"
        warnings.append(f"Negative Poisson's ratio (nu={nu}) represents an auxetic metamaterial.")

    return {
        "stress_state": stress_state,
        "poissons_ratio": nu,
        "shear_modulus_gpa": round(g_gpa, 4),
        "principal_sigma1_mpa": round(s1, 4),
        "principal_sigma2_mpa": round(s2, 4),
        "sigma_z_mpa": round(sz, 4),
        "max_in_plane_shear_mpa": round(tau_max, 4),
        "von_mises_mpa": round(von_mises, 4),
        "yield_safety_factor": round(fos, 4) if math.isfinite(fos) else None,
        "strain_x": float(f"{eps_x:.6e}"),
        "strain_y": float(f"{eps_y:.6e}"),
        "strain_z": float(f"{eps_z:.6e}"),
        "shear_strain_xy": float(f"{gamma_xy:.6e}"),
        "principal_strain_1": float(f"{eps_1:.6e}"),
        "principal_strain_2": float(f"{eps_2:.6e}"),
        "diagnostics": {
            "status": status,
            "regime": regime,
            "physical_bounds_ok": status != "FAIL",
            "safety_margin": round(fos, 3) if math.isfinite(fos) else None,
            "warnings": warnings,
            "recommendations": recs,
        },
    }


def _calc_rotational_mechanics(params: dict[str, Any]) -> dict[str, Any]:
    torque_nm = _f(params, "torque_nm", 50.0)
    rpm = _f(params, "rpm", 1500.0)
    inertia = _f(params, "moment_of_inertia_kg_m2", 0.25)
    radius_m = _f(params, "radius_m", 0.15)

    if rpm < 0 or inertia < 0 or radius_m < 0:
        raise ToolError("rpm, moment_of_inertia_kg_m2, and radius_m must be >= 0.")

    omega = (2.0 * math.pi * rpm) / 60.0
    power_w = torque_nm * omega
    ke_j = 0.5 * inertia * omega * omega
    rim_speed = omega * radius_m
    return {
        "angular_velocity_rad_s": round(omega, 6),
        "power_w": round(power_w, 4),
        "power_kw": round(power_w / 1000.0, 6),
        "power_hp_mechanical": round(power_w / 745.6998715822702, 6),
        "rotational_kinetic_energy_j": round(ke_j, 4),
        "rim_tangential_speed_m_s": round(rim_speed, 4),
    }


def _calc_radioactive_decay_shielding(params: dict[str, Any]) -> dict[str, Any]:
    a0 = _f(params, "initial_activity_bq", 1.0e6)
    elapsed_s = _f(params, "elapsed_time_s", 86400.0)
    half_life_s = params.get("half_life_s")
    nuclide = params.get("nuclide")

    if a0 < 0 or elapsed_s < 0:
        raise ToolError("initial_activity_bq and elapsed_time_s must be >= 0.")

    resolved_nuclide: str | None = None
    if half_life_s is None and nuclide:
        from toolbox24_mcp.engines.datasets import _IAEA_NUCLIDES

        for k, v in _IAEA_NUCLIDES.items():
            if k.lower() == str(nuclide).strip().lower():
                half_life_s = float(v["half_life_s"])
                resolved_nuclide = k
                break
        if half_life_s is None:
            raise ToolError(f"Unknown IAEA nuclide {nuclide!r}. Pass explicit 'half_life_s' or a valid nuclide key.")
    t_half = float(half_life_s) if half_life_s is not None else 1.663e8
    if t_half <= 0:
        raise ToolError("half_life_s must be > 0.")

    lam = math.log(2.0) / t_half
    remaining_frac = 0.5 ** (elapsed_s / t_half)
    a_t = a0 * remaining_frac

    out: dict[str, Any] = {
        "nuclide": resolved_nuclide,
        "half_life_s": t_half,
        "decay_constant_s_inv": float(f"{lam:.6e}"),
        "elapsed_half_lives": round(elapsed_s / t_half, 6),
        "remaining_fraction": float(f"{remaining_frac:.8g}"),
        "activity_bq": float(f"{a_t:.8g}"),
    }

    shield_cm = params.get("shield_thickness_cm")
    hvl_cm = params.get("hvl_cm")
    if shield_cm is not None and hvl_cm is not None:
        x = float(shield_cm)
        hvl = float(hvl_cm)
        if x < 0 or hvl <= 0:
            raise ToolError("shield_thickness_cm must be >= 0 and hvl_cm > 0.")
        trans = 0.5 ** (x / hvl)
        out["shield_transmission_factor"] = float(f"{trans:.6e}")
        out["shielded_activity_equivalent_bq"] = float(f"{a_t * trans:.8g}")
    return out


def _calc_arrhenius_reaction_rate(params: dict[str, Any]) -> dict[str, Any]:
    pre_exp = _f(params, "pre_exponential_a", 1.0e13)
    ea_kj_mol = _f(params, "activation_energy_kj_mol", 75.0)
    t1_k = _f(params, "temperature_k", 298.15)
    t2_k = params.get("temperature_2_k")

    if pre_exp <= 0 or ea_kj_mol < 0 or t1_k <= 0:
        raise ToolError("Requires pre_exponential_a > 0, activation_energy_kj_mol >= 0, temperature_k > 0.")

    ea_j = ea_kj_mol * 1000.0
    exp_arg = -ea_j / (R_GAS * t1_k)
    k1 = pre_exp * math.exp(max(exp_arg, -700.0))
    out: dict[str, Any] = {
        "temperature_k": t1_k,
        "activation_energy_kj_mol": ea_kj_mol,
        "rate_constant_k1": float(f"{k1:.6e}"),
    }
    if t2_k is not None:
        t2 = float(t2_k)
        if t2 <= 0:
            raise ToolError("temperature_2_k must be > 0.")
        ln_ratio = (ea_j / R_GAS) * ((1.0 / t1_k) - (1.0 / t2))
        ratio = math.exp(max(min(ln_ratio, 700.0), -700.0))
        out["temperature_2_k"] = t2
        out["rate_ratio_k2_over_k1"] = float(f"{ratio:.6e}")
        out["rate_constant_k2"] = float(f"{k1 * ratio:.6e}")
    return out


def _calc_ph_buffer(params: dict[str, Any]) -> dict[str, Any]:
    if "pka" in params and params["pka"] is not None:
        pka = _f(params, "pka")
        base_m = _f(params, "base_molarity", 0.1)
        acid_m = _f(params, "acid_molarity", 0.1)
        if base_m <= 0 or acid_m <= 0:
            raise ToolError("base_molarity and acid_molarity must be > 0.")
        ph = pka + math.log10(base_m / acid_m)
        poh = 14.0 - ph
        ratio = base_m / acid_m
        outside_buffer = ratio < 0.1 or ratio > 10.0
        return {
            "mode": "henderson_hasselbalch",
            "pka": pka,
            "base_to_acid_ratio": round(ratio, 6),
            "ph": round(ph, 4),
            "poh": round(poh, 4),
            "h_plus_molarity": float(f"{10.0 ** (-ph):.6e}"),
            "diagnostics": {
                "status": "WARN" if outside_buffer else "OK",
                "regime": "outside_effective_buffer_zone" if outside_buffer else "effective_buffer_zone",
                "physical_bounds_ok": True,
                "warnings": (
                    ["[A-]/[HA] ratio is outside [0.1, 10] (pKa +/- 1); buffer capacity is weak."]
                    if outside_buffer
                    else []
                ),
                "recommendations": [],
            },
        }

    h_m = _f(params, "h_plus_molarity", 1.0e-7)
    if h_m <= 0:
        raise ToolError("h_plus_molarity must be > 0.")
    ph = -math.log10(h_m)
    poh = 14.0 - ph
    return {
        "mode": "direct_concentration",
        "h_plus_molarity": h_m,
        "oh_minus_molarity": float(f"{10.0 ** (-poh):.6e}"),
        "ph": round(ph, 4),
        "poh": round(poh, 4),
        "classification": "acidic" if ph < 6.95 else ("basic" if ph > 7.05 else "neutral"),
    }


def _calc_optics_snell_thin_lens(params: dict[str, Any]) -> dict[str, Any]:
    mode = str(params.get("mode", "snell")).strip().lower()
    if mode == "thin_lens":
        f = _f(params, "focal_length_m", 0.1)
        do = _f(params, "object_distance_m", 0.3)
        if f == 0 or do == 0:
            raise ToolError("focal_length_m and object_distance_m must be non-zero.")
        inv_di = (1.0 / f) - (1.0 / do)
        if abs(inv_di) < 1e-12:
            return {"mode": "thin_lens", "image_distance_m": None, "image_type": "at_infinity"}
        di = 1.0 / inv_di
        mag = -di / do
        return {
            "mode": "thin_lens",
            "focal_length_m": f,
            "object_distance_m": do,
            "image_distance_m": round(di, 6),
            "magnification": round(mag, 6),
            "image_type": "real_inverted" if di > 0 else "virtual_upright",
        }

    n1 = _f(params, "n1", 1.0)
    n2 = _f(params, "n2", 1.5168)
    theta1_deg = _f(params, "incident_angle_deg", 30.0)
    if n1 <= 0 or n2 <= 0 or not (0.0 <= theta1_deg <= 90.0):
        raise ToolError("Requires n1 > 0, n2 > 0, and incident_angle_deg in [0, 90].")

    sin_t2 = (n1 / n2) * math.sin(math.radians(theta1_deg))
    crit_deg = math.degrees(math.asin(n2 / n1)) if n1 > n2 else None
    if sin_t2 > 1.0:
        return {
            "mode": "snell",
            "n1": n1,
            "n2": n2,
            "incident_angle_deg": theta1_deg,
            "total_internal_reflection": True,
            "critical_angle_deg": round(crit_deg, 4) if crit_deg is not None else None,
            "refracted_angle_deg": None,
        }
    theta2_deg = math.degrees(math.asin(sin_t2))
    return {
        "mode": "snell",
        "n1": n1,
        "n2": n2,
        "incident_angle_deg": theta1_deg,
        "refracted_angle_deg": round(theta2_deg, 5),
        "total_internal_reflection": False,
        "critical_angle_deg": round(crit_deg, 4) if crit_deg is not None else None,
    }


def _calc_blackbody_planck_wien(params: dict[str, Any]) -> dict[str, Any]:
    t_k = _f(params, "temperature_k", 5778.0)
    emissivity = _f(params, "emissivity", 1.0)
    wavelength_nm = params.get("wavelength_nm")

    if t_k <= 0 or not (0.0 < emissivity <= 1.0):
        raise ToolError("Requires temperature_k > 0 and emissivity in (0, 1].")

    exitance = emissivity * SIGMA_SB * (t_k**4)
    wien_m = WIEN_B / t_k
    out: dict[str, Any] = {
        "temperature_k": t_k,
        "emissivity": emissivity,
        "emissivity_assumption": "graybody_constant_emissivity" if emissivity < 1.0 else "ideal_blackbody",
        "radiant_exitance_w_m2": float(f"{exitance:.6e}"),
        "wien_peak_wavelength_nm": round(wien_m * 1e9, 3),
        "wien_peak_wavelength_um": round(wien_m * 1e6, 6),
    }

    if wavelength_nm is not None:
        lam_nm = _f(params, "wavelength_nm")
        lam_m = lam_nm * 1e-9
        if lam_m <= 0:
            raise ToolError("wavelength_nm must be > 0.")
        x = (PLANCK_H * SPEED_OF_LIGHT) / (lam_m * BOLTZMANN_K * t_k)
        if x > 700.0:
            b_lam = 0.0
        else:
            b_lam = (2.0 * PLANCK_H * (SPEED_OF_LIGHT**2)) / ((lam_m**5) * math.expm1(x))
        emitted_lam = emissivity * b_lam
        out["wavelength_nm"] = lam_nm
        out["blackbody_spectral_radiance_w_sr_m3"] = float(f"{b_lam:.6e}")
        out["spectral_radiance_w_sr_m3"] = float(f"{emitted_lam:.6e}")
        out["spectral_exitance_w_m3"] = float(f"{math.pi * emitted_lam:.6e}")

    warnings: list[str] = []
    if emissivity < 1.0 and wavelength_nm is not None:
        warnings.append("Graybody approximation applied: spectral radiance scaled by constant emissivity.")
    if t_k < 1.0 or t_k > 1e5:
        warnings.append(f"Extreme temperature ({t_k} K): verify continuum thermal equilibrium assumptions.")
    out["diagnostics"] = {
        "status": "WARN" if (t_k < 1.0 or t_k > 1e5) else "OK",
        "regime": "graybody" if emissivity < 1.0 else "ideal_blackbody",
        "physical_bounds_ok": True,
        "warnings": warnings,
        "recommendations": [],
    }
    return out


def _calc_pid_filter_control(params: dict[str, Any]) -> dict[str, Any]:
    mode = str(params.get("mode", "pid_zn")).strip().lower()
    if mode == "butterworth":
        f_hz = _f(params, "frequency_hz", 2000.0)
        fc_hz = _f(params, "cutoff_hz", 1000.0)
        order = max(1, min(12, int(params.get("order", 2))))
        if f_hz < 0 or fc_hz <= 0:
            raise ToolError("Requires frequency_hz >= 0 and cutoff_hz > 0.")
        mag = 1.0 / math.sqrt(1.0 + (f_hz / fc_hz) ** (2 * order))
        db = 20.0 * math.log10(max(mag, 1e-30))
        return {
            "mode": "butterworth",
            "order": order,
            "frequency_hz": f_hz,
            "cutoff_hz": fc_hz,
            "magnitude_ratio": round(mag, 6),
            "attenuation_db": round(db, 4),
            "rolloff_db_per_decade": -20 * order,
        }

    ku = _f(params, "ultimate_gain_ku", 4.0)
    tu = _f(params, "ultimate_period_tu_s", 2.0)
    controller = str(params.get("controller", "pid")).strip().lower()
    if ku <= 0 or tu <= 0:
        raise ToolError("ultimate_gain_ku and ultimate_period_tu_s must be > 0.")

    if controller == "p":
        kp, ti, td = 0.5 * ku, math.inf, 0.0
    elif controller == "pi":
        kp, ti, td = 0.45 * ku, tu / 1.2, 0.0
    elif controller == "pid":
        kp, ti, td = 0.6 * ku, 0.5 * tu, 0.125 * tu
    else:
        raise ToolError(f"Unsupported controller {controller!r}; expected 'p', 'pi', or 'pid'.")

    ki = (kp / ti) if math.isfinite(ti) and ti > 0 else 0.0
    kd = kp * td
    return {
        "mode": "pid_zn",
        "controller": controller.upper(),
        "kp": round(kp, 6),
        "ti_s": round(ti, 6) if math.isfinite(ti) else None,
        "td_s": round(td, 6),
        "ki": round(ki, 6),
        "kd": round(kd, 6),
    }


def _calc_batch_unit_converter(params: dict[str, Any], context: dict[str, Any] | None) -> dict[str, Any]:
    """Execute a heterogeneous batch of up to 100 physical unit conversions."""
    from toolbox24_mcp.engines import units
    from toolbox24_mcp.index.search import CatalogIndex

    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise ToolError("Parameter 'items' must be a non-empty list of {value, from_unit, to_unit, category?} objects.")
    precision = int(params.get("precision", 8))
    include_proof = bool(params.get("include_proof", True))

    ctx = context or {}
    idx = ctx.get("index")
    active_cats = ctx.get("active_categories")
    pair_mode = str(ctx.get("inactive_pair_mode", "hub_fallback"))

    if isinstance(idx, CatalogIndex):
        return units.convert_units_batch(
            items=items,
            precision=precision,
            include_proof=include_proof,
            index=idx,
            active_categories=active_cats,
            inactive_pair_mode=pair_mode,
        )

    with CatalogIndex() as tmp_idx:
        return units.convert_units_batch(
            items=items,
            precision=precision,
            include_proof=include_proof,
            index=tmp_idx,
            active_categories=active_cats,
            inactive_pair_mode=pair_mode,
        )


_HANDLERS = {
    "heat-exchanger-lmtd-calculator": _calc_heat_exchanger_lmtd,
    "psychrometric-moist-air-calculator": _calc_psychrometric_moist_air,
    "isentropic-compressible-flow-calculator": _calc_isentropic_compressible_flow,
    "orifice-venturi-flowmeter-calculator": _calc_orifice_venturi_flowmeter,
    "pump-affinity-power-calculator": _calc_pump_affinity_power,
    "euler-column-buckling-calculator": _calc_euler_column_buckling,
    "stress-strain-von-mises-calculator": _calc_stress_strain_von_mises,
    "rotational-mechanics-torque-power-calculator": _calc_rotational_mechanics,
    "radioactive-decay-shielding-calculator": _calc_radioactive_decay_shielding,
    "arrhenius-reaction-rate-calculator": _calc_arrhenius_reaction_rate,
    "ph-buffer-henderson-hasselbalch-calculator": _calc_ph_buffer,
    "optics-snell-thin-lens-calculator": _calc_optics_snell_thin_lens,
    "blackbody-planck-wien-calculator": _calc_blackbody_planck_wien,
    "pid-filter-control-calculator": _calc_pid_filter_control,
}


def execute(func_name: str, params: dict[str, Any], *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    if func_name == "batch-unit-converter":
        return _calc_batch_unit_converter(params, context)
    handler = _HANDLERS.get(func_name)
    if handler is None:
        raise ToolError(f"Unknown engineering_science calculator: {func_name!r}.")
    return handler(params)

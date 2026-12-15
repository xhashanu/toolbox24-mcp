"""Structured engineering judgment & physical-bounds diagnostics for bridges and calculators."""

from __future__ import annotations

import math
from typing import Any

SPEED_OF_LIGHT_M_S = 299_792_458.0

# Standard ASME B36.10M Schedule 40 internal diameters (mm) for quick next-NPS hints
_SCH40_ID_MM: tuple[tuple[str, float], ...] = (
    ("1/2", 15.80),
    ("3/4", 20.93),
    ("1", 26.64),
    ("1-1/2", 40.89),
    ("2", 52.50),
    ("3", 77.93),
    ("4", 102.26),
    ("6", 154.05),
    ("8", 202.72),
    ("10", 254.51),
    ("12", 303.23),
    ("16", 381.00),
    ("20", 477.82),
    ("24", 574.65),
)

# Categories where strictly positive (>= 0) physical magnitudes are expected in SI
_NON_NEGATIVE_SI_CATEGORIES: frozenset[str] = frozenset(
    {
        "length",
        "weight",
        "area",
        "volume",
        "volume-dry",
        "volume-lumber",
        "density",
        "specific-volume",
        "electric-resistance",
        "electric-conductance",
        "electric-resistivity",
        "electric-conductivity",
        "electrostatic-capacitance",
        "inductance",
        "frequency",
        "viscosity-dynamic",
        "viscosity-kinematic",
        "surface-tension",
        "thermal-conductivity",
        "specific-heat-capacity",
        "radiation-absorbed-dose",
        "radiation-equivalent-dose",
        "radiation-dose-rate",
        "radiation-activity",
        "radiation-exposure",
        "luminance",
        "luminous-intensity",
        "illumination",
    }
)


def recommend_next_nps_sch40(flow_m3_s: float, max_velocity_m_s: float = 2.5) -> str | None:
    """Suggest the smallest ASME B36.10M Schedule 40 NPS keeping velocity <= max_velocity_m_s."""
    if flow_m3_s <= 0 or max_velocity_m_s <= 0:
        return None
    min_id_mm = math.sqrt((4.0 * flow_m3_s) / (math.pi * max_velocity_m_s)) * 1000.0
    for nps, id_mm in _SCH40_ID_MM:
        if id_mm >= min_id_mm:
            return f"NPS {nps}\" Sch 40 (ID {id_mm:.1f} mm)"
    return "NPS > 24\" (custom header sizing required)"


def evaluate_reynolds(re_num: float) -> dict[str, Any]:
    """Classify pipe-flow Reynolds number regime."""
    if not math.isfinite(re_num) or re_num < 0:
        return {
            "status": "FAIL",
            "regime": "invalid",
            "physical_bounds_ok": False,
            "warnings": ["Reynolds number must be finite and non-negative."],
            "recommendations": ["Verify density, velocity, diameter, and dynamic viscosity > 0."],
        }
    if re_num < 2300.0:
        return {
            "status": "OK",
            "regime": "laminar",
            "physical_bounds_ok": True,
            "warnings": [],
            "recommendations": ["Hagen-Poiseuille relation (f = 64/Re) applies for fully developed laminar pipe flow."],
        }
    if re_num < 4000.0:
        return {
            "status": "WARN",
            "regime": "transitional",
            "physical_bounds_ok": True,
            "warnings": ["Flow lies in the laminar-to-turbulent transition zone (2300 <= Re < 4000); friction factor is sensitive to inlet disturbances."],
            "recommendations": ["Design conservatively using turbulent friction factor or adjust pipe diameter to exit the transition band."],
        }
    return {
        "status": "OK",
        "regime": "turbulent",
        "physical_bounds_ok": True,
        "warnings": [],
        "recommendations": ["Use Colebrook-White / Darcy-Weisbach equation (execute_tool 'darcy-weisbach-drop') for head-loss sizing."],
    }


def evaluate_voltage_drop(drop_pct: float, area_mm2: float) -> dict[str, Any]:
    """Evaluate branch (3%) and feeder (5%) voltage-drop guidelines."""
    warnings: list[str] = []
    recs: list[str] = []
    status = "OK"
    regime = "within_branch_limit"
    margin = round(3.0 / drop_pct, 3) if drop_pct > 0 else None

    if drop_pct < 0 or not math.isfinite(drop_pct):
        return {
            "status": "FAIL",
            "regime": "invalid",
            "physical_bounds_ok": False,
            "warnings": ["Computed voltage drop must be finite and non-negative."],
            "recommendations": ["Check current, conductor length, voltage, and cross-sectional area > 0."],
        }
    if drop_pct > 5.0:
        status = "FAIL"
        regime = "exceeds_feeder_limit"
        warnings.append(f"Voltage drop ({drop_pct:.2f}%) exceeds 5% combined feeder+branch guideline.")
        recs.append(
            f"Increase conductor cross-section above {area_mm2 * (drop_pct / 3.0):.2f} mm² (use 'awg-ampacity-lookup') or raise supply voltage."
        )
    elif drop_pct > 3.0:
        status = "WARN"
        regime = "exceeds_branch_limit"
        warnings.append(f"Voltage drop ({drop_pct:.2f}%) exceeds 3% branch-circuit guideline (within 5% total feeder limit).")
        recs.append(
            f"Upsize conductor to >= {area_mm2 * (drop_pct / 3.0):.2f} mm² to stay under 3% branch drop."
        )
    return {
        "status": status,
        "regime": regime,
        "physical_bounds_ok": True,
        "safety_margin": margin,
        "warnings": warnings,
        "recommendations": recs,
    }


def evaluate_4_20ma(ma: float) -> dict[str, Any]:
    """Evaluate 4-20 mA instrumentation loop against NAMUR NE43 fault bands."""
    if ma < 3.6:
        return {
            "status": "FAIL",
            "regime": "namur_ne43_under_range_fault",
            "physical_bounds_ok": ma >= 0.0,
            "warnings": [f"Loop current {ma:.3f} mA is below NAMUR NE43 low-fault threshold (3.6 mA); open circuit or sensor failure likely."],
            "recommendations": ["Inspect loop wiring, 24 VDC loop supply, and transmitter zero calibration."],
        }
    if ma > 21.0:
        return {
            "status": "FAIL",
            "regime": "namur_ne43_over_range_fault",
            "physical_bounds_ok": True,
            "warnings": [f"Loop current {ma:.3f} mA exceeds NAMUR NE43 high-fault threshold (21.0 mA); transmitter saturated or faulted."],
            "recommendations": ["Verify process range (URV) and check for short-circuit or over-range sensor condition."],
        }
    if ma < 3.8 or ma > 20.5:
        return {
            "status": "WARN",
            "regime": "namur_ne43_margin_band",
            "physical_bounds_ok": True,
            "warnings": [f"Loop current {ma:.3f} mA is outside nominal 4-20 mA span (near NAMUR NE43 saturation band)."],
            "recommendations": ["Confirm transmitter LRV/URV span calibration."],
        }
    return {
        "status": "OK",
        "regime": "nominal_4_20ma_span",
        "physical_bounds_ok": True,
        "warnings": [],
        "recommendations": [],
    }


def evaluate_bridge(
    category_slug: str,
    bridge_id: str,
    val_in_base: float,
    target_si: float,
    preset_val: float,
) -> dict[str, Any]:
    """Produce structured EngineeringDiagnostics for any of the 78 Engineering Bridges."""
    warnings: list[str] = []
    recs: list[str] = []
    status = "OK"
    regime = "nominal"
    bounds_ok = True
    safety_margin: float | None = None

    if not math.isfinite(val_in_base) or not math.isfinite(target_si):
        return {
            "status": "FAIL",
            "regime": "non_finite",
            "physical_bounds_ok": False,
            "warnings": ["Result is non-finite (overflow or NaN)."],
            "recommendations": ["Check input magnitude and preset parameter bounds."],
        }

    # 1. Thermodynamics / Temperature bounds
    if category_slug == "temperature":
        # Temperature base unit in catalog is Kelvin or Celsius; check absolute zero
        if val_in_base < -273.15:
            status = "FAIL"
            regime = "sub_absolute_zero"
            bounds_ok = False
            warnings.append("Input temperature is below absolute zero (0 K / -273.15 °C).")
            recs.append("Ensure absolute temperature >= 0 K (-273.15 °C).")
        elif val_in_base < -150.0:
            regime = "cryogenic"
        elif val_in_base > 374.0:
            regime = "high_temperature"

    # 2. Pressure bounds (absolute vacuum check)
    elif category_slug == "pressure":
        if val_in_base < 0.0:
            status = "FAIL"
            regime = "negative_absolute_pressure"
            bounds_ok = False
            warnings.append(f"Absolute pressure ({val_in_base:.4g} Pa) is below perfect vacuum (0 Pa).")
            recs.append("Use gauge pressure ('psig'/'barg'/'kPag') for vacuum readings >= -101.325 kPa gauge.")
        elif val_in_base > 1e8:
            status = "WARN"
            regime = "ultra_high_pressure"
            warnings.append("Pressure exceeds 100 MPa (1000 bar); verify ASME BPVC Section VIII Div. 3 high-pressure vessel rating.")

    # 3. Speed / Relativity checks
    elif category_slug == "speed":
        if abs(val_in_base) >= SPEED_OF_LIGHT_M_S:
            status = "FAIL"
            regime = "superluminal_unphysical"
            bounds_ok = False
            warnings.append(f"Speed ({val_in_base:.6g} m/s) meets or exceeds speed of light c ({SPEED_OF_LIGHT_M_S:.0f} m/s).")
            recs.append("Verify input units; classical kinematics is invalid for v >= c.")
        elif abs(val_in_base) > 0.1 * SPEED_OF_LIGHT_M_S:
            status = "WARN"
            regime = "relativistic"
            warnings.append("Speed exceeds 0.1c; Lorentz factor corrections are required beyond classical Newtonian equations.")
        elif abs(val_in_base) > 343.0:
            regime = "supersonic_in_air"
        else:
            regime = "subsonic"

    # 4. Pipeline pressure gradient & flow checks
    elif category_slug == "pressure-gradient":
        if val_in_base > 400.0:
            status = "WARN"
            regime = "high_friction_gradient"
            warnings.append(f"Pressure gradient ({val_in_base:.1f} Pa/m) exceeds typical 400 Pa/m liquid piping guideline.")
            recs.append("Evaluate larger nominal pipe diameter with execute_tool('darcy-weisbach-drop').")
    elif category_slug in ("flow", "flow-mass"):
        if val_in_base < 0.0:
            status = "FAIL"
            regime = "negative_flow"
            bounds_ok = False
            warnings.append("Flow rate must be non-negative.")

    # 5. Radiation / ICRP dosimetry thresholds
    elif category_slug == "radiation-equivalent-dose":
        if val_in_base < 0.0:
            status = "FAIL"
            regime = "invalid"
            bounds_ok = False
            warnings.append("Radiation equivalent dose cannot be negative.")
        elif val_in_base >= 0.1:  # >= 100 mSv
            status = "FAIL"
            regime = "acute_deterministic_hazard"
            warnings.append(f"Equivalent dose ({val_in_base * 1000:.2f} mSv) >= 100 mSv deterministic/acute threshold (ICRP 103).")
            recs.append("Apply ALARA shielding, distance, and immediate radiological protection controls.")
        elif val_in_base >= 0.02:  # >= 20 mSv
            status = "WARN"
            regime = "exceeds_occupational_annual_limit"
            safety_margin = round(0.02 / val_in_base, 3)
            warnings.append(f"Equivalent dose ({val_in_base * 1000:.2f} mSv) exceeds ICRP 20 mSv/yr occupational limit.")
        elif val_in_base >= 0.001:  # >= 1 mSv
            status = "WARN"
            regime = "exceeds_public_annual_limit"
            safety_margin = round(0.001 / val_in_base, 3)
            warnings.append(f"Equivalent dose ({val_in_base * 1000:.2f} mSv) exceeds ICRP 1 mSv/yr public limit.")

    # 6. Acoustic SPL checks
    elif category_slug == "sound":
        if val_in_base >= 120.0:
            status = "FAIL"
            regime = "pain_threshold_hazard"
            warnings.append(f"Sound level ({val_in_base:.1f} dB) exceeds 120 dB immediate hearing damage threshold.")
        elif val_in_base >= 85.0:
            status = "WARN"
            regime = "occupational_hearing_protection"
            warnings.append(f"Sound level ({val_in_base:.1f} dB) exceeds 85 dB NIOSH/OSHA 8-hour TWA action level.")
            recs.append("Hearing protection required for sustained exposure.")

    # 7. Generic non-negative physical magnitude check
    elif category_slug in _NON_NEGATIVE_SI_CATEGORIES and val_in_base < 0.0:
        status = "FAIL"
        regime = "negative_magnitude"
        bounds_ok = False
        warnings.append(f"Physical quantity '{category_slug}' cannot be negative ({val_in_base:.6g}).")
        recs.append("Provide a non-negative physical input magnitude.")

    if preset_val <= 0.0 and category_slug in ("density", "flow", "flow-mass", "thermal-conductivity"):
        status = "WARN" if status == "OK" else status
        warnings.append(f"Non-positive engineering parameter ({preset_val}) may be unphysical for '{bridge_id}'.")

    out: dict[str, Any] = {
        "status": status,
        "regime": regime,
        "physical_bounds_ok": bounds_ok,
        "warnings": warnings,
        "recommendations": recs,
    }
    if safety_margin is not None:
        out["safety_margin"] = safety_margin
    return out

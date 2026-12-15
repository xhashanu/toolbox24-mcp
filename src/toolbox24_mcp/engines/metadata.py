"""Authoritative formula references, applicability limits, verification cases, and precision provenance."""

from __future__ import annotations

from typing import Any

# Applicability limits & assumptions keyed by tool_id (or prefix for bridges/utilities)
APPLICABILITY_LIMITS: dict[str, dict[str, Any]] = {
    "heat-exchanger-lmtd-calculator": {
        "domain": "t > -273.15 C; overall_u_w_m2k > 0; 0 < F_t <= 1; delta_t1 > 0 and delta_t2 > 0",
        "assumptions": "Constant overall heat transfer coefficient U, steady-state, no phase-change latent heat unless isothermal stream.",
    },
    "psychrometric-moist-air-calculator": {
        "domain": "-60 <= dry_bulb_c <= 100; 0 < RH <= 100; pressure_pa > 0",
        "assumptions": "Ideal-gas mixture; Stull (2011) wet-bulb fit calibrated at 101.325 kPa.",
    },
    "isentropic-compressible-flow-calculator": {
        "domain": "mach >= 0; gamma > 1.0; static_temperature_k > 0",
        "assumptions": "1D adiabatic, frictionless, calorically perfect ideal gas (constant gamma; degrades for M >= 5 or across shocks).",
    },
    "orifice-venturi-flowmeter-calculator": {
        "domain": "Orifice: 0.10 <= beta <= 0.75, d >= 12.5 mm, 50 mm <= D <= 1000 mm, Re_D >= 5000; Venturi: 0.30 <= beta <= 0.75, Re_D >= 2e5; dP/p1 <= 0.25",
        "assumptions": "Steady, single-phase, fully developed Newtonian flow per ISO 5167-2 / ISO 5167-4.",
    },
    "pump-affinity-power-calculator": {
        "domain": "flow >= 0; head >= 0; density > 0; 0.05 <= efficiency <= 1.0; speed_ratio > 0",
        "assumptions": "Constant efficiency affinity scaling (valid for moderate speed changes ~ +/- 20%).",
    },
    "euler-column-buckling-calculator": {
        "domain": "E > 0; I > 0; L > 0; K > 0",
        "assumptions": "Slender, elastic, initially straight homogeneous column; inelastic Johnson/AISC curve governs low slenderness.",
    },
    "stress-strain-von-mises-calculator": {
        "domain": "E > 0; yield_strength > 0; -1.0 < poissons_ratio < 0.5",
        "assumptions": "Isotropic linear elasticity (Hooke's law) prior to yield; 2D plane_stress or plane_strain.",
    },
    "rotational-mechanics-torque-power-calculator": {
        "domain": "rpm >= 0; inertia >= 0; radius >= 0",
        "assumptions": "Rigid-body rotation about fixed principal axis.",
    },
    "radioactive-decay-shielding-calculator": {
        "domain": "A0 >= 0; elapsed_time_s >= 0; half_life_s > 0; shield_thickness_cm >= 0; hvl_cm > 0",
        "assumptions": "Single-nuclide exponential decay; narrow-beam exponential HVL attenuation.",
    },
    "arrhenius-reaction-rate-calculator": {
        "domain": "A > 0; E_a >= 0; T > 0 K",
        "assumptions": "Temperature-independent pre-exponential factor A and activation energy E_a.",
    },
    "ph-buffer-henderson-hasselbalch-calculator": {
        "domain": "H+ > 0; base_molarity > 0; acid_molarity > 0",
        "assumptions": "Dilute aqueous solution at 25 C (pKw = 14); unit activity coefficients; buffer effective within pKa +/- 1.",
    },
    "optics-snell-thin-lens-calculator": {
        "domain": "n1, n2 > 0; 0 <= incident_angle_deg <= 90; f != 0; d_o != 0",
        "assumptions": "Isotropic non-absorbing media; paraxial thin-lens approximation.",
    },
    "blackbody-planck-wien-calculator": {
        "domain": "temperature_k > 0; 0 < emissivity <= 1; wavelength_nm > 0",
        "assumptions": "Thermal equilibrium; constant graybody emissivity across wavelength when emissivity < 1.",
    },
    "pid-filter-control-calculator": {
        "domain": "K_u > 0; T_u > 0; frequency_hz >= 0; cutoff_hz > 0; 1 <= order <= 12",
        "assumptions": "Ziegler-Nichols closed-loop quarter-decay-ratio tuning; ideal analog Butterworth magnitude response.",
    },
    "three-phase-power-calculator": {
        "domain": "voltage_v > 0; current_a >= 0; 0 <= power_factor <= 1",
        "assumptions": "Balanced sinusoidal three-phase AC load.",
    },
    "error-propagation-calculator": {
        "domain": "da, db >= 0; -1 <= correlation <= 1",
        "assumptions": "GUM (JCGM 100:2008) first-order Taylor series linearization; assumes small relative uncertainties for nonlinear functions.",
    },
    "fluid-properties-lookup": {
        "domain": "Water: 273.15 K <= T <= 647.096 K (Psat); Dry Air: 100 K <= T <= 1500 K",
        "assumptions": "Pure-Python backend uses closed-form IAPWS-IF97 Region 4 Psat(T) + saturation-line table interpolation; install CoolProp for full P-T EOS.",
    },
    "darcy-weisbach-drop": {
        "domain": "Q > 0; L > 0; D > 0; rho > 0; mu > 0; roughness >= 0",
        "assumptions": "Steady, incompressible, full-bore Newtonian pipe flow; Colebrook-White turbulent (Re >= 2300) or Hagen-Poiseuille laminar (Re < 2300).",
    },
    "optical-dispersion-lookup": {
        "domain": "Material-specific Sellmeier transmission band (e.g., N-BK7: 0.30-2.50 um)",
        "assumptions": "Room-temperature (~20 C) Sellmeier dispersion coefficients.",
    },
    "bridge:surface_tension_capillary_pressure": {
        "domain": "gamma >= 0; r > 0; 0 <= contact_angle_deg <= 180",
        "assumptions": "Young-Laplace equilibrium meniscus ΔP = 2*gamma*cos(theta)/r (theta=0 for spherical droplet or complete wetting).",
    },
    "bridge:radiation_equivalent_energy": {
        "domain": "H >= 0 Sv; w_R >= 1",
        "assumptions": "ICRP Publication 103 radiation weighting relation D = H / w_R; does not represent thermal energy.",
    },
}

# Curated golden calculation verification cases
VERIFICATION_CASES: dict[str, list[dict[str, Any]]] = {
    "stress-strain-von-mises-calculator": [
        {
            "description": "Biaxial plane stress with Poisson coupling (steel nu=0.3, E=200 GPa)",
            "inputs": {"sigma_x_mpa": 200.0, "sigma_y_mpa": 100.0, "tau_xy_mpa": 0.0, "youngs_modulus_gpa": 200.0, "poissons_ratio": 0.3},
            "expected": {"von_mises_mpa": 173.2051, "strain_x": 8.5e-4, "strain_y": 2.0e-4},
            "tolerance_rel": 1e-4,
            "source": "Hooke's Law / von Mises (ISO 6892)",
        }
    ],
    "blackbody-planck-wien-calculator": [
        {
            "description": "Graybody solar temperature with eps=0.5 at 500 nm",
            "inputs": {"temperature_k": 5778.0, "emissivity": 0.5, "wavelength_nm": 500.0},
            "expected": {"wien_peak_wavelength_nm": 501.518, "radiant_exitance_w_m2": 3.15916e7},
            "tolerance_rel": 1e-3,
            "source": "CODATA 2022 Planck / Stefan-Boltzmann / Wien",
        }
    ],
    "orifice-venturi-flowmeter-calculator": [
        {
            "description": "ISO 5167-2 flange-tapped water orifice (D=0.1 m, d=0.05 m, dP=25 kPa)",
            "inputs": {"pipe_diameter_m": 0.1, "throat_diameter_m": 0.05, "delta_p_pa": 25000.0, "density_kg_m3": 998.2, "meter_type": "orifice", "tapping": "flange"},
            "expected": {"beta_ratio": 0.5, "expansibility_factor": 1.0},
            "tolerance_rel": 1e-4,
            "source": "ISO 5167-2:2022 Reader-Harris/Gallagher",
        }
    ],
    "error-propagation-calculator": [
        {
            "description": "GUM multiplication with zero-valued operand (a=0 +/- 0.1, b=5 +/- 0.2)",
            "inputs": {"operation": "mul", "a": 0.0, "da": 0.1, "b": 5.0, "db": 0.2},
            "expected": {"value": 0.0, "uncertainty": 0.5},
            "tolerance_rel": 1e-9,
            "source": "JCGM 100:2008 (GUM) Eq. 10",
        }
    ],
    "fluid-properties-lookup": [
        {
            "description": "IAPWS-IF97 Region 4 water saturation at 373.15 K (100 C)",
            "inputs": {"fluid": "water", "temperature_k": 373.15},
            "expected": {"saturation_pressure_pa": 101417.98},
            "tolerance_rel": 1e-4,
            "source": "IAPWS-IF97 Table 34",
        }
    ],
}


def get_applicability_limits(tool_id: str, tool_type: str, category_slug: str) -> dict[str, Any]:
    """Return applicability limits and assumptions for any catalog tool."""
    if tool_id in APPLICABILITY_LIMITS:
        return APPLICABILITY_LIMITS[tool_id]
    if tool_type == "bridge":
        return {
            "domain": f"Finite physical inputs in '{category_slug}' base SI units; non-zero divisor/preset where applicable.",
            "assumptions": "Steady-state single-law algebraic bridge relation.",
        }
    if tool_type == "utility":
        return {
            "domain": "UTF-8 text, valid encoded payload, or public http(s) host (SSRF-guarded).",
            "assumptions": "Deterministic local execution (network utilities require public DNS).",
        }
    return {
        "domain": "Finite numeric inputs within standard engineering/mathematical domain.",
        "assumptions": "IEEE-754 binary64 floating-point evaluation.",
    }


def get_verification_cases(tool_id: str) -> list[dict[str, Any]] | None:
    """Return curated verification cases for a tool if defined."""
    return VERIFICATION_CASES.get(tool_id)


def build_execution_provenance(tool_id: str, tool_type: str, outputs: dict[str, Any]) -> dict[str, Any]:
    """Build standardized numerical precision and uncertainty provenance metadata."""
    prov: dict[str, Any] = {
        "float_precision": "IEEE-754 binary64",
        "numerical_method": "closed_form_algebraic",
    }
    if "solver_iterations" in outputs:
        prov["numerical_method"] = "iterative_nonlinear_solver"
        prov["solver_iterations"] = outputs["solver_iterations"]
    elif outputs.get("is_interpolated") is True:
        prov["numerical_method"] = "tabulated_interpolation"
        prov["is_interpolated"] = True
        if "table_anchor_count" in outputs:
            prov["table_anchor_count"] = outputs["table_anchor_count"]
    elif tool_id == "numerical-integration-calculator":
        prov["numerical_method"] = f"composite_{outputs.get('method', 'simpson')}"
    elif tool_id == "root-finding-calculator":
        prov["numerical_method"] = str(outputs.get("method", "bisection"))
    elif tool_id == "error-propagation-calculator":
        prov["numerical_method"] = str(outputs.get("method", "gum_jcgm_100_first_order"))
        prov["uncertainty_standard"] = "JCGM 100:2008 (GUM)"
    if tool_type == "bridge":
        prov["numerical_method"] = "si_bridged_algebraic"
    return prov

"""Authoritative JSON Schemas, worked examples, and new scientific/engineering tool definitions.

Shared by ``scripts/catalog_postprocess.py`` and ``scripts/export_from_mysql.py`` so every
calculator, dataset solver, and utility in ``catalog.sqlite`` exposes exact parameter names,
types, descriptions, defaults, and runnable examples matching its Python handler.
"""

from __future__ import annotations

from typing import Any


def _s(
    props: dict[str, dict[str, Any]],
    required: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        out["required"] = required
    return out


# 15 new high-value scientific, engineering & batch-metrology tools
ENGINEERING_SCIENCE_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "tool_id": "heat-exchanger-lmtd-calculator",
        "slug": "heat-exchanger-lmtd-calculator",
        "name": "Heat Exchanger LMTD & Duty Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute counter-flow or parallel-flow Log-Mean Temperature Difference (LMTD), heat duty Q = U*A*LMTD, and required area with temperature-cross checks.",
        "formula": "LMTD = (dT1 - dT2) / ln(dT1 / dT2); Q = U * A * LMTD",
        "iso_standard": "ISO 15547 / TEMA",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "heat-exchanger-lmtd-calculator",
        "input_schema": _s(
            {
                "t_hot_in_c": {"type": "number", "default": 120.0, "description": "Hot fluid inlet temperature (°C).", "examples": [120.0, 90.0]},
                "t_hot_out_c": {"type": "number", "default": 60.0, "description": "Hot fluid outlet temperature (°C).", "examples": [60.0, 45.0]},
                "t_cold_in_c": {"type": "number", "default": 20.0, "description": "Cold fluid inlet temperature (°C).", "examples": [20.0, 15.0]},
                "t_cold_out_c": {"type": "number", "default": 50.0, "description": "Cold fluid outlet temperature (°C).", "examples": [50.0, 40.0]},
                "flow_arrangement": {"type": "string", "enum": ["counter_flow", "parallel_flow"], "default": "counter_flow", "description": "Flow arrangement."},
                "overall_u_w_m2k": {"type": "number", "default": 500.0, "exclusiveMinimum": 0, "description": "Overall heat transfer coefficient U (W/(m²·K), > 0)."},
                "lmtd_correction_factor_ft": {"type": "number", "default": 1.0, "exclusiveMinimum": 0, "maximum": 1.0, "description": "Multi-pass TEMA LMTD correction factor F_t (0 < F_t <= 1)."},
                "area_m2": {"type": "number", "exclusiveMinimum": 0, "description": "Optional transfer area (m²) to compute heat duty Q."},
                "heat_duty_w": {"type": "number", "exclusiveMinimum": 0, "description": "Optional target heat duty (W) to compute required area A."},
            }
        ),
        "example": {"t_hot_in_c": 120, "t_hot_out_c": 60, "t_cold_in_c": 20, "t_cold_out_c": 50, "flow_arrangement": "counter_flow", "overall_u_w_m2k": 500, "area_m2": 4.0},
        "keywords": "heat exchanger lmtd log mean temperature difference thermal duty counter flow parallel flow tema",
    },
    {
        "tool_id": "psychrometric-moist-air-calculator",
        "slug": "psychrometric-moist-air-calculator",
        "name": "Psychrometric Moist Air Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute moist-air dew point, wet-bulb temperature, saturation vapor pressure, humidity ratio, specific enthalpy, and density.",
        "formula": "p_sat = 610.94 * exp(17.625*T / (T + 243.04)); w = 0.621945 * p_v / (P - p_v)",
        "iso_standard": "ASHRAE Fundamentals / ISO 7726",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "psychrometric-moist-air-calculator",
        "input_schema": _s(
            {
                "dry_bulb_c": {"type": "number", "default": 25.0, "minimum": -100, "maximum": 150, "description": "Dry-bulb air temperature (°C, -60 to 100)."},
                "relative_humidity_pct": {"type": "number", "default": 50.0, "exclusiveMinimum": 0, "maximum": 100, "description": "Relative humidity (%, >0 to 100)."},
                "pressure_pa": {"type": "number", "default": 101325.0, "exclusiveMinimum": 0, "description": "Barometric pressure (Pa, default 101325)."},
            }
        ),
        "example": {"dry_bulb_c": 25.0, "relative_humidity_pct": 50.0, "pressure_pa": 101325.0},
        "keywords": "psychrometric moist air dew point wet bulb humidity ratio enthalpy hvac ashrae",
    },
    {
        "tool_id": "isentropic-compressible-flow-calculator",
        "slug": "isentropic-compressible-flow-calculator",
        "name": "Isentropic Compressible Flow & Mach Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute speed of sound, flow velocity, stagnation ratios (T0/T, P0/P, rho0/rho), and nozzle area ratio A/A* from Mach number.",
        "formula": "T0/T = 1 + ((gamma - 1)/2) * M^2; P0/P = (T0/T)^(gamma/(gamma-1))",
        "iso_standard": "ISO 2533 / NACA 1135",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "isentropic-compressible-flow-calculator",
        "input_schema": _s(
            {
                "mach": {"type": "number", "default": 1.5, "minimum": 0, "description": "Flow Mach number (>= 0, dimensionless)."},
                "gamma": {"type": "number", "default": 1.4, "exclusiveMinimum": 1.0, "description": "Specific heat ratio cp/cv (> 1.0, default 1.4 for air)."},
                "static_temperature_k": {"type": "number", "default": 288.15, "exclusiveMinimum": 0, "description": "Static temperature (K)."},
                "r_specific_j_kg_k": {"type": "number", "default": 287.058, "exclusiveMinimum": 0, "description": "Specific gas constant (J/(kg·K), default 287.058 for air)."},
            }
        ),
        "example": {"mach": 1.5, "gamma": 1.4, "static_temperature_k": 288.15},
        "keywords": "isentropic compressible flow mach number nozzle stagnation pressure temperature aerospace aerodynamics",
    },
    {
        "tool_id": "orifice-venturi-flowmeter-calculator",
        "slug": "orifice-venturi-flowmeter-calculator",
        "name": "ISO 5167 Orifice & Venturi Flowmeter Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute differential-pressure volumetric and mass flow rate across orifice plates (ISO 5167-2 Reader-Harris/Gallagher Cd) or Venturi tubes (ISO 5167-4) with expansibility factor epsilon and applicability checks.",
        "formula": "q_m = (C / sqrt(1 - beta^4)) * eps * (pi * d^2 / 4) * sqrt(2 * dP * rho)",
        "iso_standard": "ISO 5167-2:2022 / ISO 5167-4:2022",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "orifice-venturi-flowmeter-calculator",
        "input_schema": _s(
            {
                "pipe_diameter_m": {"type": "number", "default": 0.1, "exclusiveMinimum": 0, "description": "Upstream pipe internal diameter D (m)."},
                "throat_diameter_m": {"type": "number", "default": 0.05, "exclusiveMinimum": 0, "description": "Orifice or Venturi throat diameter d (m, < D)."},
                "delta_p_pa": {"type": "number", "default": 25000.0, "minimum": 0, "description": "Measured differential pressure (Pa)."},
                "density_kg_m3": {"type": "number", "default": 998.2, "exclusiveMinimum": 0, "description": "Upstream fluid density (kg/m³)."},
                "meter_type": {"type": "string", "enum": ["orifice", "venturi"], "default": "orifice", "description": "Meter geometry."},
                "tapping": {"type": "string", "enum": ["corner", "flange", "d_d2"], "default": "flange", "description": "Orifice pressure tapping arrangement (ISO 5167-2)."},
                "venturi_finish": {"type": "string", "enum": ["as_cast", "machined", "rough_welded"], "default": "machined", "description": "Venturi convergent finish (ISO 5167-4)."},
                "fluid_phase": {"type": "string", "enum": ["liquid", "gas"], "default": "liquid", "description": "Fluid phase (gas computes compressible expansibility factor epsilon)."},
                "viscosity_pa_s": {"type": "number", "exclusiveMinimum": 0, "description": "Optional dynamic viscosity (Pa·s) for iterative Re_D-coupled Cd."},
                "upstream_pressure_pa": {"type": "number", "exclusiveMinimum": 0, "description": "Upstream static pressure p1 (Pa, required when fluid_phase='gas')."},
                "isentropic_exponent_kappa": {"type": "number", "default": 1.4, "exclusiveMinimum": 1.0, "description": "Gas isentropic exponent kappa (cp/cv > 1)."},
                "discharge_coefficient": {"type": "number", "minimum": 0.1, "maximum": 1.05, "description": "Optional override discharge coefficient C_d (0.1-1.05)."},
            }
        ),
        "example": {"pipe_diameter_m": 0.1, "throat_diameter_m": 0.05, "delta_p_pa": 25000, "density_kg_m3": 998.2, "meter_type": "orifice"},
        "keywords": "orifice venturi flowmeter differential pressure iso 5167 volumetric mass flow rate",
    },
    {
        "tool_id": "pump-affinity-power-calculator",
        "slug": "pump-affinity-power-calculator",
        "name": "Centrifugal Pump Affinity, Power & NPSH Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute hydraulic and shaft brake power, apply pump affinity speed scaling, and check NPSHa vs NPSHr cavitation margin.",
        "formula": "P_hyd = rho * g * Q * H; Q2/Q1 = N2/N1; H2/H1 = (N2/N1)^2",
        "iso_standard": "ISO 9906 / HI 9.6.1",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "pump-affinity-power-calculator",
        "input_schema": _s(
            {
                "flow_m3_s": {"type": "number", "default": 0.02, "description": "Baseline volumetric flow rate (m³/s)."},
                "head_m": {"type": "number", "default": 30.0, "description": "Baseline total dynamic head (m)."},
                "density_kg_m3": {"type": "number", "default": 998.2, "description": "Fluid density (kg/m³)."},
                "pump_efficiency": {"type": "number", "default": 0.75, "description": "Hydraulic efficiency (0.05-1.0)."},
                "speed_ratio": {"type": "number", "default": 1.0, "description": "Speed/impeller ratio N2/N1 (> 0)."},
                "npsh_available_m": {"type": "number", "description": "Optional available NPSH (m) for cavitation check."},
                "npsh_required_m": {"type": "number", "description": "Optional required NPSH (m) for cavitation check."},
            }
        ),
        "example": {"flow_m3_s": 0.02, "head_m": 30.0, "pump_efficiency": 0.75, "speed_ratio": 1.1, "npsh_available_m": 5.0, "npsh_required_m": 3.0},
        "keywords": "pump affinity laws shaft power hydraulic head npsh cavitation centrifugal pump",
    },
    {
        "tool_id": "euler-column-buckling-calculator",
        "slug": "euler-column-buckling-calculator",
        "name": "Euler Column Buckling & Slenderness Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute Euler critical axial buckling load P_cr, effective length KL, slenderness ratio, and structural safety factor.",
        "formula": "P_cr = pi^2 * E * I / (K * L)^2",
        "iso_standard": "AISC 360 / Eurocode 3",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "euler-column-buckling-calculator",
        "input_schema": _s(
            {
                "youngs_modulus_pa": {"type": "number", "default": 200e9, "description": "Elastic modulus E (Pa)."},
                "moment_of_inertia_m4": {"type": "number", "default": 1.5e-6, "description": "Minimum cross-section moment of inertia I (m⁴)."},
                "length_m": {"type": "number", "default": 3.0, "description": "Unsupported column length L (m)."},
                "effective_length_k": {"type": "number", "default": 1.0, "description": "End-condition factor K (0.5 fixed-fixed, 0.7 fixed-pinned, 1.0 pinned-pinned, 2.0 cantilever)."},
                "applied_load_n": {"type": "number", "description": "Optional axial compressive load (N) for safety-factor diagnostics."},
                "area_m2": {"type": "number", "description": "Optional cross-sectional area (m²) for slenderness ratio and critical stress."},
            }
        ),
        "example": {"youngs_modulus_pa": 200e9, "moment_of_inertia_m4": 1.5e-6, "length_m": 3.0, "effective_length_k": 1.0, "applied_load_n": 100000, "area_m2": 0.002},
        "keywords": "euler column buckling critical load slenderness structural mechanics stability",
    },
    {
        "tool_id": "stress-strain-von-mises-calculator",
        "slug": "stress-strain-von-mises-calculator",
        "name": "Plane Stress, Principal Stress & von Mises Yield Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute 2D principal stresses, max shear stress, von Mises equivalent stress, Poisson-coupled Hooke strains, and yield safety factor.",
        "formula": "sigma_v = sqrt(0.5*((s1-s2)^2+(s2-s3)^2+(s3-s1)^2)); eps_x = (sx - nu*sy)/E",
        "iso_standard": "ISO 6892 / ASME BPVC",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "stress-strain-von-mises-calculator",
        "input_schema": _s(
            {
                "sigma_x_mpa": {"type": "number", "default": 120.0, "description": "Normal stress in X direction (MPa)."},
                "sigma_y_mpa": {"type": "number", "default": 40.0, "description": "Normal stress in Y direction (MPa)."},
                "tau_xy_mpa": {"type": "number", "default": 30.0, "description": "In-plane shear stress tau_xy (MPa)."},
                "yield_strength_mpa": {"type": "number", "default": 250.0, "exclusiveMinimum": 0, "description": "Material yield strength S_y (MPa)."},
                "youngs_modulus_gpa": {"type": "number", "default": 200.0, "exclusiveMinimum": 0, "description": "Young's modulus E (GPa)."},
                "poissons_ratio": {"type": "number", "default": 0.3, "description": "Poisson's ratio nu (-1.0 < nu < 0.5, default 0.3)."},
                "stress_state": {"type": "string", "enum": ["plane_stress", "plane_strain"], "default": "plane_stress", "description": "2D elasticity state."},
            }
        ),
        "example": {"sigma_x_mpa": 120, "sigma_y_mpa": 40, "tau_xy_mpa": 30, "yield_strength_mpa": 250, "youngs_modulus_gpa": 200},
        "keywords": "von mises principal stress mohr circle yield safety factor stress strain solid mechanics",
    },
    {
        "tool_id": "rotational-mechanics-torque-power-calculator",
        "slug": "rotational-mechanics-torque-power-calculator",
        "name": "Rotational Mechanics, Torque, RPM & Shaft Power Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute angular velocity, shaft power (W, kW, hp), flywheel rotational kinetic energy, and tangential rim velocity from torque and RPM.",
        "formula": "P = tau * omega; KE = 0.5 * I * omega^2",
        "iso_standard": "ISO 80000-4",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "rotational-mechanics-torque-power-calculator",
        "input_schema": _s(
            {
                "torque_nm": {"type": "number", "default": 50.0, "description": "Applied shaft torque (N·m)."},
                "rpm": {"type": "number", "default": 1500.0, "description": "Rotational speed (revolutions per minute)."},
                "moment_of_inertia_kg_m2": {"type": "number", "default": 0.25, "description": "Rotor moment of inertia I (kg·m²)."},
                "radius_m": {"type": "number", "default": 0.15, "description": "Outer rotor radius for rim speed (m)."},
            }
        ),
        "example": {"torque_nm": 50, "rpm": 1500, "moment_of_inertia_kg_m2": 0.25, "radius_m": 0.15},
        "keywords": "rotational mechanics shaft power torque rpm flywheel kinetic energy",
    },
    {
        "tool_id": "radioactive-decay-shielding-calculator",
        "slug": "radioactive-decay-shielding-calculator",
        "name": "Radioactive Decay & Half-Value Layer Shielding Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute remaining radionuclide activity A(t) = A0 * 2^(-t/t_half) using explicit half-life or IAEA nuclide keys plus HVL shielding attenuation.",
        "formula": "A(t) = A0 * exp(-lambda * t); I = I0 * 2^(-x / HVL)",
        "iso_standard": "ISO 80000-10 / IAEA LiveChart",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "radioactive-decay-shielding-calculator",
        "input_schema": _s(
            {
                "initial_activity_bq": {"type": "number", "default": 1e6, "description": "Initial source activity A0 (Bq)."},
                "elapsed_time_s": {"type": "number", "default": 86400.0, "description": "Elapsed decay time (seconds)."},
                "half_life_s": {"type": "number", "description": "Explicit half-life (seconds); omit if specifying 'nuclide'."},
                "nuclide": {"type": "string", "description": "Optional IAEA nuclide key (e.g. 'Co-60', 'Cs-137', 'I-131', 'Tc-99m')."},
                "shield_thickness_cm": {"type": "number", "description": "Optional shielding thickness (cm)."},
                "hvl_cm": {"type": "number", "description": "Optional shielding Half-Value Layer (cm)."},
            }
        ),
        "example": {"initial_activity_bq": 1e6, "elapsed_time_s": 86400, "nuclide": "I-131", "shield_thickness_cm": 2.0, "hvl_cm": 0.5},
        "keywords": "radioactive decay half life activity becquerel shielding hvl attenuation nuclear dosimetry iaea",
    },
    {
        "tool_id": "arrhenius-reaction-rate-calculator",
        "slug": "arrhenius-reaction-rate-calculator",
        "name": "Arrhenius Chemical Reaction Rate Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute Arrhenius chemical reaction rate constant k = A * exp(-Ea / (R*T)) and two-temperature rate ratio k2/k1 using CODATA 2022 R.",
        "formula": "k = A * exp(-E_a / (R * T))",
        "iso_standard": "IUPAC Gold Book / CODATA 2022",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "arrhenius-reaction-rate-calculator",
        "input_schema": _s(
            {
                "pre_exponential_a": {"type": "number", "default": 1e13, "description": "Pre-exponential frequency factor A (s⁻¹ or reaction units)."},
                "activation_energy_kj_mol": {"type": "number", "default": 75.0, "description": "Activation energy E_a (kJ/mol)."},
                "temperature_k": {"type": "number", "default": 298.15, "description": "Reaction temperature T1 (K)."},
                "temperature_2_k": {"type": "number", "description": "Optional second temperature T2 (K) to compute k2/k1 speedup ratio."},
            }
        ),
        "example": {"pre_exponential_a": 1e13, "activation_energy_kj_mol": 75.0, "temperature_k": 298.15, "temperature_2_k": 318.15},
        "keywords": "arrhenius chemical kinetics reaction rate constant activation energy chemistry",
    },
    {
        "tool_id": "ph-buffer-henderson-hasselbalch-calculator",
        "slug": "ph-buffer-henderson-hasselbalch-calculator",
        "name": "pH & Henderson-Hasselbalch Buffer Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute aqueous pH/pOH from [H+] or conjugate acid-base buffer pH via Henderson-Hasselbalch with buffer-zone diagnostics.",
        "formula": "pH = -log10([H+]); pH = pKa + log10([A-] / [HA])",
        "iso_standard": "IUPAC Compendium of Chemical Terminology",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "ph-buffer-henderson-hasselbalch-calculator",
        "input_schema": _s(
            {
                "h_plus_molarity": {"type": "number", "default": 1e-7, "description": "Hydrogen ion molarity [H+] (mol/L) for direct pH mode."},
                "pka": {"type": "number", "description": "Acid dissociation pKa (triggers Henderson-Hasselbalch buffer mode)."},
                "base_molarity": {"type": "number", "default": 0.1, "description": "Conjugate base [A-] concentration (mol/L)."},
                "acid_molarity": {"type": "number", "default": 0.1, "description": "Weak acid [HA] concentration (mol/L)."},
            }
        ),
        "example": {"pka": 4.76, "base_molarity": 0.15, "acid_molarity": 0.1},
        "keywords": "ph poh buffer henderson hasselbalch pka acid base chemistry molarity",
    },
    {
        "tool_id": "optics-snell-thin-lens-calculator",
        "slug": "optics-snell-thin-lens-calculator",
        "name": "Optics Snell's Law & Thin-Lens Imaging Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute Snell refraction angle and total-internal-reflection critical angle, or thin-lens image distance and magnification.",
        "formula": "n1 * sin(theta1) = n2 * sin(theta2); 1/f = 1/d_o + 1/d_i",
        "iso_standard": "ISO 80000-7",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "optics-snell-thin-lens-calculator",
        "input_schema": _s(
            {
                "mode": {"type": "string", "enum": ["snell", "thin_lens"], "default": "snell", "description": "Calculation mode."},
                "n1": {"type": "number", "default": 1.0, "description": "Incident medium refractive index (snell mode)."},
                "n2": {"type": "number", "default": 1.5168, "description": "Transmitted medium refractive index (snell mode)."},
                "incident_angle_deg": {"type": "number", "default": 30.0, "description": "Incident angle from normal in degrees (snell mode)."},
                "focal_length_m": {"type": "number", "default": 0.1, "description": "Lens focal length in meters (thin_lens mode)."},
                "object_distance_m": {"type": "number", "default": 0.3, "description": "Object distance in meters (thin_lens mode)."},
            }
        ),
        "example": {"mode": "snell", "n1": 1.0, "n2": 1.5168, "incident_angle_deg": 30.0},
        "keywords": "optics snell law refraction critical angle total internal reflection thin lens focal length photonics",
    },
    {
        "tool_id": "blackbody-planck-wien-calculator",
        "slug": "blackbody-planck-wien-calculator",
        "name": "Blackbody Radiation (Stefan-Boltzmann, Wien & Planck) Calculator",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute total radiant exitance (Stefan-Boltzmann), peak emission wavelength (Wien), and Planck spectral radiance using CODATA 2022 constants.",
        "formula": "M = eps * sigma * T^4; lambda_max = b / T",
        "iso_standard": "ISO 80000-7 / CODATA 2022",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "blackbody-planck-wien-calculator",
        "input_schema": _s(
            {
                "temperature_k": {"type": "number", "default": 5778.0, "description": "Absolute emitter temperature T (K, > 0)."},
                "emissivity": {"type": "number", "default": 1.0, "description": "Surface emissivity (0 < eps <= 1)."},
                "wavelength_nm": {"type": "number", "description": "Optional wavelength (nm) to compute Planck spectral radiance B_lambda(T)."},
            }
        ),
        "example": {"temperature_k": 5778.0, "emissivity": 1.0, "wavelength_nm": 500.0},
        "keywords": "blackbody planck wien stefan boltzmann thermal radiation infrared photonics",
    },
    {
        "tool_id": "pid-filter-control-calculator",
        "slug": "pid-filter-control-calculator",
        "name": "PID Tuning (Ziegler-Nichols) & Butterworth Filter Calculator",
        "category_slug": "calculators",
        "sub_category": "industrial_electrical",
        "tool_type": "calculator",
        "short_desc": "Compute Ziegler-Nichols P/PI/PID control gains (Kp, Ki, Kd, Ti, Td) or N-th order Butterworth low-pass filter attenuation.",
        "formula": "PID: Kp=0.6*Ku, Ti=0.5*Tu, Td=0.125*Tu; |H(f)| = 1 / sqrt(1 + (f/fc)^(2n))",
        "iso_standard": "IEC 61131 / IEEE Control Systems",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "pid-filter-control-calculator",
        "input_schema": _s(
            {
                "mode": {"type": "string", "enum": ["pid_zn", "butterworth"], "default": "pid_zn", "description": "Calculation mode."},
                "ultimate_gain_ku": {"type": "number", "default": 4.0, "description": "Ultimate proportional gain K_u (pid_zn mode)."},
                "ultimate_period_tu_s": {"type": "number", "default": 2.0, "description": "Ultimate oscillation period T_u in seconds (pid_zn mode)."},
                "controller": {"type": "string", "enum": ["p", "pi", "pid"], "default": "pid", "description": "Controller type (pid_zn mode)."},
                "frequency_hz": {"type": "number", "default": 2000.0, "description": "Signal frequency in Hz (butterworth mode)."},
                "cutoff_hz": {"type": "number", "default": 1000.0, "description": "Filter -3 dB cutoff frequency in Hz (butterworth mode)."},
                "order": {"type": "integer", "default": 2, "minimum": 1, "maximum": 12, "description": "Filter order N (butterworth mode)."},
            }
        ),
        "example": {"mode": "pid_zn", "ultimate_gain_ku": 4.0, "ultimate_period_tu_s": 2.0, "controller": "pid"},
        "keywords": "pid tuning ziegler nichols control systems butterworth filter attenuation bode",
    },
    {
        "tool_id": "batch-unit-converter",
        "slug": "batch-unit-converter",
        "name": "Heterogeneous Batch Physical Unit Converter",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Convert up to 100 heterogeneous physical unit pairs in a single deterministic ISO 80000 / NIST SP 811 batch call.",
        "formula": "Batch SI-bridged exact conversion across up to 100 items",
        "iso_standard": "ISO 80000 / NIST SP 811",
        "canonical_url": "https://www.toolbox24.org",
        "engine_module": "toolbox24_mcp.engines.calculators.engineering_science",
        "engine_func": "batch-unit-converter",
        "input_schema": _s(
            {
                "items": {
                    "type": "array",
                    "description": "List of up to 100 conversion objects: {value, from_unit, to_unit, category?}.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "value": {"type": "number", "description": "Finite numeric magnitude to convert."},
                            "from_unit": {"type": "string", "description": "Source unit symbol or canonical key."},
                            "to_unit": {"type": "string", "description": "Target unit symbol or canonical key."},
                            "category": {"type": "string", "description": "Optional disambiguating category slug."},
                        },
                        "required": ["value", "from_unit", "to_unit"],
                    },
                },
                "precision": {"type": "integer", "default": 8, "minimum": 0, "maximum": 15, "description": "Significant/decimal precision for rounded outputs."},
                "include_proof": {"type": "boolean", "default": True, "description": "Include SI derivation proofs for each item."},
            },
            required=["items"],
        ),
        "example": {
            "items": [
                {"value": 1, "from_unit": "kWh", "to_unit": "MJ"},
                {"value": 100, "from_unit": "uF", "to_unit": "F"},
            ]
        },
        "keywords": "batch unit converter multiple conversions heterogeneous array iso 80000 nist",
    },
)


# Authoritative (input_schema, example) overrides for all 76 upstream calculators
CALCULATOR_SCHEMA_OVERRIDES: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    # --- core_math (12) ---
    "basic-calculator": (
        _s({
            "expression": {"type": "string", "description": "Arithmetic expression to evaluate (e.g. '12 * (4 + 3)')."},
            "a": {"type": "number", "description": "First operand (used with 'b' and 'op' when expression is omitted)."},
            "b": {"type": "number", "description": "Second operand."},
            "op": {"type": "string", "enum": ["+", "-", "*", "/", "add", "sub", "mul", "div"], "default": "+", "description": "Binary arithmetic operator."},
        }),
        {"expression": "12 * (4 + 3)"},
    ),
    "scientific-calculator": (
        _s({
            "expression": {"type": "string", "description": "Scientific expression (supports sin, cos, tan, log, ln, sqrt, exp, pi, e)."},
            "function": {"type": "string", "description": "Single function name (e.g. 'sin', 'cos', 'tan', 'sqrt', 'log10', 'ln', 'factorial')."},
            "x": {"type": "number", "description": "Primary operand or angle when using 'function'."},
            "y": {"type": "number", "description": "Secondary operand (e.g. exponent for pow)."},
            "angle_mode": {"type": "string", "enum": ["DEG", "RAD", "GRAD"], "default": "DEG", "description": "Angle unit for trig functions."},
        }),
        {"function": "sin", "x": 30, "angle_mode": "DEG"},
    ),
    "graphing-calculator": (
        _s({
            "expression": {"type": "string", "default": "x^2 - 4", "description": "Function f(x) to sample over [x_min, x_max]."},
            "x_min": {"type": "number", "default": -10.0, "description": "Minimum x bound."},
            "x_max": {"type": "number", "default": 10.0, "description": "Maximum x bound."},
            "samples": {"type": "integer", "default": 41, "minimum": 5, "maximum": 500, "description": "Number of sample points."},
        }),
        {"expression": "x^2 - 4", "x_min": -5, "x_max": 5, "samples": 21},
    ),
    "fraction-calculator": (
        _s({
            "a": {"type": "string", "default": "1/2", "description": "First fraction (e.g. '3/4')."},
            "b": {"type": "string", "default": "1/3", "description": "Second fraction (e.g. '2/5')."},
            "op": {"type": "string", "enum": ["+", "-", "*", "/", "add", "sub", "mul", "div"], "default": "+", "description": "Fraction operation."},
        }),
        {"a": "3/4", "b": "2/5", "op": "+"},
    ),
    "percentage-calculator": (
        _s({
            "mode": {"type": "string", "enum": ["percent_of", "what_percent", "increase", "decrease"], "default": "percent_of", "description": "Percentage calculation mode."},
            "x": {"type": "number", "default": 100.0, "description": "Base value (or numerator in what_percent mode)."},
            "percent": {"type": "number", "default": 10.0, "description": "Percentage rate (%)."},
            "y": {"type": "number", "description": "Denominator value in what_percent mode."},
        }),
        {"mode": "percent_of", "x": 250, "percent": 15},
    ),
    "percentage-change-calculator": (
        _s({
            "old_value": {"type": "number", "default": 100.0, "description": "Initial baseline value (must be non-zero)."},
            "new_value": {"type": "number", "default": 125.0, "description": "New target value."},
        }),
        {"old_value": 100, "new_value": 125},
    ),
    "ratio-calculator": (
        _s({
            "a": {"type": "number", "description": "First ratio term a (required)."},
            "b": {"type": "number", "description": "Second ratio term b (required, non-zero)."},
            "c": {"type": "number", "description": "Optional third term to solve a:b = c:d for d."},
            "d": {"type": "number", "description": "Optional fourth term to solve a:b = c:d for c."},
        }, required=["a", "b"]),
        {"a": 16, "b": 9, "c": 1920},
    ),
    "date-calculator": (
        _s({
            "start_date": {"type": "string", "description": "ISO start date (YYYY-MM-DD)."},
            "end_date": {"type": "string", "description": "Optional ISO end date (YYYY-MM-DD) for day-difference mode."},
            "days": {"type": "integer", "default": 0, "description": "Days to add/subtract when end_date is omitted."},
        }),
        {"start_date": "2026-01-01", "end_date": "2026-12-31"},
    ),
    "age-calculator": (
        _s({
            "birth_date": {"type": "string", "default": "2000-01-01", "description": "ISO birth date (YYYY-MM-DD)."},
            "as_of_date": {"type": "string", "description": "Optional ISO reference date (YYYY-MM-DD, defaults to today)."},
        }),
        {"birth_date": "1995-06-15", "as_of_date": "2026-12-15"},
    ),
    "time-duration-calculator": (
        _s({
            "start_hours": {"type": "number", "default": 0.0, "description": "Start time hours."},
            "start_minutes": {"type": "number", "default": 0.0, "description": "Start time minutes."},
            "start_seconds": {"type": "number", "default": 0.0, "description": "Start time seconds."},
            "end_hours": {"type": "number", "default": 1.0, "description": "End time hours."},
            "end_minutes": {"type": "number", "default": 30.0, "description": "End time minutes."},
            "end_seconds": {"type": "number", "default": 0.0, "description": "End time seconds."},
        }),
        {"start_hours": 9, "start_minutes": 15, "end_hours": 17, "end_minutes": 45},
    ),
    "discount-calculator": (
        _s({
            "price": {"type": "number", "default": 100.0, "description": "Original item price."},
            "discount_percent": {"type": "number", "default": 20.0, "description": "Discount percentage (%)."},
            "tax_percent": {"type": "number", "default": 0.0, "description": "Optional sales tax percentage (%)."},
        }),
        {"price": 120, "discount_percent": 25, "tax_percent": 8},
    ),
    "unit-price-calculator": (
        _s({
            "price": {"type": "number", "default": 10.0, "description": "Total package price."},
            "quantity": {"type": "number", "default": 1.0, "description": "Package quantity (> 0)."},
        }),
        {"price": 12.5, "quantity": 5},
    ),

    # --- physics_engineering (14) ---
    "significant-figures-calculator": (
        _s({
            "value": {"type": "string", "default": "0.0045020", "description": "Numeric string preserving trailing significant zeros."},
            "sigfigs": {"type": "integer", "minimum": 1, "description": "Optional significant-figure count to round to."},
        }),
        {"value": "0.0045020", "sigfigs": 3},
    ),
    "error-propagation-calculator": (
        _s({
            "operation": {"type": "string", "enum": ["add", "sub", "mul", "div", "pow"], "default": "add", "description": "Binary operation combining uncertain quantities (GUM JCGM 100:2008)."},
            "a": {"type": "number", "description": "First measured value (for binary mode)."},
            "da": {"type": "number", "default": 0.0, "minimum": 0, "description": "Standard uncertainty of 'a' (>= 0)."},
            "b": {"type": "number", "description": "Second measured value (for binary mode)."},
            "db": {"type": "number", "default": 0.0, "minimum": 0, "description": "Standard uncertainty of 'b' (>= 0)."},
            "correlation": {"type": "number", "default": 0.0, "minimum": -1.0, "maximum": 1.0, "description": "Correlation coefficient rho_ab in [-1, 1]."},
            "expression": {"type": "string", "description": "Optional multi-variable expression f(x, y, ...) for numerical GUM propagation."},
            "variables": {"type": "object", "description": "Variable map {name: {value, uncertainty}} for expression mode."},
        }),
        {"operation": "mul", "a": 10.0, "da": 0.2, "b": 5.0, "db": 0.1},
    ),
    "ohms-law-calculator": (
        _s({
            "voltage": {"type": "number", "description": "Voltage V in volts (provide any 2 of voltage, current, resistance, power)."},
            "current": {"type": "number", "description": "Current I in amperes."},
            "resistance": {"type": "number", "description": "Resistance R in ohms."},
            "power": {"type": "number", "description": "Power P in watts."},
        }),
        {"voltage": 24, "resistance": 120},
    ),
    "rc-circuit-calculator": (
        _s({
            "resistance_ohm": {"type": "number", "default": 1000.0, "description": "Resistance R (ohms)."},
            "capacitance_f": {"type": "number", "default": 1e-6, "description": "Capacitance C (farads)."},
        }),
        {"resistance_ohm": 1000, "capacitance_f": 1e-6},
    ),
    "rlc-resonance-calculator": (
        _s({
            "resistance_ohm": {"type": "number", "default": 10.0, "description": "Series resistance R (ohms)."},
            "inductance_h": {"type": "number", "default": 1e-3, "description": "Inductance L (henries, > 0)."},
            "capacitance_f": {"type": "number", "default": 1e-6, "description": "Capacitance C (farads, > 0)."},
        }),
        {"resistance_ohm": 10, "inductance_h": 1e-3, "capacitance_f": 1e-6},
    ),
    "decibel-calculator": (
        _s({
            "mode": {"type": "string", "enum": ["power", "amplitude"], "default": "power", "description": "'power' (10*log10) or 'amplitude' (20*log10)."},
            "value": {"type": "number", "default": 10.0, "description": "Measured level (> 0)."},
            "reference": {"type": "number", "default": 1.0, "description": "Reference level (> 0)."},
        }),
        {"mode": "power", "value": 100, "reference": 1},
    ),
    "ideal-gas-law-calculator": (
        _s({
            "pressure_pa": {"type": "number", "description": "Pressure P in pascals (provide any 3 of P, V, n, T)."},
            "volume_m3": {"type": "number", "description": "Volume V in cubic meters."},
            "moles": {"type": "number", "description": "Amount of substance n in moles."},
            "temperature_k": {"type": "number", "description": "Absolute temperature T in kelvin."},
        }),
        {"volume_m3": 0.022414, "moles": 1.0, "temperature_k": 273.15},
    ),
    "molarity-calculator": (
        _s({
            "mass_g": {"type": "number", "default": 58.44, "description": "Solute mass (grams)."},
            "molar_mass_g_mol": {"type": "number", "default": 58.44, "description": "Solute molar mass (g/mol, > 0)."},
            "volume_l": {"type": "number", "default": 1.0, "description": "Solution volume (liters, > 0)."},
        }),
        {"mass_g": 58.44, "molar_mass_g_mol": 58.44, "volume_l": 1.0},
    ),
    "solution-dilution-calculator": (
        _s({
            "c1": {"type": "number", "description": "Stock concentration C1 (provide any 3 of c1, v1, c2, v2)."},
            "v1": {"type": "number", "description": "Stock volume V1."},
            "c2": {"type": "number", "description": "Diluted concentration C2."},
            "v2": {"type": "number", "description": "Final diluted volume V2."},
        }),
        {"c1": 2.0, "v1": 50.0, "c2": 0.5},
    ),
    "reynolds-number-calculator": (
        _s({
            "density_kg_m3": {"type": "number", "default": 1000.0, "description": "Fluid density rho (kg/m³)."},
            "velocity_m_s": {"type": "number", "default": 1.0, "description": "Mean flow velocity v (m/s)."},
            "diameter_m": {"type": "number", "default": 0.05, "description": "Hydraulic pipe diameter D (m)."},
            "viscosity_pa_s": {"type": "number", "default": 0.001, "description": "Dynamic viscosity mu (Pa·s, > 0)."},
        }),
        {"density_kg_m3": 998.2, "velocity_m_s": 1.5, "diameter_m": 0.05, "viscosity_pa_s": 0.001},
    ),
    "specific-heat-calculator": (
        _s({
            "mass_kg": {"type": "number", "default": 1.0, "description": "Mass m (kg)."},
            "specific_heat_j_kg_k": {"type": "number", "default": 4184.0, "description": "Specific heat capacity c (J/(kg·K))."},
            "delta_t_k": {"type": "number", "default": 10.0, "description": "Temperature change dT (K or °C)."},
        }),
        {"mass_kg": 2.0, "specific_heat_j_kg_k": 4184.0, "delta_t_k": 25.0},
    ),
    "beam-deflection-calculator": (
        _s({
            "load_n": {"type": "number", "default": 1000.0, "description": "Applied point load F (N)."},
            "length_m": {"type": "number", "default": 2.0, "description": "Beam span L (m)."},
            "youngs_modulus_pa": {"type": "number", "default": 200e9, "description": "Elastic modulus E (Pa)."},
            "moment_of_inertia_m4": {"type": "number", "default": 1e-6, "description": "Second moment of area I (m⁴)."},
            "support": {"type": "string", "enum": ["simply_supported_center", "cantilever_end"], "default": "simply_supported_center", "description": "Beam support & load configuration."},
        }),
        {"load_n": 1000, "length_m": 2.0, "youngs_modulus_pa": 200e9, "moment_of_inertia_m4": 1e-6, "support": "simply_supported_center"},
    ),
    "projectile-motion-calculator": (
        _s({
            "velocity_m_s": {"type": "number", "default": 20.0, "description": "Initial launch speed v0 (m/s)."},
            "angle_deg": {"type": "number", "default": 45.0, "description": "Launch elevation angle (degrees)."},
            "gravity_m_s2": {"type": "number", "default": 9.80665, "description": "Gravitational acceleration g (m/s²)."},
        }),
        {"velocity_m_s": 25.0, "angle_deg": 45.0},
    ),
    "thermal-expansion-calculator": (
        _s({
            "initial_length_m": {"type": "number", "default": 1.0, "description": "Initial length L0 (m)."},
            "alpha_per_k": {"type": "number", "default": 12e-6, "description": "Linear coefficient of thermal expansion (1/K)."},
            "delta_t_k": {"type": "number", "default": 50.0, "description": "Temperature change dT (K or °C)."},
        }),
        {"initial_length_m": 10.0, "alpha_per_k": 12e-6, "delta_t_k": 40.0},
    ),

    # --- industrial_electrical (9) ---
    "4-20ma-scaling-calculator": (
        _s({
            "lrv": {"type": "number", "default": 0.0, "description": "Lower Range Value (4 mA engineering value)."},
            "urv": {"type": "number", "default": 100.0, "description": "Upper Range Value (20 mA engineering value)."},
            "ma": {"type": "number", "description": "Loop current in mA (converts mA -> process_value with NAMUR NE43 diagnostics)."},
            "process_value": {"type": "number", "description": "Process value (used when 'ma' is omitted to compute loop current)."},
        }),
        {"lrv": 0, "urv": 100, "ma": 12.0},
    ),
    "three-phase-power-calculator": (
        _s({
            "voltage_v": {"type": "number", "default": 400.0, "exclusiveMinimum": 0, "description": "Line-to-line RMS voltage (V, > 0)."},
            "current_a": {"type": "number", "default": 10.0, "minimum": 0, "description": "Line current (A, >= 0)."},
            "power_factor": {"type": "number", "default": 0.85, "minimum": 0, "maximum": 1, "description": "Power factor cos(phi) (0-1)."},
            "pf_type": {"type": "string", "enum": ["lagging", "leading"], "default": "lagging", "description": "Inductive (lagging) or capacitive (leading) load."},
        }),
        {"voltage_v": 400, "current_a": 15, "power_factor": 0.85},
    ),
    "voltage-drop-calculator": (
        _s({
            "current_a": {"type": "number", "default": 20.0, "description": "Load current (A)."},
            "length_m": {"type": "number", "default": 30.0, "description": "One-way cable run length (m)."},
            "area_mm2": {"type": "number", "default": 2.5, "description": "Conductor cross-sectional area (mm²)."},
            "voltage_v": {"type": "number", "default": 230.0, "description": "Nominal supply voltage (V)."},
            "phases": {"type": "integer", "enum": [1, 3], "default": 1, "description": "Single-phase (1) or three-phase (3)."},
            "material": {"type": "string", "enum": ["copper", "aluminum"], "default": "copper", "description": "Conductor material."},
        }),
        {"current_a": 20, "length_m": 30, "area_mm2": 4.0, "voltage_v": 230, "phases": 1, "material": "copper"},
    ),
    "wire-gauge-calculator": (
        _s({
            "awg": {"type": "number", "default": 12.0, "description": "American Wire Gauge number (e.g. 12, 14, 0, -3 for 4/0)."},
        }),
        {"awg": 12},
    ),
    "motor-fla-calculator": (
        _s({
            "power_kw": {"type": "number", "default": 7.5, "description": "Motor shaft power (kW)."},
            "voltage_v": {"type": "number", "default": 400.0, "description": "Supply voltage (V)."},
            "efficiency": {"type": "number", "default": 0.9, "description": "Motor efficiency (0-1)."},
            "power_factor": {"type": "number", "default": 0.85, "description": "Power factor (0-1)."},
            "phases": {"type": "integer", "enum": [1, 3], "default": 3, "description": "1-phase or 3-phase motor."},
        }),
        {"power_kw": 7.5, "voltage_v": 400, "efficiency": 0.9, "power_factor": 0.85, "phases": 3},
    ),
    "vfd-frequency-rpm-calculator": (
        _s({
            "frequency_hz": {"type": "number", "default": 50.0, "description": "VFD output frequency (Hz)."},
            "poles": {"type": "integer", "default": 4, "description": "Number of motor poles (2, 4, 6, 8)."},
            "slip_percent": {"type": "number", "default": 2.0, "description": "Induction rotor slip (%)."},
        }),
        {"frequency_hz": 50, "poles": 4, "slip_percent": 2.0},
    ),
    "fiber-loss-budget-calculator": (
        _s({
            "length_km": {"type": "number", "default": 5.0, "description": "Fiber link length (km)."},
            "attenuation_db_km": {"type": "number", "default": 0.35, "description": "Fiber attenuation (dB/km)."},
            "connectors": {"type": "integer", "default": 2, "description": "Number of mated connector pairs."},
            "splices": {"type": "integer", "default": 2, "description": "Number of fusion splices."},
            "safety_margin_db": {"type": "number", "default": 3.0, "description": "Design safety margin (dB)."},
        }),
        {"length_km": 10.0, "attenuation_db_km": 0.35, "connectors": 2, "splices": 4, "safety_margin_db": 3.0},
    ),
    "ups-battery-runtime-calculator": (
        _s({
            "battery_ah": {"type": "number", "default": 100.0, "description": "Battery capacity (Ah)."},
            "battery_voltage_v": {"type": "number", "default": 12.0, "description": "Nominal voltage per battery (V)."},
            "battery_count": {"type": "integer", "default": 2, "description": "Number of batteries."},
            "load_w": {"type": "number", "default": 500.0, "description": "Continuous AC load (W, > 0)."},
            "efficiency": {"type": "number", "default": 0.85, "description": "Inverter efficiency (0-1)."},
        }),
        {"battery_ah": 100, "battery_voltage_v": 12, "battery_count": 2, "load_w": 500, "efficiency": 0.85},
    ),
    "hydraulic-cylinder-force-calculator": (
        _s({
            "pressure_bar": {"type": "number", "default": 150.0, "description": "Hydraulic working pressure (bar)."},
            "bore_mm": {"type": "number", "default": 80.0, "description": "Cylinder piston bore diameter (mm)."},
            "rod_mm": {"type": "number", "default": 40.0, "description": "Piston rod diameter (mm)."},
        }),
        {"pressure_bar": 150, "bore_mm": 80, "rod_mm": 40},
    ),

    # --- math_stats (12) ---
    "matrix-calculator": (
        _s({
            "operation": {"type": "string", "enum": ["determinant", "transpose", "trace", "multiply"], "default": "determinant", "description": "Matrix operation."},
            "a": {"type": "array", "description": "2D numeric matrix A (list of row lists)."},
            "b": {"type": "array", "description": "Optional 2D matrix B (required for 'multiply')."},
        }),
        {"operation": "determinant", "a": [[1, 2], [3, 4]]},
    ),
    "linear-system-solver-calculator": (
        _s({
            "a": {"type": "array", "description": "Square coefficient matrix A (n x n)."},
            "b": {"type": "array", "description": "Right-hand-side vector b (length n)."},
        }),
        {"a": [[2, 1], [1, -1]], "b": [5, 1]},
    ),
    "quadratic-equation-calculator": (
        _s({
            "a": {"type": "number", "default": 1.0, "description": "Quadratic coefficient a (non-zero)."},
            "b": {"type": "number", "default": -3.0, "description": "Linear coefficient b."},
            "c": {"type": "number", "default": 2.0, "description": "Constant term c."},
        }),
        {"a": 1, "b": -3, "c": 2},
    ),
    "logarithm-calculator": (
        _s({
            "value": {"type": "number", "default": 100.0, "description": "Positive number x (> 0)."},
            "base": {"type": "number", "default": 10.0, "description": "Logarithm base (> 0, != 1)."},
        }),
        {"value": 1000, "base": 10},
    ),
    "root-finding-calculator": (
        _s({
            "expression": {"type": "string", "default": "x^2 - 2", "description": "Continuous expression f(x) to find root for."},
            "a": {"type": "number", "default": 0.0, "description": "Left bracket endpoint where f(a)*f(b) <= 0."},
            "b": {"type": "number", "default": 2.0, "description": "Right bracket endpoint."},
        }),
        {"expression": "x^2 - 2", "a": 0, "b": 2},
    ),
    "numerical-integration-calculator": (
        _s({
            "expression": {"type": "string", "default": "x^2", "description": "Integrand expression f(x)."},
            "a": {"type": "number", "default": 0.0, "description": "Lower integration limit."},
            "b": {"type": "number", "default": 1.0, "description": "Upper integration limit."},
            "intervals": {"type": "integer", "default": 100, "minimum": 2, "description": "Number of Simpson sub-intervals."},
        }),
        {"expression": "x^2", "a": 0, "b": 1, "intervals": 100},
    ),
    "lagrange-interpolation-calculator": (
        _s({
            "xs": {"type": "array", "description": "Distinct known x coordinates."},
            "ys": {"type": "array", "description": "Known y coordinates matching xs."},
            "x": {"type": "number", "default": 1.5, "description": "Target x point to interpolate."},
        }),
        {"xs": [0, 1, 2], "ys": [0, 1, 4], "x": 1.5},
    ),
    "standard-deviation-calculator": (
        _s({
            "values": {"type": "array", "description": "List of at least 2 numeric observations."},
        }),
        {"values": [2, 4, 4, 4, 5, 5, 7, 9]},
    ),
    "z-score-calculator": (
        _s({
            "x": {"type": "number", "default": 85.0, "description": "Observed value x."},
            "mean": {"type": "number", "default": 75.0, "description": "Distribution mean mu."},
            "std_dev": {"type": "number", "default": 5.0, "description": "Standard deviation sigma (> 0)."},
        }),
        {"x": 85, "mean": 75, "std_dev": 5},
    ),
    "ab-test-significance-calculator": (
        _s({
            "visitors_a": {"type": "integer", "default": 1000, "description": "Control group sample size."},
            "conversions_a": {"type": "integer", "default": 50, "description": "Control group conversions."},
            "visitors_b": {"type": "integer", "default": 1000, "description": "Variant group sample size."},
            "conversions_b": {"type": "integer", "default": 75, "description": "Variant group conversions."},
        }),
        {"visitors_a": 1000, "conversions_a": 50, "visitors_b": 1000, "conversions_b": 75},
    ),
    "normal-distribution-calculator": (
        _s({
            "x": {"type": "number", "default": 0.0, "description": "Evaluation point x."},
            "mean": {"type": "number", "default": 0.0, "description": "Mean mu."},
            "std_dev": {"type": "number", "default": 1.0, "description": "Standard deviation sigma (> 0)."},
        }),
        {"x": 1.96, "mean": 0.0, "std_dev": 1.0},
    ),
    "binomial-distribution-calculator": (
        _s({
            "n": {"type": "integer", "default": 10, "description": "Number of independent trials."},
            "k": {"type": "integer", "default": 5, "description": "Number of successes (0 <= k <= n)."},
            "p": {"type": "number", "default": 0.5, "description": "Success probability per trial (0-1)."},
        }),
        {"n": 10, "k": 5, "p": 0.5},
    ),

    # --- cs_networking (10) ---
    "programmer-calculator": (
        _s({
            "value": {"type": "string", "default": "255", "description": "Integer string in specified base."},
            "base": {"type": "integer", "default": 10, "description": "Input radix (2, 8, 10, 16)."},
            "operation": {"type": "string", "enum": ["convert", "and", "or", "xor", "lshift", "rshift"], "default": "convert", "description": "Bitwise or base-conversion operation."},
            "b": {"type": "string", "default": "0", "description": "Second operand for bitwise operations."},
        }),
        {"value": "255", "base": 10, "operation": "convert"},
    ),
    "ip-subnet-calculator": (
        _s({"cidr": {"type": "string", "default": "192.168.1.0/24", "description": "IPv4 CIDR block (e.g. '10.0.0.0/22')."}}),
        {"cidr": "192.168.1.0/24"},
    ),
    "ipv6-subnet-calculator": (
        _s({"cidr": {"type": "string", "default": "2001:db8::/64", "description": "IPv6 CIDR prefix."}}),
        {"cidr": "2001:db8::/64"},
    ),
    "llm-vram-calculator": (
        _s({
            "parameters_b": {"type": "number", "default": 7.0, "description": "Model parameter count in billions."},
            "quantization_bits": {"type": "number", "default": 16.0, "description": "Bits per weight (e.g. 4, 8, 16, 32)."},
            "overhead_factor": {"type": "number", "default": 1.2, "description": "KV-cache and activation overhead multiplier."},
        }),
        {"parameters_b": 70, "quantization_bits": 4, "overhead_factor": 1.2},
    ),
    "raid-capacity-calculator": (
        _s({
            "raid_level": {"type": "string", "enum": ["0", "1", "5", "6", "10"], "default": "5", "description": "RAID level."},
            "drives": {"type": "integer", "default": 4, "description": "Total number of disks."},
            "drive_size_tb": {"type": "number", "default": 4.0, "description": "Capacity per disk (TB)."},
        }),
        {"raid_level": "5", "drives": 4, "drive_size_tb": 4.0},
    ),
    "data-transfer-time-calculator": (
        _s({
            "size_gb": {"type": "number", "default": 10.0, "description": "Payload size (GB)."},
            "speed_mbps": {"type": "number", "default": 100.0, "description": "Link bandwidth (Mbps, > 0)."},
        }),
        {"size_gb": 50, "speed_mbps": 1000},
    ),
    "ieee-754-calculator": (
        _s({
            "value": {"type": "number", "default": 3.14, "description": "Floating-point number to inspect."},
            "bits": {"type": "integer", "enum": [32, 64], "default": 32, "description": "IEEE 754 precision (32 or 64 bits)."},
        }),
        {"value": 3.14, "bits": 32},
    ),
    "password-entropy-calculator": (
        _s({"password": {"type": "string", "description": "String to compute theoretical uniform random character-pool bit bound (not a strength estimator)."}}, required=["password"]),
        {"password": "CorrectHorseBatteryStaple!99"},
    ),
    "cron-expression-calculator": (
        _s({
            "expression": {"type": "string", "default": "0 9 * * 1-5", "description": "Standard 5-field cron schedule expression or macro (@daily, @hourly, ...)."},
            "next_runs": {"type": "integer", "default": 10, "minimum": 1, "maximum": 25, "description": "Number of upcoming UTC run timestamps to compute."},
            "start_after_utc": {"type": "string", "description": "Optional ISO-8601 UTC start timestamp for deterministic next-run calculation."},
        }),
        {"expression": "0 9 * * 1-5", "next_runs": 5},
    ),
    "css-unit-calculator": (
        _s({
            "value": {"type": "number", "default": 16.0, "description": "CSS numeric length."},
            "from_unit": {"type": "string", "enum": ["px", "rem", "em", "pt", "in", "cm", "mm"], "default": "px", "description": "Source CSS unit."},
            "to_unit": {"type": "string", "enum": ["px", "rem", "em", "pt", "in", "cm", "mm"], "default": "rem", "description": "Target CSS unit."},
            "root_font_size_px": {"type": "number", "default": 16.0, "description": "Root font size in pixels for rem/em."},
        }),
        {"value": 24, "from_unit": "px", "to_unit": "rem", "root_font_size_px": 16},
    ),

    # --- construction (9) ---
    "metal-weight-calculator": (
        _s({
            "material": {"type": "string", "enum": ["steel", "stainless_steel", "aluminum", "copper", "brass", "titanium"], "default": "steel", "description": "Metal alloy."},
            "length_m": {"type": "number", "default": 1.0, "description": "Plate/bar length (m)."},
            "width_m": {"type": "number", "default": 0.1, "description": "Width (m)."},
            "thickness_m": {"type": "number", "default": 0.01, "description": "Thickness (m)."},
            "volume_m3": {"type": "number", "description": "Optional direct volume (m³) overriding L*W*T."},
        }),
        {"material": "steel", "length_m": 2.0, "width_m": 0.2, "thickness_m": 0.01},
    ),
    "concrete-calculator": (
        _s({
            "length_m": {"type": "number", "default": 5.0, "description": "Slab length (m)."},
            "width_m": {"type": "number", "default": 4.0, "description": "Slab width (m)."},
            "depth_m": {"type": "number", "default": 0.15, "description": "Slab thickness/depth (m)."},
        }),
        {"length_m": 5.0, "width_m": 4.0, "depth_m": 0.15},
    ),
    "paint-calculator": (
        _s({
            "area_m2": {"type": "number", "default": 40.0, "description": "Surface area to paint (m²)."},
            "coats": {"type": "integer", "default": 2, "description": "Number of coats."},
            "coverage_m2_per_liter": {"type": "number", "default": 10.0, "description": "Paint spread rate (m²/L)."},
        }),
        {"area_m2": 40.0, "coats": 2, "coverage_m2_per_liter": 10.0},
    ),
    "tile-calculator": (
        _s({
            "area_m2": {"type": "number", "default": 20.0, "description": "Floor/wall area (m²)."},
            "tile_width_m": {"type": "number", "default": 0.3, "description": "Single tile width (m)."},
            "tile_length_m": {"type": "number", "default": 0.3, "description": "Single tile length (m)."},
            "waste_percent": {"type": "number", "default": 10.0, "description": "Cutting waste allowance (%)."},
        }),
        {"area_m2": 20.0, "tile_width_m": 0.3, "tile_length_m": 0.3, "waste_percent": 10.0},
    ),
    "stair-stringer-calculator": (
        _s({
            "total_rise_mm": {"type": "number", "default": 2700.0, "description": "Floor-to-floor vertical rise (mm)."},
            "target_riser_mm": {"type": "number", "default": 180.0, "description": "Target step riser height (mm)."},
            "tread_depth_mm": {"type": "number", "default": 250.0, "description": "Horizontal tread depth (mm)."},
        }),
        {"total_rise_mm": 2700, "target_riser_mm": 180, "tread_depth_mm": 250},
    ),
    "roof-pitch-calculator": (
        _s({
            "rise": {"type": "number", "default": 4.0, "description": "Vertical rise."},
            "run": {"type": "number", "default": 12.0, "description": "Horizontal run (> 0)."},
        }),
        {"rise": 4.0, "run": 12.0},
    ),
    "btu-calculator": (
        _s({
            "area_sqft": {"type": "number", "default": 300.0, "description": "Room floor area (sq ft)."},
            "ceiling_height_ft": {"type": "number", "default": 8.0, "description": "Ceiling height (ft)."},
        }),
        {"area_sqft": 350, "ceiling_height_ft": 9},
    ),
    "area-calculator": (
        _s({
            "shape": {"type": "string", "enum": ["rectangle", "circle", "triangle"], "default": "rectangle", "description": "2D geometric shape."},
            "length": {"type": "number", "default": 5.0, "description": "Rectangle length."},
            "width": {"type": "number", "default": 3.0, "description": "Rectangle width."},
            "radius": {"type": "number", "default": 3.0, "description": "Circle radius."},
            "base": {"type": "number", "default": 4.0, "description": "Triangle base."},
            "height": {"type": "number", "default": 3.0, "description": "Triangle height."},
        }),
        {"shape": "circle", "radius": 5.0},
    ),
    "volume-calculator": (
        _s({
            "shape": {"type": "string", "enum": ["box", "cylinder", "sphere"], "default": "box", "description": "3D solid shape."},
            "length": {"type": "number", "default": 2.0, "description": "Box length."},
            "width": {"type": "number", "default": 3.0, "description": "Box width."},
            "height": {"type": "number", "default": 4.0, "description": "Box or cylinder height."},
            "radius": {"type": "number", "default": 2.0, "description": "Cylinder or sphere radius."},
        }),
        {"shape": "cylinder", "radius": 2.0, "height": 5.0},
    ),

    # --- finance_business (10) ---
    "compound-interest-calculator": (
        _s({
            "principal": {"type": "number", "default": 10000.0, "description": "Initial principal amount."},
            "annual_rate_pct": {"type": "number", "default": 7.0, "description": "Annual nominal interest rate (%)."},
            "years": {"type": "number", "default": 10.0, "description": "Investment duration (years)."},
            "compounds_per_year": {"type": "integer", "default": 12, "description": "Compounding periods per year."},
        }),
        {"principal": 10000, "annual_rate_pct": 7.0, "years": 10, "compounds_per_year": 12},
    ),
    "emi-calculator": (
        _s({
            "principal": {"type": "number", "default": 100000.0, "description": "Loan principal."},
            "annual_rate_pct": {"type": "number", "default": 8.0, "description": "Annual interest rate (%)."},
            "years": {"type": "number", "default": 5.0, "description": "Loan tenure in years (or pass 'months')."},
            "months": {"type": "integer", "description": "Optional explicit tenure in months."},
        }),
        {"principal": 100000, "annual_rate_pct": 8.0, "years": 5},
    ),
    "loan-amortization-calculator": (
        _s({
            "principal": {"type": "number", "default": 100000.0, "description": "Loan principal."},
            "annual_rate_pct": {"type": "number", "default": 8.0, "description": "Annual interest rate (%)."},
            "years": {"type": "number", "default": 5.0, "description": "Loan tenure in years."},
        }),
        {"principal": 100000, "annual_rate_pct": 8.0, "years": 5},
    ),
    "profit-margin-calculator": (
        _s({
            "cost": {"type": "number", "default": 60.0, "description": "Unit cost."},
            "revenue": {"type": "number", "default": 100.0, "description": "Selling price / revenue (non-zero)."},
        }),
        {"cost": 60, "revenue": 100},
    ),
    "break-even-calculator": (
        _s({
            "fixed_costs": {"type": "number", "default": 10000.0, "description": "Total fixed costs."},
            "price_per_unit": {"type": "number", "default": 50.0, "description": "Selling price per unit."},
            "variable_cost_per_unit": {"type": "number", "default": 30.0, "description": "Variable cost per unit (< price_per_unit)."},
        }),
        {"fixed_costs": 10000, "price_per_unit": 50, "variable_cost_per_unit": 30},
    ),
    "freelance-rate-calculator": (
        _s({
            "target_annual_income": {"type": "number", "default": 100000.0, "description": "Target net annual income."},
            "annual_expenses": {"type": "number", "default": 15000.0, "description": "Annual business overhead/expenses."},
            "billable_hours_per_year": {"type": "number", "default": 1200.0, "description": "Expected billable hours per year (> 0)."},
        }),
        {"target_annual_income": 100000, "annual_expenses": 15000, "billable_hours_per_year": 1200},
    ),
    "cloud-egress-cost-calculator": (
        _s({
            "egress_gb": {"type": "number", "default": 1000.0, "description": "Monthly outbound data transfer (GB)."},
            "rate_per_gb_usd": {"type": "number", "default": 0.09, "description": "Egress price per GB (USD)."},
            "free_tier_gb": {"type": "number", "default": 100.0, "description": "Included free-tier egress (GB)."},
        }),
        {"egress_gb": 1000, "rate_per_gb_usd": 0.09, "free_tier_gb": 100},
    ),
    "gpa-calculator": (
        _s({
            "grade_points": {"type": "array", "description": "List of course grade points (e.g. [4.0, 3.7, 3.3])."},
            "credits": {"type": "array", "description": "List of matching course credit weights."},
        }),
        {"grade_points": [4.0, 3.7, 3.3], "credits": [3, 4, 3]},
    ),
    "cgpa-to-percentage-calculator": (
        _s({
            "cgpa": {"type": "number", "default": 8.5, "description": "Cumulative GPA score."},
            "scale": {"type": "number", "default": 10.0, "description": "Grading scale (e.g. 10.0 or 4.0)."},
            "multiplier": {"type": "number", "description": "Optional conversion multiplier (default 9.5 for 10-point scale)."},
        }),
        {"cgpa": 8.5, "scale": 10.0},
    ),
    "tip-calculator": (
        _s({
            "bill_amount": {"type": "number", "default": 55.0, "description": "Pre-tip bill subtotal."},
            "tip_percent": {"type": "number", "default": 15.0, "description": "Tip percentage (%)."},
            "people": {"type": "integer", "default": 2, "minimum": 1, "description": "Number of people splitting the bill."},
            "tax_percent": {"type": "number", "default": 0.0, "description": "Optional tax percentage (%)."},
        }),
        {"bill_amount": 80, "tip_percent": 18, "people": 2},
    ),
}


# Specialized utility schemas (others receive clean category-accurate schemas)
UTILITY_SCHEMA_OVERRIDES: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "base64-decoder": (
        _s({"text": {"type": "string", "description": "Valid Base64-encoded ASCII string to decode."}}, required=["text"]),
        {"text": "SGVsbG8gVG9vbEJveDI0"},
    ),
    "case-converter": (
        _s({
            "text": {"type": "string", "description": "Input text to convert."},
            "mode": {"type": "string", "enum": ["upper", "lower", "title", "snake", "kebab", "camel"], "default": "title", "description": "Target casing convention."},
        }, required=["text"]),
        {"text": "Hello ToolBox24 MCP", "mode": "snake"},
    ),
    "text-separator": (
        _s({
            "text": {"type": "string", "description": "Delimited input text."},
            "separator": {"type": "string", "default": ",", "description": "Current delimiter."},
            "new_separator": {"type": "string", "default": "\n", "description": "Replacement delimiter."},
        }, required=["text"]),
        {"text": "a, b, c", "separator": ",", "new_separator": "; "},
    ),
    "html-entity-converter": (
        _s({
            "text": {"type": "string", "description": "HTML or plain text string."},
            "mode": {"type": "string", "enum": ["encode", "decode"], "default": "encode", "description": "Encode or decode HTML entities."},
        }, required=["text"]),
        {"text": "<div class=\"a\">&</div>", "mode": "encode"},
    ),
    "idn-punnycode-converter": (
        _s({
            "text": {"type": "string", "description": "Internationalized domain name or Punycode ASCII label."},
            "mode": {"type": "string", "enum": ["encode", "decode"], "default": "encode", "description": "Encode to ASCII or decode to Unicode."},
        }, required=["text"]),
        {"text": "münchen.de", "mode": "encode"},
    ),
    "morse-converter": (
        _s({
            "text": {"type": "string", "description": "Plain text or Morse code string."},
            "mode": {"type": "string", "enum": ["encode", "decode"], "default": "encode", "description": "Encode or decode Morse."},
        }, required=["text"]),
        {"text": "SOS", "mode": "encode"},
    ),
    "json-validator-beautifier": (
        _s({
            "text": {"type": "string", "description": "Raw JSON string to validate and format."},
            "indent": {"type": "integer", "default": 2, "minimum": 0, "maximum": 8, "description": "Indentation spaces."},
        }, required=["text"]),
        {"text": '{"tool":"toolbox24","version":"0.4.0"}', "indent": 2},
    ),
    "uuid-v4-generator": (
        _s({"count": {"type": "integer", "default": 1, "minimum": 1, "maximum": 100, "description": "Number of UUID v4 strings to generate."}}),
        {"count": 2},
    ),
    "password-generator": (
        _s({
            "length": {"type": "integer", "default": 16, "minimum": 4, "maximum": 256, "description": "Password character length."},
            "symbols": {"type": "boolean", "default": True, "description": "Include punctuation symbols."},
        }),
        {"length": 16, "symbols": True},
    ),
    "random-number-generator": (
        _s({
            "min": {"type": "integer", "default": 1, "description": "Inclusive lower bound."},
            "max": {"type": "integer", "default": 100, "description": "Inclusive upper bound."},
        }),
        {"min": 1, "max": 100},
    ),
    "lorem-ipsum-generator": (
        _s({"paragraphs": {"type": "integer", "default": 1, "minimum": 1, "maximum": 20, "description": "Number of paragraphs to generate."}}),
        {"paragraphs": 2},
    ),
    "utm-link-generator": (
        _s({
            "url": {"type": "string", "default": "https://www.toolbox24.org", "description": "Destination URL."},
            "utm_source": {"type": "string", "description": "Campaign traffic source."},
            "utm_medium": {"type": "string", "description": "Marketing medium."},
            "utm_campaign": {"type": "string", "description": "Campaign name."},
        }),
        {"url": "https://www.toolbox24.org", "utm_source": "github", "utm_medium": "mcp", "utm_campaign": "v040"},
    ),
    "mailto-link-generator": (
        _s({
            "email": {"type": "string", "default": "hello@example.com", "description": "Recipient email address."},
            "subject": {"type": "string", "description": "Optional email subject."},
            "body": {"type": "string", "description": "Optional email body."},
        }),
        {"email": "hello@toolbox24.org", "subject": "Hello"},
    ),
    "whatsapp-link-generator": (
        _s({
            "phone": {"type": "string", "description": "International phone number digits."},
            "message": {"type": "string", "description": "Optional pre-filled message."},
        }),
        {"phone": "15551234567", "message": "Hello"},
    ),
    "paypal-link-generator": (
        _s({
            "username": {"type": "string", "default": "toolbox24", "description": "PayPal.me username."},
            "amount": {"type": "number", "description": "Optional payment amount."},
        }),
        {"username": "toolbox24", "amount": 10},
    ),
    "youtube-timestamp-link-generator": (
        _s({
            "url": {"type": "string", "description": "YouTube watch URL."},
            "seconds": {"type": "integer", "default": 0, "description": "Start timestamp in seconds."},
        }),
        {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "seconds": 42},
    ),
    "signature-generator": (
        _s({"name": {"type": "string", "default": "ToolBox24", "description": "Text to render into an SVG cursive signature."}}),
        {"name": "ToolBox24"},
    ),
    "color-picker": (
        _s({"color": {"type": "string", "default": "#2563eb", "description": "HEX color string (e.g. '#2563eb')."}}),
        {"color": "#2563eb"},
    ),
    "youtube-thumbnail-downloader": (
        _s({"url": {"type": "string", "description": "YouTube video URL or 11-character video ID."}}, required=["url"]),
        {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    ),
    "file-mime-type-checker": (
        _s({"filename": {"type": "string", "default": "example.json", "description": "Filename or path with extension."}}),
        {"filename": "report.pdf"},
    ),
    "password-strength-checker": (
        _s({"password": {"type": "string", "description": "Password string to evaluate."}}, required=["password"]),
        {"password": "Tr0ub4dor&3!Strong"},
    ),
    "gravatar-checker": (
        _s({"email": {"type": "string", "description": "Email address to compute Gravatar MD5 hash URL."}}, required=["email"]),
        {"email": "user@example.com"},
    ),
    "number-to-roman-numerals": (
        _s({"input": {"type": "integer", "minimum": 1, "maximum": 3999, "description": "Integer between 1 and 3999."}}, required=["input"]),
        {"input": 2026},
    ),
    "roman-numerals-to-number": (
        _s({"input": {"type": "string", "description": "Roman numeral string (e.g. 'MMXXVI')."}}, required=["input"]),
        {"input": "MMXXVI"},
    ),
    "number-to-words-converter": (
        _s({"input": {"type": "integer", "description": "Integer to spell out in English words."}}, required=["input"]),
        {"input": 12345},
    ),
    "unix-timestamp-to-date": (
        _s({"input": {"type": "number", "description": "Unix epoch timestamp in seconds."}}, required=["input"]),
        {"input": 1700000000},
    ),
    "date-to-unix-timestamp": (
        _s({"input": {"type": "string", "description": "ISO-8601 date/datetime string (e.g. '2026-01-01T00:00:00Z')."}}, required=["input"]),
        {"input": "2026-01-01T00:00:00Z"},
    ),
    "binary-converter": (
        _s({"text": {"type": "string", "description": "UTF-8 text or space-separated binary bytes."}, "mode": {"type": "string", "enum": ["encode", "decode"], "default": "encode", "description": "Encode text to binary or decode binary to text."}}, required=["text"]),
        {"text": "Hi", "mode": "encode"},
    ),
    "hex-converter": (
        _s({"text": {"type": "string", "description": "UTF-8 text or hexadecimal bytes."}, "mode": {"type": "string", "enum": ["encode", "decode"], "default": "encode", "description": "Encode or decode hex."}}, required=["text"]),
        {"text": "ToolBox24", "mode": "encode"},
    ),
    "ascii-converter": (
        _s({"text": {"type": "string", "description": "Text string to convert to ASCII code points."}}, required=["text"]),
        {"text": "ABC"},
    ),
    "decimal-converter": (
        _s({"text": {"type": "string", "description": "Text string to convert to decimal byte values."}}, required=["text"]),
        {"text": "ABC"},
    ),
    "octal-converter": (
        _s({"text": {"type": "string", "description": "Text string to convert to octal byte values."}}, required=["text"]),
        {"text": "ABC"},
    ),
    "color-converter": (
        _s({
            "value": {"type": "string", "default": "#2563eb", "description": "Color literal."},
            "from_unit": {"type": "string", "default": "hex", "description": "Source color space (hex, rgb, hsl, hsv, cmyk)."},
            "to_unit": {"type": "string", "default": "rgb", "description": "Target color space."},
        }),
        {"value": "#2563eb", "from_unit": "hex", "to_unit": "rgb"},
    ),
}


def resolve_utility_schema_and_example(
    tool_id: str,
    category_slug: str,
    requires_network: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return an accurate JSON Schema and runnable example for any utility tool_id."""
    if tool_id in UTILITY_SCHEMA_OVERRIDES:
        return UTILITY_SCHEMA_OVERRIDES[tool_id]

    if category_slug == "image" or tool_id in ("exif-reader", "image-optimizer", "image-to-base64", "base64-to-image"):
        return (
            _s({
                "data_base64": {"type": "string", "description": "Base64-encoded image bytes."},
                "path": {"type": "string", "description": "Local image path (stdio only)."},
                "quality": {"type": "integer", "default": 85, "minimum": 1, "maximum": 100, "description": "Output quality (1-100)."},
            }),
            {"data_base64": "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"},
        )

    if category_slug == "checker" and requires_network:
        return (
            _s({
                "url": {"type": "string", "description": "Public http(s) URL or hostname to inspect (SSRF-protected against private/loopback IPs)."},
            }, required=["url"]),
            {"url": "https://www.toolbox24.org"},
        )

    if category_slug == "generator":
        return (
            _s({"text": {"type": "string", "description": "Input string to hash or transform."}}, required=["text"]),
            {"text": "ToolBox24"},
        )

    if category_slug == "encoding":
        return (
            _s({"text": {"type": "string", "description": "Input string to encode or decode."}}, required=["text"]),
            {"text": "Hello ToolBox24"},
        )

    if category_slug == "text":
        return (
            _s({"text": {"type": "string", "description": "Input text string to analyze or transform."}}, required=["text"]),
            {"text": "ToolBox24 scientific metrology\nISO 80000"},
        )

    return (
        _s({"text": {"type": "string", "description": "Input text or code payload to process."}}, required=["text"]),
        {"text": "SELECT id, name FROM tools WHERE active = 1"},
    )

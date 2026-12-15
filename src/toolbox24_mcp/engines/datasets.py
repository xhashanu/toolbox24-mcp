"""Zero-bloat physical & engineering reference datasets and iterative solvers.

Includes:
- ASME B36.10M / B36.19M standard pipe schedules + Colebrook-White solver (<= 50 iter, Haaland seed)
- Closed-form IAPWS-IF97 Region 4 water/steam saturation pressure + log/cubic properties (CoolProp optional)
- ASTM B258 AWG wire dimensions/resistance + standard 60/75/90 C engineering ampacity guidelines
- Optical Sellmeier dispersion with explicit wavelength_unit and transmission band validation
- Exact CODATA 2022 fundamental physical constants & IAEA radionuclide half-life/activity table
"""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.diagnostics import evaluate_reynolds

# ---------------------------------------------------------------------------
# 1. ASME B36.10M / B36.19M Pipe Schedules (OD mm, wall thickness mm by schedule)
# ---------------------------------------------------------------------------
_PIPE_SCHEDULES: dict[str, dict[str, Any]] = {
    "1/8": {"od_mm": 10.29, "walls_mm": {"10S": 1.24, "40": 1.73, "80": 2.41}},
    "1/4": {"od_mm": 13.72, "walls_mm": {"10S": 1.65, "40": 2.24, "80": 3.02}},
    "3/8": {"od_mm": 17.15, "walls_mm": {"10S": 1.65, "40": 2.31, "80": 3.20}},
    "1/2": {"od_mm": 21.34, "walls_mm": {"10S": 2.11, "40": 2.77, "80": 3.73, "160": 4.78}},
    "3/4": {"od_mm": 26.67, "walls_mm": {"10S": 2.11, "40": 2.87, "80": 3.91, "160": 5.56}},
    "1": {"od_mm": 33.40, "walls_mm": {"10S": 2.77, "40": 3.38, "80": 4.55, "160": 6.35}},
    "1-1/4": {"od_mm": 42.16, "walls_mm": {"10S": 2.77, "40": 3.56, "80": 4.85, "160": 6.35}},
    "1-1/2": {"od_mm": 48.26, "walls_mm": {"10S": 2.77, "40": 3.68, "80": 5.08, "160": 7.14}},
    "2": {"od_mm": 60.33, "walls_mm": {"10S": 2.77, "40": 3.91, "80": 5.54, "160": 8.74}},
    "2-1/2": {"od_mm": 73.03, "walls_mm": {"10S": 3.05, "40": 5.16, "80": 7.01, "160": 9.53}},
    "3": {"od_mm": 88.90, "walls_mm": {"10S": 3.05, "40": 5.49, "80": 7.62, "160": 11.13}},
    "4": {"od_mm": 114.30, "walls_mm": {"10S": 3.05, "40": 6.02, "80": 8.56, "160": 13.49}},
    "6": {"od_mm": 168.28, "walls_mm": {"10S": 3.40, "40": 7.11, "80": 10.97, "160": 18.26}},
    "8": {"od_mm": 219.08, "walls_mm": {"10S": 3.76, "40": 8.18, "80": 12.70, "160": 23.01}},
    "10": {"od_mm": 273.05, "walls_mm": {"10S": 4.19, "40": 9.27, "80": 15.09, "160": 28.58}},
    "12": {"od_mm": 323.85, "walls_mm": {"10S": 4.57, "40": 10.31, "80": 17.48, "160": 33.32}},
    "16": {"od_mm": 406.40, "walls_mm": {"10S": 4.78, "40": 12.70, "80": 21.44, "160": 40.49}},
    "20": {"od_mm": 508.00, "walls_mm": {"10S": 5.54, "40": 15.09, "80": 26.19, "160": 50.01}},
    "24": {"od_mm": 609.60, "walls_mm": {"10S": 6.35, "40": 17.48, "80": 30.96, "160": 59.54}},
}

# ---------------------------------------------------------------------------
# 2. IAPWS-IF97 Region 4 Saturation Equation + Saturated Water/Steam & Dry Air Tables
# ---------------------------------------------------------------------------
# Official IAPWS-IF97 Region 4 coefficients (Table 34)
_IF97_N = (
    0.11670521452767e4,
    -0.72421316703206e6,
    -0.17073846940092e2,
    0.12020824702470e5,
    -0.32325550322333e7,
    0.14915108613530e2,
    -0.48232657361591e4,
    0.40511340542057e6,
    -0.23855557567849e0,
    0.65017534844798e3,
)

# Saturated water/steam anchor points: (T_K, rho_f kg/m3, rho_g kg/m3, h_f kJ/kg, h_g kJ/kg, mu_f Pa*s, k_f W/mK)
_WATER_SAT_TABLE: tuple[tuple[float, float, float, float, float, float, float], ...] = (
    (273.16, 999.79, 0.004855, 0.0, 2500.9, 1.791e-3, 0.5610),
    (293.15, 998.21, 0.01731, 83.91, 2537.4, 1.002e-3, 0.5984),
    (313.15, 992.22, 0.05124, 167.53, 2573.5, 6.530e-4, 0.6306),
    (333.15, 983.20, 0.1303, 251.18, 2608.8, 4.664e-4, 0.6543),
    (353.15, 971.79, 0.2934, 335.02, 2643.0, 3.543e-4, 0.6700),
    (373.15, 958.35, 0.5977, 419.17, 2675.6, 2.817e-4, 0.6791),
    (393.15, 943.11, 1.121, 503.81, 2705.9, 2.321e-4, 0.6833),
    (423.15, 917.01, 2.548, 632.18, 2745.9, 1.825e-4, 0.6820),
    (473.15, 864.66, 7.861, 852.26, 2792.0, 1.344e-4, 0.6633),
    (523.15, 799.07, 19.95, 1085.8, 2800.9, 1.062e-4, 0.6227),
    (573.15, 712.14, 46.17, 1344.8, 2749.0, 8.585e-5, 0.5477),
    (623.15, 574.71, 113.5, 1670.9, 2563.6, 6.590e-5, 0.4400),
    (647.096, 322.00, 322.0, 2084.3, 2084.3, 3.900e-5, 0.2400),
)

# Dry air at 1 atm (101325 Pa): (T_K, rho kg/m3, cp kJ/kgK, mu Pa*s, k W/mK, Pr)
_DRY_AIR_TABLE: tuple[tuple[float, float, float, float, float, float], ...] = (
    (100.0, 3.556, 1.032, 7.11e-6, 0.00934, 0.786),
    (200.0, 1.746, 1.007, 1.325e-5, 0.0181, 0.737),
    (250.0, 1.395, 1.006, 1.596e-5, 0.0223, 0.720),
    (300.0, 1.161, 1.007, 1.846e-5, 0.0263, 0.707),
    (350.0, 0.9950, 1.009, 2.082e-5, 0.0300, 0.700),
    (400.0, 0.8711, 1.014, 2.301e-5, 0.0338, 0.690),
    (500.0, 0.6964, 1.030, 2.701e-5, 0.0407, 0.684),
    (600.0, 0.5804, 1.051, 3.058e-5, 0.0469, 0.685),
    (800.0, 0.4354, 1.099, 3.698e-5, 0.0573, 0.709),
    (1000.0, 0.3482, 1.141, 4.244e-5, 0.0667, 0.726),
    (1200.0, 0.2902, 1.175, 4.730e-5, 0.0763, 0.728),
    (1500.0, 0.2322, 1.230, 5.570e-5, 0.1000, 0.685),
)

# ---------------------------------------------------------------------------
# 3. ASTM B258 AWG Gauge + Standard 60/75/90 C Engineering Ampacity Guidelines
#    (Engineering reference approximations; dimensions/resistance computed from ASTM B258)
# ---------------------------------------------------------------------------
_AWG_AMPACITY_CU_GUIDELINE: dict[str, tuple[int, int, int]] = {
    # awg_label: (60C_A, 75C_A, 90C_A)
    "14": (15, 20, 25),
    "12": (20, 25, 30),
    "10": (30, 35, 40),
    "8": (40, 50, 55),
    "6": (55, 65, 75),
    "4": (70, 85, 95),
    "3": (85, 100, 115),
    "2": (95, 115, 130),
    "1": (110, 130, 145),
    "1/0": (125, 150, 170),
    "2/0": (145, 175, 195),
    "3/0": (165, 200, 225),
    "4/0": (195, 230, 260),
}
_AWG_ORDER_ASC_SIZE: tuple[str, ...] = (
    "14", "12", "10", "8", "6", "4", "3", "2", "1", "1/0", "2/0", "3/0", "4/0"
)

# ---------------------------------------------------------------------------
# 4. Optical Sellmeier Dispersion Coefficients (wavelength lambda in um)
#    n^2(lambda) = 1 + sum_i (B_i * lambda^2 / (lambda^2 - C_i))
# ---------------------------------------------------------------------------
_SELLMEIER_MATERIALS: dict[str, dict[str, Any]] = {
    "N-BK7": {
        "aliases": ("bk7", "n-bk7", "nbk7"),
        "lambda_min_um": 0.30,
        "lambda_max_um": 2.50,
        "terms": (
            (1.03961212, 0.00600069867),
            (0.231792344, 0.0200179144),
            (1.01046945, 103.560653),
        ),
        "abbe_vd": 64.17,
        "reference": "SCHOTT N-BK7 / RefractiveIndex.INFO",
    },
    "fused_silica": {
        "aliases": ("fused_silica", "sio2", "silica", "quartz"),
        "lambda_min_um": 0.21,
        "lambda_max_um": 3.71,
        "terms": (
            (0.6961663, 0.0684043**2),
            (0.4079426, 0.1162414**2),
            (0.8974794, 9.896161**2),
        ),
        "abbe_vd": 67.82,
        "reference": "Malitson (1965) J. Opt. Soc. Am. 55, 1205",
    },
    "sapphire": {
        "aliases": ("sapphire", "al2o3", "sapphire_o"),
        "lambda_min_um": 0.20,
        "lambda_max_um": 5.00,
        "terms": (
            (1.4313493, 0.0726631**2),
            (0.65054713, 0.1193242**2),
            (5.3414021, 18.028251**2),
        ),
        "abbe_vd": 72.2,
        "reference": "Malitson & Dodge (1972) ordinary ray",
    },
    "CaF2": {
        "aliases": ("caf2", "calcium_fluoride"),
        "lambda_min_um": 0.23,
        "lambda_max_um": 9.70,
        "terms": (
            (0.5675888, 0.050263605**2),
            (0.4710914, 0.1003909**2),
            (3.8484723, 34.649040**2),
        ),
        "abbe_vd": 95.23,
        "reference": "Malitson (1963) Appl. Opt. 2, 1103",
    },
    "ZnSe": {
        "aliases": ("znse", "zinc_selenide"),
        "lambda_min_um": 0.54,
        "lambda_max_um": 18.2,
        "terms": (
            (4.45813734, 0.200859853**2),
            (0.467216334, 0.391371166**2),
            (2.89566290, 47.1362108**2),
        ),
        "abbe_vd": None,
        "reference": "Connolly et al. (1979) / RefractiveIndex.INFO",
    },
    "Si": {
        "aliases": ("si", "silicon"),
        "lambda_min_um": 1.20,
        "lambda_max_um": 14.0,
        "terms": (
            (10.6684293, 0.301516485**2),
            (0.0030434748, 1.13475115**2),
            (1.54133408, 1104.0**2),
        ),
        "abbe_vd": None,
        "reference": "Salzberg & Villa (1957) / RefractiveIndex.INFO",
    },
}

# ---------------------------------------------------------------------------
# 5. CODATA 2022 Fundamental Constants & IAEA Radionuclides
# ---------------------------------------------------------------------------
_CODATA_2022: dict[str, dict[str, Any]] = {
    "c": {"name": "Speed of light in vacuum", "value": 299792458.0, "uncertainty": 0.0, "unit": "m/s", "exact": True},
    "h": {"name": "Planck constant", "value": 6.62607015e-34, "uncertainty": 0.0, "unit": "J·s", "exact": True},
    "hbar": {"name": "Reduced Planck constant", "value": 1.0545718176461565e-34, "uncertainty": 0.0, "unit": "J·s", "exact": True},
    "e": {"name": "Elementary charge", "value": 1.602176634e-19, "uncertainty": 0.0, "unit": "C", "exact": True},
    "k_B": {"name": "Boltzmann constant", "value": 1.380649e-23, "uncertainty": 0.0, "unit": "J/K", "exact": True},
    "N_A": {"name": "Avogadro constant", "value": 6.02214076e23, "uncertainty": 0.0, "unit": "mol⁻¹", "exact": True},
    "R": {"name": "Molar gas constant", "value": 8.31446261815324, "uncertainty": 0.0, "unit": "J/(mol·K)", "exact": True},
    "G": {"name": "Newtonian constant of gravitation", "value": 6.67430e-11, "uncertainty": 1.5e-15, "unit": "m³/(kg·s²)", "exact": False},
    "sigma": {"name": "Stefan-Boltzmann constant", "value": 5.6703744191844294e-8, "uncertainty": 0.0, "unit": "W/(m²·K⁴)", "exact": True},
    "epsilon_0": {"name": "Vacuum electric permittivity", "value": 8.8541878188e-12, "uncertainty": 1.4e-21, "unit": "F/m", "exact": False},
    "mu_0": {"name": "Vacuum magnetic permeability", "value": 1.25663706127e-6, "uncertainty": 2.0e-16, "unit": "N/A²", "exact": False},
    "m_e": {"name": "Electron mass", "value": 9.1093837139e-31, "uncertainty": 2.8e-40, "unit": "kg", "exact": False},
    "m_p": {"name": "Proton mass", "value": 1.67262192595e-27, "uncertainty": 5.2e-37, "unit": "kg", "exact": False},
    "g_n": {"name": "Standard acceleration of gravity", "value": 9.80665, "uncertainty": 0.0, "unit": "m/s²", "exact": True},
}

_IAEA_NUCLIDES: dict[str, dict[str, Any]] = {
    "Co-60": {"name": "Cobalt-60", "half_life_s": 1.66344e8, "half_life_human": "5.2714 y", "decay_mode": "beta-", "atomic_mass_u": 59.9338, "primary_gamma_mev": [1.1732, 1.3325]},
    "Cs-137": {"name": "Cesium-137", "half_life_s": 9.489e8, "half_life_human": "30.08 y", "decay_mode": "beta-", "atomic_mass_u": 136.9071, "primary_gamma_mev": [0.6617]},
    "Ir-192": {"name": "Iridium-192", "half_life_s": 6.3789e6, "half_life_human": "73.83 d", "decay_mode": "beta-/EC", "atomic_mass_u": 191.9626, "primary_gamma_mev": [0.3165, 0.4681]},
    "Tc-99m": {"name": "Technetium-99m", "half_life_s": 21624.1, "half_life_human": "6.0067 h", "decay_mode": "IT", "atomic_mass_u": 98.9063, "primary_gamma_mev": [0.1405]},
    "F-18": {"name": "Fluorine-18", "half_life_s": 6586.2, "half_life_human": "109.77 min", "decay_mode": "beta+", "atomic_mass_u": 18.0009, "primary_gamma_mev": [0.5110]},
    "I-131": {"name": "Iodine-131", "half_life_s": 693379.0, "half_life_human": "8.0252 d", "decay_mode": "beta-", "atomic_mass_u": 130.9061, "primary_gamma_mev": [0.3645]},
    "Am-241": {"name": "Americium-241", "half_life_s": 1.365e10, "half_life_human": "432.6 y", "decay_mode": "alpha", "atomic_mass_u": 241.0568, "primary_gamma_mev": [0.0595]},
    "U-235": {"name": "Uranium-235", "half_life_s": 2.221e16, "half_life_human": "7.038e8 y", "decay_mode": "alpha", "atomic_mass_u": 235.0439, "primary_gamma_mev": [0.1857]},
    "U-238": {"name": "Uranium-238", "half_life_s": 1.410e17, "half_life_human": "4.468e9 y", "decay_mode": "alpha", "atomic_mass_u": 238.0508, "primary_gamma_mev": [0.0496]},
    "Pu-239": {"name": "Plutonium-239", "half_life_s": 7.608e11, "half_life_human": "24110 y", "decay_mode": "alpha", "atomic_mass_u": 239.0522, "primary_gamma_mev": [0.0516]},
    "H-3": {"name": "Tritium", "half_life_s": 3.888e8, "half_life_human": "12.32 y", "decay_mode": "beta-", "atomic_mass_u": 3.0160, "primary_gamma_mev": []},
    "C-14": {"name": "Carbon-14", "half_life_s": 1.799e11, "half_life_human": "5700 y", "decay_mode": "beta-", "atomic_mass_u": 14.0032, "primary_gamma_mev": []},
    "Sr-90": {"name": "Strontium-90", "half_life_s": 9.085e8, "half_life_human": "28.79 y", "decay_mode": "beta-", "atomic_mass_u": 89.9077, "primary_gamma_mev": []},
    "Ra-226": {"name": "Radium-226", "half_life_s": 5.049e10, "half_life_human": "1600 y", "decay_mode": "alpha", "atomic_mass_u": 226.0254, "primary_gamma_mev": [0.1862]},
    "Rn-222": {"name": "Radon-222", "half_life_s": 330350.0, "half_life_human": "3.8235 d", "decay_mode": "alpha", "atomic_mass_u": 222.0176, "primary_gamma_mev": [0.5100]},
}


# ---------------------------------------------------------------------------
# Solvers & Lookup Functions
# ---------------------------------------------------------------------------

def iapws_if97_psat_pa(temp_k: float) -> float:
    """Closed-form IAPWS-IF97 Region 4 saturation vapor pressure of water (Pa).

    Valid for 273.15 K <= T <= 647.096 K (accurate to < 0.001%).
    """
    if temp_k < 273.15 or temp_k > 647.096:
        raise ToolError(
            f"IAPWS-IF97 saturation temperature {temp_k:.2f} K out of bounds [273.15 K, 647.096 K] (0.00 °C to 373.946 °C)."
        )
    n = _IF97_N
    theta = temp_k + n[8] / (temp_k - n[9])
    a = theta * theta + n[0] * theta + n[1]
    b = n[2] * theta * theta + n[3] * theta + n[4]
    c = n[5] * theta * theta + n[6] * theta + n[7]
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        raise ToolError(f"IAPWS-IF97 discriminant error at T={temp_k} K.")
    p_mpa = (2.0 * c / (-b + math.sqrt(disc))) ** 4
    return p_mpa * 1e6


def _log_or_linear_interp(
    table: tuple[tuple[float, ...], ...],
    x: float,
    col: int,
    *,
    log_space: bool = False,
) -> float:
    if x <= table[0][0]:
        return table[0][col]
    if x >= table[-1][0]:
        return table[-1][col]
    for i in range(len(table) - 1):
        x0, x1 = table[i][0], table[i + 1][0]
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            y0, y1 = table[i][col], table[i + 1][col]
            if log_space and y0 > 0 and y1 > 0:
                return math.exp(math.log(y0) + t * (math.log(y1) - math.log(y0)))
            return y0 + t * (y1 - y0)
    return table[-1][col]


def solve_colebrook_white(reynolds: float, rel_roughness: float, max_iter: int = 50) -> tuple[float, int]:
    """Solve Darcy friction factor via Colebrook-White with Haaland seed (hard-capped <= 50 iterations)."""
    if reynolds <= 0:
        raise ToolError("Reynolds number must be > 0.")
    if reynolds < 2300.0:
        return 64.0 / reynolds, 1

    # Haaland explicit initial approximation
    inv_sqrt_f = -1.8 * math.log10((rel_roughness / 3.7) ** 1.11 + 6.9 / reynolds)
    f = 1.0 / (inv_sqrt_f * inv_sqrt_f)
    cap = min(max(1, int(max_iter)), 50)
    for it in range(1, cap + 1):
        rhs = -2.0 * math.log10(rel_roughness / 3.7 + 2.51 / (reynolds * math.sqrt(f)))
        f_new = 1.0 / (rhs * rhs)
        if abs(f_new - f) < 1e-12:
            return f_new, it
        f = f_new
    return f, cap


def _lookup_pipe_schedule(params: dict[str, Any]) -> dict[str, Any]:
    nps = str(params.get("nps", "2")).strip().replace('"', "")
    sched = str(params.get("schedule", "40")).strip().upper()
    if nps not in _PIPE_SCHEDULES:
        raise ToolError(f"Unknown NPS {nps!r}. Available NPS sizes: {list(_PIPE_SCHEDULES.keys())}.")
    entry = _PIPE_SCHEDULES[nps]
    walls = entry["walls_mm"]
    if sched not in walls:
        raise ToolError(f"Schedule {sched!r} not available for NPS {nps!r}. Available schedules: {list(walls.keys())}.")
    od_mm = entry["od_mm"]
    wt_mm = walls[sched]
    id_mm = round(od_mm - 2.0 * wt_mm, 4)
    area_m2 = math.pi * ((id_mm / 1000.0) / 2.0) ** 2
    return {
        "nps": nps,
        "schedule": sched,
        "od_mm": od_mm,
        "wall_thickness_mm": wt_mm,
        "id_mm": id_mm,
        "id_m": round(id_mm / 1000.0, 6),
        "internal_area_m2": round(area_m2, 8),
        "citation": {"standard": "ASME B36.10M / B36.19M", "canonical_url": "https://www.toolbox24.org/calculators"},
    }


def _recommend_next_nps_colebrook(
    flow_m3_s: float,
    current_diam_m: float,
    schedule: str,
    rho: float,
    mu: float,
    roughness_m: float,
    max_velocity_m_s: float = 3.0,
    max_grad_pa_m: float = 400.0,
) -> str:
    """Solve directly for the smallest ASME NPS strictly larger than current_diam_m
    satisfying both velocity <= max_velocity_m_s and Colebrook-White gradient <= max_grad_pa_m.
    """
    sched = schedule.strip().upper() or "40"
    candidates: list[tuple[float, str, str]] = []
    for nps, entry in _PIPE_SCHEDULES.items():
        walls = entry["walls_mm"]
        if sched in walls:
            id_mm = round(entry["od_mm"] - 2.0 * walls[sched], 4)
            if id_mm > 0:
                candidates.append((id_mm / 1000.0, nps, sched))
    if not candidates and sched != "40":
        for nps, entry in _PIPE_SCHEDULES.items():
            walls = entry["walls_mm"]
            if "40" in walls:
                id_mm = round(entry["od_mm"] - 2.0 * walls["40"], 4)
                if id_mm > 0:
                    candidates.append((id_mm / 1000.0, nps, "40"))
    candidates.sort(key=lambda item: item[0])

    for cand_d, nps, cand_sched in candidates:
        if cand_d <= current_diam_m + 1e-9:
            continue
        area = math.pi * (cand_d / 2.0) ** 2
        vel = flow_m3_s / area
        if vel > max_velocity_m_s:
            continue
        re = (rho * vel * cand_d) / mu
        f_d, _ = solve_colebrook_white(re, roughness_m / cand_d, max_iter=50)
        grad = f_d * (1.0 / cand_d) * (rho * vel * vel / 2.0)
        if grad <= max_grad_pa_m:
            return (
                f'NPS {nps}" Sch {cand_sched} (ID {cand_d * 1000.0:.1f} mm: '
                f"v = {vel:.2f} m/s, ΔP/L = {grad:.1f} Pa/m)"
            )
    return f'NPS > 24" Sch {sched} (parallel headers or custom sizing required)'


def _calc_darcy_weisbach_drop(params: dict[str, Any]) -> dict[str, Any]:
    q = float(params.get("flow_rate_m3_s", 0.005))
    length_m = float(params.get("length_m", 100.0))
    roughness_m = float(params.get("roughness_m", 4.5e-5))
    rho = float(params.get("density_kg_m3", 998.2))
    mu = float(params.get("viscosity_pa_s", 1.002e-3))

    if q <= 0 or length_m <= 0 or rho <= 0 or mu <= 0 or roughness_m < 0:
        raise ToolError("flow_rate_m3_s, length_m, density_kg_m3, and viscosity_pa_s must be > 0 (roughness_m >= 0).")

    pipe_meta: dict[str, Any] | None = None
    if params.get("diameter_m") is not None:
        diam_m = float(params["diameter_m"])
    else:
        pipe_meta = _lookup_pipe_schedule({"nps": params.get("nps", "2"), "schedule": params.get("schedule", "40")})
        diam_m = pipe_meta["id_m"]

    if diam_m <= 0:
        raise ToolError("Pipe internal diameter must be > 0.")

    area = math.pi * (diam_m / 2.0) ** 2
    vel = q / area
    re_num = (rho * vel * diam_m) / mu
    rel_rough = roughness_m / diam_m
    f_darcy, iterations = solve_colebrook_white(re_num, rel_rough, max_iter=50)
    dp_pa = f_darcy * (length_m / diam_m) * (rho * vel * vel / 2.0)
    head_loss_m = dp_pa / (rho * 9.80665)
    grad_pa_m = dp_pa / length_m

    diag = evaluate_reynolds(re_num)
    # Remove self-referential darcy-weisbach-drop hint inherited from evaluate_reynolds
    diag["recommendations"] = [
        r for r in diag.get("recommendations", []) if "darcy-weisbach-drop" not in r
    ]
    needs_upsize = False
    if vel > 3.0:
        diag["status"] = "WARN"
        diag["warnings"].append(f"Liquid velocity ({vel:.2f} m/s) exceeds 3.0 m/s erosion/water-hammer guideline.")
        needs_upsize = True
    if grad_pa_m > 400.0:
        diag["status"] = "WARN"
        diag["warnings"].append(f"Pressure gradient ({grad_pa_m:.1f} Pa/m) exceeds 400 Pa/m piping guideline.")
        needs_upsize = True
    if needs_upsize:
        target_sched = pipe_meta["schedule"] if pipe_meta else str(params.get("schedule", "40"))
        next_nps = _recommend_next_nps_colebrook(
            flow_m3_s=q,
            current_diam_m=diam_m,
            schedule=target_sched,
            rho=rho,
            mu=mu,
            roughness_m=roughness_m,
        )
        diag["recommendations"].append(
            f"Upsize pipe to {next_nps} to satisfy both <= 3.0 m/s velocity and <= 400 Pa/m pressure-gradient guidelines."
        )

    out: dict[str, Any] = {
        "diameter_m": round(diam_m, 6),
        "velocity_m_s": round(vel, 4),
        "reynolds_number": round(re_num, 2),
        "relative_roughness": round(rel_rough, 8),
        "darcy_friction_factor": round(f_darcy, 6),
        "solver_iterations": iterations,
        "pressure_drop_pa": round(dp_pa, 2),
        "pressure_drop_kpa": round(dp_pa / 1000.0, 4),
        "head_loss_m": round(head_loss_m, 4),
        "pressure_gradient_pa_m": round(grad_pa_m, 2),
        "diagnostics": diag,
        "citation": {"standard": "Colebrook-White / ASME B36.10M", "canonical_url": "https://www.toolbox24.org/calculators"},
    }
    if pipe_meta:
        out["nps"] = pipe_meta["nps"]
        out["schedule"] = pipe_meta["schedule"]
    return out


def _lookup_fluid_properties(params: dict[str, Any]) -> dict[str, Any]:
    fluid = str(params.get("fluid", "water")).strip().lower()
    backend_pref = str(params.get("backend", "auto")).strip().lower()
    if backend_pref not in ("auto", "coolprop", "table"):
        raise ToolError(f"Unsupported backend {backend_pref!r}; expected 'auto', 'coolprop', or 'table'.")

    if params.get("temperature_k") is not None:
        t_k = float(params["temperature_k"])
    elif params.get("temperature_c") is not None:
        t_k = float(params["temperature_c"]) + 273.15
    else:
        t_k = 293.15
    p_pa = float(params.get("pressure_pa", 101325.0))
    if not math.isfinite(t_k) or t_k <= 0.0:
        raise ToolError("Temperature must be finite and > 0 K.")
    if not math.isfinite(p_pa) or p_pa <= 0.0:
        raise ToolError("pressure_pa must be finite and > 0 Pa.")

    # Optional CoolProp delegation when [thermo] extra is installed (and not forced to 'table')
    if backend_pref in ("auto", "coolprop"):
        try:
            from CoolProp.CoolProp import PropsSI  # type: ignore[import-not-found]

            cp_fluid = "Water" if fluid in ("water", "steam", "h2o") else ("Air" if fluid in ("air", "dry_air") else str(params["fluid"]))
            rho = float(PropsSI("D", "T", t_k, "P", p_pa, cp_fluid))
            cp = float(PropsSI("C", "T", t_k, "P", p_pa, cp_fluid))
            mu = float(PropsSI("V", "T", t_k, "P", p_pa, cp_fluid))
            k_th = float(PropsSI("L", "T", t_k, "P", p_pa, cp_fluid))
            return {
                "fluid": cp_fluid,
                "backend": "coolprop_helmholtz_eos",
                "is_interpolated": False,
                "temperature_k": t_k,
                "temperature_c": round(t_k - 273.15, 4),
                "pressure_pa": p_pa,
                "density_kg_m3": rho,
                "cp_j_kg_k": cp,
                "viscosity_pa_s": mu,
                "thermal_conductivity_w_m_k": k_th,
                "citation": {"standard": "CoolProp / Helmholtz EOS (IAPWS-95)", "canonical_url": "https://www.toolbox24.org/calculators"},
            }
        except ImportError as exc:
            if backend_pref == "coolprop":
                raise ToolError("CoolProp backend requested but CoolProp is not installed (`pip install 'toolbox24-mcp[thermo]'`).") from exc
        except (ValueError, RuntimeError) as exc:
            if backend_pref == "coolprop":
                raise ToolError(f"CoolProp evaluation failed: {exc}") from exc

    if fluid in ("water", "steam", "h2o"):
        p_sat = iapws_if97_psat_pa(t_k)
        rho_f = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 1, log_space=False)
        rho_g = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 2, log_space=True)
        h_f = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 3, log_space=False)
        h_g = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 4, log_space=False)
        mu_f = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 5, log_space=True)
        k_f = _log_or_linear_interp(_WATER_SAT_TABLE, t_k, 6, log_space=False)
        rel_p_diff = abs(p_pa - p_sat) / max(p_sat, 1.0)
        phase = "saturated_or_boiling" if rel_p_diff < 0.02 else ("compressed_liquid" if p_pa > p_sat else "superheated_vapor")
        warnings: list[str] = []
        recs: list[str] = [f"At P={p_pa:.0f} Pa and T={t_k - 273.15:.2f} °C, Psat={p_sat:.1f} Pa ({phase})."]
        if phase != "saturated_or_boiling":
            warnings.append(
                f"Requested pressure ({p_pa:.0f} Pa) is away from saturation ({p_sat:.1f} Pa); "
                "pure-Python table backend returns saturation-line values only without pressure-dependent EOS."
            )
            recs.append("Install optional `pip install 'toolbox24-mcp[thermo]'` for full single-phase compressed/superheated properties.")
        return {
            "fluid": "water",
            "backend": "iapws_if97_region4_plus_saturated_table",
            "psat_method": "iapws_if97_region4_closed_form",
            "property_method": "log_linear_table_interpolation_saturation_only",
            "is_interpolated": True,
            "table_anchor_count": len(_WATER_SAT_TABLE),
            "temperature_k": round(t_k, 4),
            "temperature_c": round(t_k - 273.15, 4),
            "pressure_pa": p_pa,
            "saturation_pressure_pa": round(p_sat, 2),
            "saturation_pressure_kpa": round(p_sat / 1000.0, 5),
            "saturated_liquid_density_kg_m3": round(rho_f, 3),
            "saturated_vapor_density_kg_m3": round(rho_g, 5),
            "h_f_kj_kg": round(h_f, 3),
            "h_g_kj_kg": round(h_g, 3),
            "h_fg_kj_kg": round(h_g - h_f, 3),
            "liquid_viscosity_pa_s": float(f"{mu_f:.4e}"),
            "liquid_thermal_conductivity_w_m_k": round(k_f, 4),
            "diagnostics": {
                "status": "WARN" if warnings else "OK",
                "regime": phase,
                "physical_bounds_ok": True,
                "warnings": warnings,
                "recommendations": recs,
            },
            "citation": {"standard": "IAPWS-IF97 Region 4 (Psat) + NIST/IAPWS Saturated Table", "canonical_url": "https://www.toolbox24.org/calculators"},
        }

    if fluid in ("air", "dry_air"):
        if t_k < 100.0 or t_k > 1500.0:
            raise ToolError(f"Dry air temperature {t_k:.2f} K out of bounds [100 K, 1500 K].")
        rho_1atm = _log_or_linear_interp(_DRY_AIR_TABLE, t_k, 1, log_space=True)
        rho = rho_1atm * (p_pa / 101325.0)
        cp = _log_or_linear_interp(_DRY_AIR_TABLE, t_k, 2, log_space=False)
        mu = _log_or_linear_interp(_DRY_AIR_TABLE, t_k, 3, log_space=True)
        k_th = _log_or_linear_interp(_DRY_AIR_TABLE, t_k, 4, log_space=False)
        pr = _log_or_linear_interp(_DRY_AIR_TABLE, t_k, 5, log_space=False)
        return {
            "fluid": "dry_air",
            "backend": "nist_table_ideal_gas_scaled",
            "property_method": "log_linear_table_interpolation_1atm_ideal_gas_density",
            "is_interpolated": True,
            "table_anchor_count": len(_DRY_AIR_TABLE),
            "temperature_k": round(t_k, 4),
            "temperature_c": round(t_k - 273.15, 4),
            "pressure_pa": p_pa,
            "density_kg_m3": round(rho, 5),
            "cp_kj_kg_k": round(cp, 4),
            "viscosity_pa_s": float(f"{mu:.4e}"),
            "thermal_conductivity_w_m_k": round(k_th, 5),
            "prandtl_number": round(pr, 4),
            "citation": {"standard": "NIST Dry Air Reference Table", "canonical_url": "https://www.toolbox24.org/calculators"},
        }

    raise ToolError(
        f"Unsupported fluid {fluid!r}. Built-in fluids: 'water'/'steam', 'air'. "
        "Install optional extra `pip install 'toolbox24-mcp[thermo]'` for CoolProp fluids."
    )


def _awg_to_num(label: str) -> float:
    clean = label.strip().upper()
    if clean in ("0", "1/0"):
        return 0.0
    if clean in ("00", "2/0"):
        return -1.0
    if clean in ("000", "3/0"):
        return -2.0
    if clean in ("0000", "4/0"):
        return -3.0
    return float(clean)


def _lookup_awg_ampacity(params: dict[str, Any]) -> dict[str, Any]:
    mat = str(params.get("material", "copper")).strip().lower()
    if mat not in ("copper", "aluminum"):
        raise ToolError(f"Unsupported conductor material {mat!r}; expected 'copper' or 'aluminum'.")
    temp_c = int(params.get("temp_rating_c", 75))
    if temp_c not in (60, 75, 90):
        raise ToolError(f"Unsupported temp_rating_c {temp_c}; expected 60, 75, or 90.")
    col_idx = {60: 0, 75: 1, 90: 2}[temp_c]
    al_factor = 0.78 if mat == "aluminum" else 1.0
    rho = 1.7241e-8 if mat == "copper" else 2.8264e-8

    target_current = params.get("target_current_a")
    if target_current is not None and params.get("awg") is None:
        i_req = float(target_current)
        if i_req <= 0:
            raise ToolError("target_current_a must be > 0.")
        chosen: str | None = None
        for g in _AWG_ORDER_ASC_SIZE:
            rated = round(_AWG_AMPACITY_CU_GUIDELINE[g][col_idx] * al_factor)
            if rated >= i_req:
                chosen = g
                break
        if chosen is None:
            raise ToolError(f"target_current_a={i_req} A exceeds 4/0 AWG guideline; use parallel conductors or kcmil sizing.")
        awg_str = chosen
    else:
        awg_str = str(params.get("awg", "12")).strip().upper()

    n = _awg_to_num(awg_str)
    if n < -3.0 or n > 40.0:
        raise ToolError(f"AWG {awg_str!r} out of ASTM B258 range [4/0 (-3) to 40 AWG].")
    dia_mm = 0.127 * (92.0 ** ((36.0 - n) / 39.0))
    area_mm2 = math.pi * (dia_mm / 2.0) ** 2
    r_ohm_km = (rho / (area_mm2 * 1e-6)) * 1000.0

    amp_tuple = _AWG_AMPACITY_CU_GUIDELINE.get(awg_str)
    amp_guideline = round(amp_tuple[col_idx] * al_factor) if amp_tuple else None

    diag = {
        "status": "OK",
        "regime": f"{temp_c}C_{mat}_guideline",
        "physical_bounds_ok": True,
        "warnings": [],
        "recommendations": [
            "Ampacity values are standard 60/75/90 °C engineering reference approximations; apply local electrical code derating for ambient temperature and conduit fill."
        ],
    }
    if target_current is not None and amp_guideline is not None and float(target_current) > amp_guideline:
        diag["status"] = "FAIL"
        diag["warnings"].append(
            f"Target current {float(target_current):.1f} A exceeds {awg_str} AWG {temp_c} °C guideline ({amp_guideline} A)."
        )

    return {
        "awg": awg_str,
        "material": mat,
        "temp_rating_c": temp_c,
        "diameter_mm": round(dia_mm, 4),
        "area_mm2": round(area_mm2, 4),
        "dc_resistance_ohm_per_km_20c": round(r_ohm_km, 4),
        "ampacity_guideline_a": amp_guideline,
        "diagnostics": diag,
        "citation": {"standard": "ASTM B258", "canonical_url": "https://www.toolbox24.org/calculators"},
    }


def _lookup_optical_dispersion(params: dict[str, Any]) -> dict[str, Any]:
    raw_mat = str(params.get("material", "N-BK7")).strip()
    low_mat = raw_mat.lower()
    mat_key: str | None = None
    for k, info in _SELLMEIER_MATERIALS.items():
        if low_mat == k.lower() or low_mat in info["aliases"]:
            mat_key = k
            break
    if mat_key is None:
        raise ToolError(
            f"Unknown optical material {raw_mat!r}. Available: {list(_SELLMEIER_MATERIALS.keys())}."
        )
    if params.get("wavelength") is None:
        raise ToolError("Missing required parameter 'wavelength'.")
    wl = float(params["wavelength"])
    wl_unit = str(params.get("wavelength_unit", "nm")).strip().lower()
    if wl_unit not in ("nm", "um", "µm", "μm"):
        raise ToolError(f"Unsupported wavelength_unit {wl_unit!r}; expected 'nm' or 'um'.")
    wl_um = wl / 1000.0 if wl_unit == "nm" else wl

    mat = _SELLMEIER_MATERIALS[mat_key]
    if wl_um < mat["lambda_min_um"] or wl_um > mat["lambda_max_um"]:
        raise ToolError(
            f"Wavelength {wl} {wl_unit} ({wl_um:.4f} µm) is outside {mat_key} valid transmission band "
            f"[{mat['lambda_min_um']} µm, {mat['lambda_max_um']} µm] "
            f"([{mat['lambda_min_um'] * 1000:.0f} nm, {mat['lambda_max_um'] * 1000:.0f} nm])."
        )

    def _n(lam: float) -> float:
        l2 = lam * lam
        n2 = 1.0 + sum((b * l2) / (l2 - c) for b, c in mat["terms"])
        return math.sqrt(n2)

    n_val = _n(wl_um)
    dl = 1e-4
    dn_dl = (_n(wl_um + dl) - _n(wl_um - dl)) / (2.0 * dl)
    n_g = n_val - wl_um * dn_dl

    return {
        "material": mat_key,
        "wavelength_nm": round(wl_um * 1000.0, 4),
        "wavelength_um": round(wl_um, 6),
        "refractive_index_n": round(n_val, 6),
        "group_index_ng": round(n_g, 6),
        "abbe_number_vd": mat["abbe_vd"],
        "valid_band_um": [mat["lambda_min_um"], mat["lambda_max_um"]],
        "citation": {"standard": mat["reference"], "canonical_url": "https://www.toolbox24.org/calculators"},
    }


def _lookup_codata_iaea(params: dict[str, Any]) -> dict[str, Any]:
    kind = str(params.get("kind", "constant")).strip().lower()
    key = str(params.get("key", "")).strip()
    if kind == "constant":
        if not key:
            return {"kind": "constant", "available_keys": list(_CODATA_2022.keys()), "constants": _CODATA_2022}
        for k, v in _CODATA_2022.items():
            if k.lower() == key.lower():
                rel_u = (v["uncertainty"] / abs(v["value"])) if v["value"] else 0.0
                return {
                    "kind": "constant",
                    "symbol": k,
                    **v,
                    "relative_uncertainty": rel_u,
                    "citation": {"standard": "CODATA 2022", "canonical_url": "https://www.toolbox24.org/calculators"},
                }
        raise ToolError(f"Unknown CODATA 2022 constant {key!r}. Available: {list(_CODATA_2022.keys())}.")

    if kind == "nuclide":
        if not key:
            return {"kind": "nuclide", "available_nuclides": list(_IAEA_NUCLIDES.keys()), "nuclides": _IAEA_NUCLIDES}
        for k, v in _IAEA_NUCLIDES.items():
            if k.lower() == key.lower():
                t_half = v["half_life_s"]
                decay_const = math.log(2.0) / t_half
                spec_act_bq_g = (decay_const * 6.02214076e23) / v["atomic_mass_u"]
                return {
                    "kind": "nuclide",
                    "nuclide": k,
                    **v,
                    "decay_constant_s_inv": float(f"{decay_const:.6e}"),
                    "specific_activity_bq_per_g": float(f"{spec_act_bq_g:.6e}"),
                    "citation": {"standard": "IAEA LiveChart of Nuclides", "canonical_url": "https://www.toolbox24.org/calculators"},
                }
        raise ToolError(f"Unknown radionuclide {key!r}. Available: {list(_IAEA_NUCLIDES.keys())}.")

    raise ToolError(f"Unsupported kind {kind!r}; expected 'constant' or 'nuclide'.")


_DATASET_VERSIONS: dict[str, dict[str, str]] = {
    "pipe_schedules": {
        "dataset_version": "2022.1",
        "edition": "ASME B36.10M-2022 / B36.19M-2022",
        "source_authority": "ASME",
        "valid_range": "NPS 1/8 to NPS 24 (Schedules 10S, 40, 80, 160)",
    },
    "iapws_steam": {
        "dataset_version": "1997-R4.1",
        "edition": "IAPWS-IF97 Region 4 (2007 rev.)",
        "source_authority": "IAPWS",
        "valid_range": "273.15 K to 647.096 K (saturation line)",
    },
    "dry_air": {
        "dataset_version": "2023.1",
        "edition": "NIST Chemistry WebBook / Lemmon et al. (2000)",
        "source_authority": "NIST",
        "valid_range": "100 K to 1500 K at 101325 Pa",
    },
    "awg_wire": {
        "dataset_version": "2018.1",
        "edition": "ASTM B258-18 / NEC Table 310.16",
        "source_authority": "ASTM / NFPA",
        "valid_range": "4/0 AWG (-3) to 40 AWG; ampacity guidelines 14 AWG to 4/0 AWG",
    },
    "sellmeier_optics": {
        "dataset_version": "2024.1",
        "edition": "SCHOTT / Malitson / RefractiveIndex.INFO",
        "source_authority": "ISO 12123 / Optical Glass Catalogs",
        "valid_range": "Material-specific transmission bands (0.20 um to 18.2 um)",
    },
    "codata_2022": {
        "dataset_version": "2022.0",
        "edition": "CODATA 2022 Recommended Values (May 2024)",
        "source_authority": "CODATA / NIST",
        "valid_range": "Exact SI defining constants + recommended uncertainties",
    },
    "iaea_nuclides": {
        "dataset_version": "2024.1",
        "edition": "IAEA LiveChart of Nuclides / ENSDF",
        "source_authority": "IAEA Nuclear Data Section",
        "valid_range": "15 common medical, industrial, and calibration radionuclides",
    },
}


def _dataset_sha256(payload: Any) -> str:
    import hashlib
    import json

    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def get_reference_dataset(dataset: str) -> dict[str, Any]:
    """Return a full curated, versioned dataset dictionary for MCP Resource toolbox24://reference/{dataset}."""
    key = dataset.strip().lower().replace("-", "_")
    if key == "index":
        return {
            "datasets": {
                k: {**meta, "resource_uri": f"toolbox24://reference/{k}"}
                for k, meta in _DATASET_VERSIONS.items()
            }
        }
    if key == "pipe_schedules":
        return {"dataset": "pipe_schedules", "standard": "ASME B36.10M / B36.19M", **_DATASET_VERSIONS["pipe_schedules"], "sha256": _dataset_sha256(_PIPE_SCHEDULES), "data": _PIPE_SCHEDULES}
    if key == "iapws_steam":
        rows = [list(r) for r in _WATER_SAT_TABLE]
        return {
            "dataset": "iapws_steam",
            "standard": "IAPWS-IF97 Region 4",
            **_DATASET_VERSIONS["iapws_steam"],
            "sha256": _dataset_sha256(rows),
            "columns": ["T_K", "rho_f_kg_m3", "rho_g_kg_m3", "h_f_kj_kg", "h_g_kj_kg", "mu_f_pa_s", "k_f_w_mk"],
            "rows": rows,
        }
    if key == "dry_air":
        rows = [list(r) for r in _DRY_AIR_TABLE]
        return {
            "dataset": "dry_air",
            "standard": "NIST Dry Air Reference",
            **_DATASET_VERSIONS["dry_air"],
            "sha256": _dataset_sha256(rows),
            "columns": ["T_K", "rho_kg_m3", "cp_kj_kgk", "mu_pa_s", "k_w_mk", "Pr"],
            "rows": rows,
        }
    if key == "awg_wire":
        return {"dataset": "awg_wire", "standard": "ASTM B258 + 60/75/90C engineering guidelines", **_DATASET_VERSIONS["awg_wire"], "sha256": _dataset_sha256(_AWG_AMPACITY_CU_GUIDELINE), "copper_guidelines_a": _AWG_AMPACITY_CU_GUIDELINE}
    if key == "sellmeier_optics":
        mats = list(_SELLMEIER_MATERIALS.keys())
        return {"dataset": "sellmeier_optics", "standard": "RefractiveIndex.INFO", **_DATASET_VERSIONS["sellmeier_optics"], "sha256": _dataset_sha256(mats), "materials": mats}
    if key == "codata_2022":
        return {"dataset": "codata_2022", "standard": "CODATA 2022", **_DATASET_VERSIONS["codata_2022"], "sha256": _dataset_sha256(_CODATA_2022), "constants": _CODATA_2022}
    if key == "iaea_nuclides":
        return {"dataset": "iaea_nuclides", "standard": "IAEA LiveChart", **_DATASET_VERSIONS["iaea_nuclides"], "sha256": _dataset_sha256(_IAEA_NUCLIDES), "nuclides": _IAEA_NUCLIDES}
    return {
        "error": f"Unknown reference dataset {dataset!r}.",
        "available": ["index", "pipe_schedules", "iapws_steam", "dry_air", "awg_wire", "sellmeier_optics", "codata_2022", "iaea_nuclides"],
    }


def execute(func_name: str, params: dict[str, Any], context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dispatch high-moat engineering dataset & solver calls."""
    handlers = {
        "pipe-schedule-lookup": _lookup_pipe_schedule,
        "darcy-weisbach-drop": _calc_darcy_weisbach_drop,
        "fluid-properties-lookup": _lookup_fluid_properties,
        "awg-ampacity-lookup": _lookup_awg_ampacity,
        "optical-dispersion-lookup": _lookup_optical_dispersion,
        "codata-iaea-constants": _lookup_codata_iaea,
    }
    fn = handlers.get(func_name)
    if fn is None:
        raise ToolError(f"Unknown dataset tool {func_name!r}.")
    return fn(params)

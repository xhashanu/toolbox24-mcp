"""Shared post-export SQLite catalog patcher, indexer, and SHA-256 integrity contract.

Called by BOTH full MySQL export (``scripts/export_from_mysql.py``) and offline
``--patch-sqlite`` runs so v0.4.0 aliases, gauge pressure units, reference dataset
tools, expression indexes, and deterministic ``catalog_sha256`` never drift.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from fractions import Fraction
from typing import Any

SCHEMA_VERSION = "0.5.1"

# Exact NIST SP 811 lbf/in²: (0.45359237 kg * 9.80665 m/s²) / (0.0254 m)² = 8896443230521 / 1290320000 Pa
_PSI_FACTOR = Fraction(8896443230521, 1290320000)
_KSI_FACTOR = _PSI_FACTOR * 1000  # 8896443230521 / 1290320 Pa
_PSIG_OFFSET = Fraction(101325, 1) / _PSI_FACTOR  # 130741674000000 / 8896443230521 psi

# Exact NIST SP 811 pressure overrides replacing limit_denominator(10**4) export approximations
EXACT_PRESSURE_FACTOR_OVERRIDES: tuple[tuple[str, str], ...] = (
    ("psi", f"{_PSI_FACTOR.numerator}/{_PSI_FACTOR.denominator}"),
    ("pound_per_square_inch", f"{_PSI_FACTOR.numerator}/{_PSI_FACTOR.denominator}"),
    ("pound_force_per_square_inch", f"{_PSI_FACTOR.numerator}/{_PSI_FACTOR.denominator}"),
    ("pound_force_square_inch", f"{_PSI_FACTOR.numerator}/{_PSI_FACTOR.denominator}"),
    ("ksi", f"{_KSI_FACTOR.numerator}/{_KSI_FACTOR.denominator}"),
    ("kilopound_per_square_inch", f"{_KSI_FACTOR.numerator}/{_KSI_FACTOR.denominator}"),
    ("kip_force_per_square_inch", f"{_KSI_FACTOR.numerator}/{_KSI_FACTOR.denominator}"),
    ("kip_force_square_inch", f"{_KSI_FACTOR.numerator}/{_KSI_FACTOR.denominator}"),
)

# Affine gauge pressure units added deterministically to the pressure category
GAUGE_PRESSURE_UNITS: tuple[tuple[str, str, str, str, str, str, str, str, str], ...] = (
    (
        "pressure",
        "psig",
        "psig",
        "Pound-force/sq. inch (gauge)",
        "psig",
        f"{_PSI_FACTOR.numerator}/{_PSI_FACTOR.denominator}",
        f"{_PSIG_OFFSET.numerator}/{_PSIG_OFFSET.denominator}",
        "affine",
        json.dumps(["psig", "psi_g", "psi (gauge)", "pound_force_per_square_inch_gauge"]),
    ),
    (
        "pressure",
        "barg",
        "barg",
        "Bar (gauge)",
        "barg",
        "100000",
        "1.01325",
        "affine",
        json.dumps(["barg", "bar_g", "bar (gauge)"]),
    ),
    (
        "pressure",
        "kpag",
        "kpag",
        "Kilopascal (gauge)",
        "kPag",
        "1000",
        "101.325",
        "affine",
        json.dumps(["kpag", "kpa_g", "kpa (gauge)"]),
    ),
)

# High-frequency unit aliases missing from upstream PHP export
EXTRA_UNIT_ALIASES: tuple[tuple[str, int, str, str], ...] = (
    # (alias, is_case_sensitive, category_slug, unit_key)
    ("btu", 0, "energy", "btu_it"),
    ("BTU", 1, "energy", "btu_it"),
    ("btu_it", 0, "energy", "btu_it"),
    ("btu_th", 0, "energy", "btu_th"),
    ("fl oz", 0, "volume", "fluid_ounce_us"),
    ("fl_oz", 0, "volume", "fluid_ounce_us"),
    ("floz", 0, "volume", "fluid_ounce_us"),
    ("fl oz uk", 0, "volume", "fluid_ounce_uk"),
    ("fl oz us", 0, "volume", "fluid_ounce_us"),
    ("ton", 0, "weight", "short_ton"),
    ("short ton", 0, "weight", "short_ton"),
    ("long ton", 0, "weight", "long_ton"),
    ("metric ton", 0, "weight", "metric_ton"),
    ("psig", 0, "pressure", "psig"),
    ("barg", 0, "pressure", "barg"),
    ("kpag", 0, "pressure", "kpag"),
    ("kPag", 1, "pressure", "kpag"),
    ("psia", 0, "pressure", "psi"),
    ("bara", 0, "pressure", "bar"),
    ("kpaa", 0, "pressure", "kilopascal"),
    ("kPaa", 1, "pressure", "kilopascal"),
    ("m3", 0, "volume", "cubic_meter"),
    ("m^3", 0, "volume", "cubic_meter"),
    ("cm3", 0, "volume", "cubic_centimeter"),
    ("cm^3", 0, "volume", "cubic_centimeter"),
    ("mm3", 0, "volume", "cubic_millimeter"),
    ("ft3", 0, "volume", "cubic_foot"),
    ("in3", 0, "volume", "cubic_inch"),
    ("m2", 0, "area", "square_meter"),
    ("m^2", 0, "area", "square_meter"),
    ("cm2", 0, "area", "square_centimeter"),
    ("mm2", 0, "area", "square_millimeter"),
    ("ft2", 0, "area", "square_foot"),
    ("in2", 0, "area", "square_inch"),
    ("uF", 1, "electrostatic-capacitance", "microfarad"),
    ("uH", 1, "inductance", "microhenry"),
    ("uA", 1, "current", "microampere"),
    ("uV", 1, "electric-potential", "microvolt"),
    ("uW", 1, "power", "microwatt"),
    ("um", 1, "length", "micrometer"),
    ("ug", 1, "weight", "microgram"),
    ("us", 1, "time", "microsecond"),
    ("uL", 1, "volume", "microliter"),
    ("uJ", 1, "energy", "microjoule"),
    ("uPa", 1, "pressure", "micropascal"),
    ("uS", 1, "electric-conductance", "microsiemens"),
    ("uT", 1, "magnetic-flux-density", "microtesla"),
    ("C", 1, "charge", "coulomb"),
    ("mpg", 0, "fuel-economy", "miles_per_gallon_us"),
    ("mpg us", 0, "fuel-economy", "miles_per_gallon_us"),
    ("mpg uk", 0, "fuel-economy", "miles_per_gallon_uk"),
)

# High-moat pure-Python physical & engineering dataset tools (Phase 3)
DATASET_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "tool_id": "pipe-schedule-lookup",
        "slug": "pipe-schedule-lookup",
        "name": "ASME Pipe Schedule Lookup (B36.10M / B36.19M)",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Look up ASME B36.10M/B36.19M standard pipe OD, wall thickness, ID, and flow area by NPS and schedule.",
        "formula": "ID = OD - 2*t; A = pi * ID^2 / 4",
        "iso_standard": "ASME B36.10M / B36.19M",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "pipe-schedule-lookup",
        "input_schema": {
            "type": "object",
            "properties": {
                "nps": {"type": "string", "description": "Nominal pipe size (e.g. '2', '4', '1/2', '6')"},
                "schedule": {"type": "string", "default": "40", "description": "Schedule ('10S', '40', '80', '160')"},
            },
            "required": ["nps"],
        },
        "example": {"nps": "2", "schedule": "40"},
        "keywords": "pipe schedule nps asme b36.10m diameter wall thickness id od",
    },
    {
        "tool_id": "darcy-weisbach-drop",
        "slug": "darcy-weisbach-drop",
        "name": "Darcy-Weisbach & Colebrook-White Pipe Pressure Drop",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute pipe friction factor (Colebrook-White), Reynolds regime, head loss, pressure drop, and next-NPS sizing hint.",
        "formula": "dP = f * (L/D) * (rho * v^2 / 2)",
        "iso_standard": "ISO 4064 / ASME B36.10M",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "darcy-weisbach-drop",
        "input_schema": {
            "type": "object",
            "properties": {
                "flow_rate_m3_s": {"type": "number"},
                "diameter_m": {"type": "number"},
                "nps": {"type": "string"},
                "schedule": {"type": "string", "default": "40"},
                "length_m": {"type": "number", "default": 100.0},
                "roughness_m": {"type": "number", "default": 4.5e-5},
                "density_kg_m3": {"type": "number", "default": 998.2},
                "viscosity_pa_s": {"type": "number", "default": 1.002e-3},
            },
            "required": ["flow_rate_m3_s"],
        },
        "example": {"flow_rate_m3_s": 0.005, "nps": "2", "schedule": "40", "length_m": 100.0},
        "keywords": "darcy weisbach colebrook white friction factor pipe pressure drop head loss reynolds",
    },
    {
        "tool_id": "fluid-properties-lookup",
        "slug": "fluid-properties-lookup",
        "name": "Thermophysical Fluid Properties (IAPWS-IF97 Water/Steam & Dry Air)",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Closed-form IAPWS-IF97 Region 4 water/steam saturation and NIST dry-air properties (delegates to CoolProp if installed).",
        "formula": "IAPWS-IF97 Region 4 Psat(T) & property interpolation",
        "iso_standard": "IAPWS-IF97 / NIST",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "fluid-properties-lookup",
        "input_schema": {
            "type": "object",
            "properties": {
                "fluid": {"type": "string", "default": "water", "description": "'water'/'steam' or 'air' (or CoolProp fluid if installed)"},
                "temperature_c": {"type": "number"},
                "temperature_k": {"type": "number"},
                "pressure_pa": {"type": "number", "default": 101325.0},
                "backend": {"type": "string", "enum": ["auto", "coolprop", "table"], "default": "auto", "description": "Property backend ('auto', 'coolprop' full EOS, or 'table' saturation interpolation)."},
            },
        },
        "example": {"fluid": "water", "temperature_c": 100.0},
        "keywords": "iapws if97 steam table water vapor pressure saturation density viscosity enthalpy air coolprop",
    },
    {
        "tool_id": "awg-ampacity-lookup",
        "slug": "awg-ampacity-lookup",
        "name": "ASTM B258 AWG Wire Dimensions, Resistance & Ampacity Guidelines",
        "category_slug": "calculators",
        "sub_category": "industrial_electrical",
        "tool_type": "calculator",
        "short_desc": "Compute exact ASTM B258 AWG diameter, area, DC resistance, and 60/75/90 C engineering ampacity guidelines or select minimum AWG.",
        "formula": "d_n = 0.127 * 92^((36 - n) / 39) mm",
        "iso_standard": "ASTM B258 / IEC 60228",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "awg-ampacity-lookup",
        "input_schema": {
            "type": "object",
            "properties": {
                "awg": {"type": "string", "description": "Wire gauge (e.g. '12', '4/0', '14')"},
                "target_current_a": {"type": "number", "description": "Optional current to recommend minimum AWG"},
                "material": {"type": "string", "default": "copper"},
                "temp_rating_c": {"type": "integer", "default": 75},
            },
        },
        "example": {"awg": "12", "material": "copper", "temp_rating_c": 75},
        "keywords": "awg wire gauge ampacity astm b258 resistance copper aluminum conductor sizing",
    },
    {
        "tool_id": "optical-dispersion-lookup",
        "slug": "optical-dispersion-lookup",
        "name": "Optical Refractive Index & Sellmeier Dispersion Lookup",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Compute refractive index n(lambda), group index n_g, and Abbe number via Sellmeier dispersion equations with transmission band checks.",
        "formula": "n^2(lambda) = 1 + sum(B_i * lambda^2 / (lambda^2 - C_i))",
        "iso_standard": "ISO 12123 / RefractiveIndex.INFO",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "optical-dispersion-lookup",
        "input_schema": {
            "type": "object",
            "properties": {
                "material": {"type": "string", "default": "N-BK7"},
                "wavelength": {"type": "number", "default": 587.56},
                "wavelength_unit": {"type": "string", "enum": ["nm", "um"], "default": "nm"},
            },
            "required": ["material", "wavelength"],
        },
        "example": {"material": "N-BK7", "wavelength": 587.56, "wavelength_unit": "nm"},
        "keywords": "optical refractive index sellmeier dispersion bk7 fused silica sapphire caf2 znse silicon glass",
    },
    {
        "tool_id": "codata-iaea-constants",
        "slug": "codata-iaea-constants",
        "name": "CODATA 2022 Physical Constants & IAEA Radionuclide Lookup",
        "category_slug": "calculators",
        "sub_category": "physics_engineering",
        "tool_type": "calculator",
        "short_desc": "Look up exact CODATA 2022 fundamental constants (with uncertainties) or IAEA radionuclide half-life, decay mode, and specific activity.",
        "formula": "A_spec = ln(2) * N_A / (t_half * M)",
        "iso_standard": "CODATA 2022 / IAEA LiveChart",
        "canonical_url": "https://www.toolbox24.org/calculators",
        "engine_module": "toolbox24_mcp.engines.datasets",
        "engine_func": "codata-iaea-constants",
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["constant", "nuclide"], "default": "constant"},
                "key": {"type": "string", "description": "Constant key/symbol (e.g. 'c', 'h', 'k_B', 'N_A') or nuclide (e.g. 'Co-60', 'Cs-137')"},
            },
        },
        "example": {"kind": "nuclide", "key": "Co-60"},
        "keywords": "codata 2022 physical constants planck boltzmann avogadro iaea radionuclide isotope half life decay",
    },
)


def compute_catalog_sha256(conn: sqlite3.Connection) -> str:
    """Compute a canonical, deterministic SHA-256 content digest across catalog tables."""
    hasher = hashlib.sha256()
    queries = (
        ("categories", "SELECT slug, key, name, discipline_group, kind, base_unit_key, coherent_si_unit, isq_dimension, all_pairs_active, bridge_id FROM categories ORDER BY slug"),
        ("units", "SELECT category_slug, unit_key, slug, name, symbol, factor_to_si, offset_to_si, conversion_type FROM units ORDER BY category_slug, unit_key"),
        ("unit_aliases", "SELECT alias, is_case_sensitive, category_slug, unit_key FROM unit_aliases ORDER BY alias, is_case_sensitive, category_slug, unit_key"),
        ("inactive_pairs", "SELECT category_slug, from_key, to_key FROM inactive_pairs ORDER BY category_slug, from_key, to_key"),
        ("tools", "SELECT tool_id, slug, category_slug, tool_type, engine_module, engine_func, requires_network FROM tools ORDER BY tool_id"),
        ("bridges", "SELECT bridge_id, category_slug, config_json FROM bridges ORDER BY bridge_id"),
    )
    for table_name, sql in queries:
        hasher.update(f"TABLE:{table_name}\n".encode())
        for row in conn.execute(sql):
            line = "\t".join("" if v is None else str(v) for v in row) + "\n"
            hasher.update(line.encode())
    return hasher.hexdigest()


def apply_catalog_postprocess(conn: sqlite3.Connection) -> dict[str, Any]:
    """Apply v0.4.1 catalog enrichments, exact NIST SP 811 pressure factors, indexes, FTS rebuild, and SHA-256 hash."""
    # 0. Enforce exact NIST SP 811 rational factors for psi/ksi variants
    for u_key, exact_factor in EXACT_PRESSURE_FACTOR_OVERRIDES:
        conn.execute(
            "UPDATE units SET factor_to_si = ? WHERE category_slug = 'pressure' AND unit_key = ?",
            (exact_factor, u_key),
        )

    # 1. Upsert affine gauge pressure units
    for unit_row in GAUGE_PRESSURE_UNITS:
        conn.execute(
            """
            INSERT OR REPLACE INTO units (
                category_slug, unit_key, slug, name, symbol,
                factor_to_si, offset_to_si, conversion_type, aliases
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            unit_row,
        )

    # Refresh pressure category unit_count & active_pair_count
    p_count = conn.execute("SELECT COUNT(*) FROM units WHERE category_slug = 'pressure'").fetchone()[0]
    p_inactive = conn.execute("SELECT COUNT(*) FROM inactive_pairs WHERE category_slug = 'pressure'").fetchone()[0]
    p_active_pairs = max(0, p_count * max(0, p_count - 1) - p_inactive)
    conn.execute(
        "UPDATE categories SET unit_count = ?, active_pair_count = ? WHERE slug = 'pressure'",
        (p_count, p_active_pairs),
    )

    # 2. Upsert high-frequency aliases (only if target unit exists)
    for alias, is_cs, cat_slug, u_key in EXTRA_UNIT_ALIASES:
        exists = conn.execute(
            "SELECT 1 FROM units WHERE category_slug = ? AND unit_key = ? LIMIT 1",
            (cat_slug, u_key),
        ).fetchone()
        if exists:
            conn.execute(
                """
                INSERT OR IGNORE INTO unit_aliases (alias, is_case_sensitive, category_slug, unit_key)
                VALUES (?, ?, ?, ?)
                """,
                (alias, is_cs, cat_slug, u_key),
            )

    # 3. Upsert Phase 3 high-moat physical dataset tools + 15 engineering_science tools
    from catalog_schemas import (
        CALCULATOR_SCHEMA_OVERRIDES,
        ENGINEERING_SCIENCE_TOOLS,
        resolve_utility_schema_and_example,
    )

    # Ensure keywords column exists on tools (for external-content tools_fts)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(tools)").fetchall()}
    has_keywords = "keywords" in cols

    for tool in (*DATASET_TOOLS, *ENGINEERING_SCIENCE_TOOLS):
        if has_keywords:
            conn.execute(
                """
                INSERT OR REPLACE INTO tools (
                    tool_id, slug, name, category_slug, sub_category, tool_type,
                    short_desc, formula, iso_standard, canonical_url,
                    engine_module, engine_func, input_schema_json, example_json,
                    requires_extra, requires_network, search_tier, keywords
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tool["tool_id"],
                    tool["slug"],
                    tool["name"],
                    tool["category_slug"],
                    tool["sub_category"],
                    tool["tool_type"],
                    tool["short_desc"],
                    tool["formula"],
                    tool["iso_standard"],
                    tool["canonical_url"],
                    tool["engine_module"],
                    tool["engine_func"],
                    json.dumps(tool["input_schema"], separators=(",", ":"), ensure_ascii=False),
                    json.dumps(tool["example"], separators=(",", ":"), ensure_ascii=False),
                    None,
                    0,
                    1,
                    tool["keywords"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT OR REPLACE INTO tools (
                    tool_id, slug, name, category_slug, sub_category, tool_type,
                    short_desc, formula, iso_standard, canonical_url,
                    engine_module, engine_func, input_schema_json, example_json,
                    requires_extra, requires_network, search_tier
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tool["tool_id"],
                    tool["slug"],
                    tool["name"],
                    tool["category_slug"],
                    tool["sub_category"],
                    tool["tool_type"],
                    tool["short_desc"],
                    tool["formula"],
                    tool["iso_standard"],
                    tool["canonical_url"],
                    tool["engine_module"],
                    tool["engine_func"],
                    json.dumps(tool["input_schema"], separators=(",", ":"), ensure_ascii=False),
                    json.dumps(tool["example"], separators=(",", ":"), ensure_ascii=False),
                    None,
                    0,
                    1,
                ),
            )
            conn.execute("DELETE FROM tools_fts WHERE tool_id = ?", (tool["tool_id"],))
            conn.execute(
                """
                INSERT INTO tools_fts (tool_id, category_slug, tool_type, name, short_desc, keywords)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    tool["tool_id"],
                    tool["category_slug"],
                    tool["tool_type"],
                    tool["name"],
                    tool["short_desc"],
                    tool["keywords"],
                ),
            )

    # 3b. Apply authoritative JSON Schemas & runnable worked examples to all calculators & utilities
    for tid, (schema_obj, ex_obj) in CALCULATOR_SCHEMA_OVERRIDES.items():
        conn.execute(
            "UPDATE tools SET input_schema_json = ?, example_json = ? WHERE tool_id = ?",
            (
                json.dumps(schema_obj, separators=(",", ":"), ensure_ascii=False),
                json.dumps(ex_obj, separators=(",", ":"), ensure_ascii=False),
                tid,
            ),
        )

    # 3c. P0/P1/P2 Bridge & Calculator Scientific Corrections + Realistic Examples + Metadata
    # Fix radiation_equivalent_energy: Sv -> Gy via D = H / w_R (ICRP Publication 103)
    rad_eq_cfg = {
        "engine_id": "radiation_equivalent_energy",
        "badge": "Radiological Protection & ICRP 103 Weighting",
        "title": "Equivalent Dose to Physical Absorbed Dose Bridge",
        "description": "Convert radiation-protection equivalent dose H (Sv) to physical absorbed dose D = H / w_R (Gy) using ICRP Publication 103 radiation weighting factors (w_R). Equivalent dose does not represent physical thermal energy.",
        "governing_law_forward": "D = H / w_R",
        "governing_law_reverse": "H = D × w_R",
        "operation": "divide",
        "input_var": "H",
        "input_var_name": "Radiation Equivalent Dose",
        "input_base_unit": "Sv",
        "preset_var": "w_R",
        "preset_var_name": "ICRP 103 Radiation Weighting Factor",
        "preset_unit": "Sv/Gy",
        "constant_symbol": None,
        "constant_value": 1,
        "constant_unit": None,
        "is_temperature_affine": False,
        "output_var": "D",
        "output_var_name": "Physical Absorbed Dose",
        "output_base_unit": "Gy",
        "primary_output_key": "grays",
        "primary_output_symbol": "Gy",
        "allow_reverse": True,
        "dimensional_transformation": "[Sv] ÷ [w_R] → [Gy]",
        "presets": {
            "photons_electrons": {"label": "Photons, Electrons & Muons (w_R = 1)", "value": 1.0, "ref_condition": "w_R = 1 (ICRP 103)"},
            "protons": {"label": "Protons & Charged Pions (w_R = 2)", "value": 2.0, "ref_condition": "w_R = 2 (ICRP 103)"},
            "neutrons_fission": {"label": "Fission Neutrons ~1 MeV (w_R = 10)", "value": 10.0, "ref_condition": "w_R = 10 (ICRP 103)"},
            "alpha_heavy_ions": {"label": "Alpha Particles & Heavy Ions (w_R = 20)", "value": 20.0, "ref_condition": "w_R = 20 (ICRP 103)"},
            "custom": {"label": "Custom Radiation Weighting Factor w_R...", "value": 1.0, "ref_condition": "User defined"},
        },
        "default_preset_key": "photons_electrons",
        "outputs": {
            "grays": {"badge": "SI Absorbed Dose", "symbol": "Gy", "name": "Grays", "factor_from_si": 1, "precision": 6},
            "milligrays": {"badge": "Clinical Dosimetry", "symbol": "mGy", "name": "Milligrays", "factor_from_si": 1000, "precision": 4},
            "micrograys": {"badge": "Environmental", "symbol": "µGy", "name": "Micrograys", "factor_from_si": 1000000, "precision": 4},
            "rads": {"badge": "CGS / Legacy", "symbol": "rad", "name": "Rads", "factor_from_si": 100, "precision": 4},
        },
        "target_hub_slug": "radiation-absorbed-dose",
        "category_slug": "radiation-equivalent-dose",
    }
    conn.execute(
        "UPDATE bridges SET config_json = ? WHERE bridge_id = 'radiation_equivalent_energy'",
        (json.dumps(rad_eq_cfg, separators=(",", ":"), ensure_ascii=False),),
    )
    rad_eq_schema = {
        "type": "object",
        "properties": {
            "value": {"type": "number", "minimum": 0, "description": "Radiation Equivalent Dose (Sv)"},
            "input_unit": {"type": "string", "description": "Optional unit in radiation-equivalent-dose"},
            "preset": {"type": "string", "enum": list(rad_eq_cfg["presets"].keys()), "default": "photons_electrons"},
            "custom_value": {"type": "number", "exclusiveMinimum": 0, "description": "Custom w_R weighting factor (>= 1)"},
            "direction": {"type": "string", "enum": ["forward", "reverse"], "default": "forward"},
        },
        "required": ["value"],
    }
    conn.execute(
        """
        UPDATE tools
        SET name = ?, short_desc = ?, formula = ?, iso_standard = ?, input_schema_json = ?, example_json = ?
        WHERE tool_id = 'bridge:radiation_equivalent_energy'
        """,
        (
            rad_eq_cfg["title"],
            rad_eq_cfg["description"],
            "D = H / w_R",
            "ICRP Publication 103, ISO 80000-10:2019",
            json.dumps(rad_eq_schema, separators=(",", ":"), ensure_ascii=False),
            json.dumps({"value": 0.005, "preset": "alpha_heavy_ions"}, separators=(",", ":"), ensure_ascii=False),
        ),
    )

    # Fix surface_tension_capillary_pressure: Young-Laplace with explicit contact_angle_deg
    cap_row = conn.execute(
        "SELECT config_json, input_schema_json FROM bridges b JOIN tools t ON t.tool_id = 'bridge:' || b.bridge_id WHERE b.bridge_id = 'surface_tension_capillary_pressure'"
    ).fetchone()
    if cap_row is not None:
        cap_cfg = json.loads(cap_row[0])
        cap_cfg["governing_law_forward"] = "ΔP = 2γ cos(θ) / r"
        cap_cfg["governing_law_reverse"] = "ΔP = 2γ cos(θ) / r"
        cap_cfg["description"] = (
            "Calculate Young-Laplace capillary meniscus pressure ΔP = 2γ cos(θ) / r across microfluidic pores, "
            "capillary tubes, and spherical droplets (θ = 0° for spherical droplet or complete wetting)."
        )
        conn.execute(
            "UPDATE bridges SET config_json = ? WHERE bridge_id = 'surface_tension_capillary_pressure'",
            (json.dumps(cap_cfg, separators=(",", ":"), ensure_ascii=False),),
        )
        cap_schema = json.loads(cap_row[1])
        cap_props = cap_schema.setdefault("properties", {})
        cap_props["contact_angle_deg"] = {
            "type": "number",
            "default": 0.0,
            "minimum": 0.0,
            "maximum": 180.0,
            "description": "Liquid-solid contact angle theta in degrees (0-180; 0 for spherical droplet or complete wetting).",
        }
        conn.execute(
            "UPDATE tools SET short_desc = ?, formula = ?, input_schema_json = ?, example_json = ? WHERE tool_id = 'bridge:surface_tension_capillary_pressure'",
            (
                cap_cfg["description"],
                "ΔP = 2γ cos(θ) / r",
                json.dumps(cap_schema, separators=(",", ":"), ensure_ascii=False),
                json.dumps({"value": 0.0728, "preset": "tube_05mm", "contact_angle_deg": 0.0}, separators=(",", ":"), ensure_ascii=False),
            ),
        )

    # Realistic examples for bridges (replacing generic value=10)
    _BRIDGE_REALISTIC_VALUES: dict[str, float] = {
        "acceleration_angular_torque": 25.0,
        "acceleration_inertial_force": 9.81,
        "angle_arc_length": 45.0,
        "area_hydraulic_force": 0.005,
        "capacitance_stored_charge": 1e-4,
        "charge_discharge_current": 3600.0,
        "concentration_molar_to_mass": 0.5,
        "concentration_solution_solute_mass": 15.0,
        "conductance_ohms_law": 0.05,
        "conductivity_conductor_conductance": 5.96e7,
        "current_power_transfer": 12.5,
        "data_storage_transfer_time": 1000.0,
        "data_transfer_volume_duration": 100.0,
        "density_material_mass": 7850.0,
        "electric_field_displacement": 1000.0,
        "electric_potential_power": 230.0,
        "energy_power_duration": 3600000.0,
        "flow_mass_to_volumetric": 2.5,
        "flow_molar_mass_rate": 0.1,
        "flow_volumetric_to_mass": 0.01,
        "force_gravitational_mass": 980.665,
        "frequency_electromagnetic_wavelength": 2.4e9,
        "fuel_consumption_trip_volume": 7.5,
        "fuel_economy_trip_volume": 30.0,
        "fuel_efficiency_mass_combustion": 44.0,
        "fuel_efficiency_volume_combustion": 34.2,
        "heat_density_surface_energy": 5000.0,
        "heat_flux_density_total_power": 1200.0,
        "heat_transfer_coefficient_cooling": 25.0,
        "illumination_luminous_flux": 500.0,
        "image_resolution_linear_pixels": 300.0,
        "inductance_flux_linkage": 0.01,
        "length_travel_time": 1000.0,
        "linear_charge_total": 1e-6,
        "linear_current_total": 50.0,
        "luminance_emitted_intensity": 250.0,
        "luminous_intensity_flux": 100.0,
        "magnetic_field_strength_core": 800.0,
        "magnetic_flux_core_density": 0.015,
        "magnetic_flux_density_area": 1.2,
        "magnetic_permeability_induction": 1.256e-3,
        "magnetomotive_force_field": 500.0,
        "mass_flux_density_total": 2.0,
        "moisture_vapor_diffusion_flux": 1.5e-6,
        "moment_of_force_power": 150.0,
        "moment_of_inertia_torque": 0.5,
        "permeability_darcy_flow": 1e-12,
        "power_energy_duration": 1500.0,
        "pressure_gradient_pipeline_drop": 250.0,
        "pressure_hydraulic_force": 15000000.0,
        "radiation_absorbed_energy": 0.05,
        "radiation_activity_decays": 37000.0,
        "radiation_equivalent_energy": 0.005,
        "radiation_exposure_charge": 0.000258,
        "resistance_ohms_law": 100.0,
        "resistivity_conductor_resistance": 1.68e-8,
        "sound_intensity_power": 0.001,
        "specific_fuel_consumption_engine": 0.22,
        "specific_heat_capacity_sensible": 4184.0,
        "specific_volume_bulk": 0.001,
        "speed_travel_time": 25.0,
        "surface_charge_total": 1e-5,
        "surface_current_total": 15.0,
        "surface_tension_capillary_pressure": 0.0728,
        "temperature_interval_expansion": 50.0,
        "temperature_thermal_expansion": 80.0,
        "thermal_conductivity_heat_flux": 45.0,
        "thermal_expansion_elongation": 1.2e-5,
        "thermal_resistance_heat_flow": 0.5,
        "time_travel_distance": 60.0,
        "torque_rotational_power": 80.0,
        "typography_points_to_pixels": 12.0,
        "velocity_angular_power": 157.08,
        "viscosity_dynamic_to_kinematic": 0.001,
        "viscosity_kinematic_to_dynamic": 1e-6,
        "volume_charge_total": 1e-4,
        "volume_dry_material_mass": 5.0,
        "volume_lumber_material_mass": 100.0,
        "volume_material_mass": 2.0,
        "weight_material_volume": 78.5,
    }
    for bid, real_val in _BRIDGE_REALISTIC_VALUES.items():
        b_row = conn.execute("SELECT example_json FROM tools WHERE tool_id = ?", (f"bridge:{bid}",)).fetchone()
        if b_row is not None:
            ex_obj = json.loads(b_row[0])
            ex_obj["value"] = real_val
            conn.execute(
                "UPDATE tools SET example_json = ? WHERE tool_id = ?",
                (json.dumps(ex_obj, separators=(",", ":"), ensure_ascii=False), f"bridge:{bid}"),
            )

    # Clean calculator descriptions & add missing formula / iso_standard references
    _CALC_META_UPDATES: dict[str, tuple[str, str, str]] = {
        "area-calculator": ("Calculate area and perimeter for rectangle, square, circle, triangle, trapezoid, ellipse, sector, parallelogram, and rhombus.", "A_rect = L*W; A_circle = pi*r^2; A_tri = 0.5*b*h", "ISO 80000-3"),
        "volume-calculator": ("Calculate volume and surface area for cube, box, cylinder, cone, sphere, pyramid, ellipsoid, and torus.", "V_box = L*W*H; V_cyl = pi*r^2*h; V_sph = (4/3)*pi*r^3", "ISO 80000-3"),
        "btu-calculator": ("Estimate room cooling/heating capacity in BTU/hr, refrigeration tons, and kW from floor area and ceiling height.", "Q_btu = 20 * A_sqft * (H_ft / 8)", "ASHRAE Cooling Load Rule of Thumb"),
        "concrete-calculator": ("Calculate concrete slab volume (m³, yd³) and estimated 25 kg bag count from length, width, and depth.", "V = L * W * D; bags = ceil(V * 2400 / 25)", "ASTM C94 / EN 206"),
        "metal-weight-calculator": ("Calculate metal mass (kg, lb) from alloy density and dimensions or direct volume.", "m = rho * V", "ISO 80000-4 / ASTM"),
        "paint-calculator": ("Calculate paint volume (liters, US gallons) from surface area, number of coats, and spread rate.", "V = (A * coats) / coverage", "ISO 80000-3"),
        "roof-pitch-calculator": ("Compute roof pitch (X:12), roof angle (degrees), and grade percentage from rise and run.", "pitch = 12*(rise/run); angle = atan2(rise, run)", "ISO 80000-3"),
        "stair-stringer-calculator": ("Calculate step count, actual riser height, total run, and stringer hypotenuse from total rise, target riser, and tread depth.", "steps = round(H/r_target); L = hypot(H, (steps-1)*tread)", "IBC / ISO 80000-3"),
        "tile-calculator": ("Calculate required tile count including cutting waste percentage from area and tile dimensions.", "N = ceil((A / A_tile) * (1 + waste/100))", "ISO 80000-3"),
        "time-duration-calculator": ("Calculate directed elapsed duration (HH:MM:SS and decimal hours) between start and end times, supporting overnight midnight crossings.", "dt = (t_end - t_start) mod 86400", "ISO 8601 / ISO 80000-3"),
        "cron-expression-calculator": ("Validate 5-field POSIX cron schedules (and @daily/@hourly macros), summarize cadence, and compute upcoming UTC run timestamps.", "5-field cron (min hour dom month dow)", "POSIX.1 / Vixie Cron"),
        "password-entropy-calculator": ("Compute theoretical uniform random character-pool bit bound and structural character-class statistics (not a password-strength estimator).", "H_pool = L * log2(N_pool)", "Combinatorial Information Bound"),
        "three-phase-power-calculator": ("Calculate balanced three-phase apparent (VA/kVA), active (W/kW), and reactive (VAR/kVAR) power with power-factor bounds.", "S = sqrt(3)*V*I; P = S*PF; Q = +/- S*sqrt(1-PF^2)", "IEC 60050 / IEEE 1459"),
        "voltage-drop-calculator": ("Calculate single-phase and three-phase conductor voltage drop (V and %) with NEC 3% branch and 5% feeder diagnostics.", "dV = k * I * (rho * L / A)", "NEC / IEC 60364"),
        "wire-gauge-calculator": ("Compute ASTM B258 AWG diameter, area, and copper resistance, or size minimum AWG from current, length, voltage, and drop limit.", "d_n = 0.127 * 92^((36-n)/39) mm", "ASTM B258 / NEC"),
        "motor-fla-calculator": ("Calculate single-phase or three-phase motor Full Load Amps (FLA) from shaft power, voltage, efficiency, and power factor.", "I = P / (k * V * eta * PF)", "NEMA MG 1 / IEC 60034"),
        "vfd-frequency-rpm-calculator": ("Calculate synchronous RPM and slip-adjusted shaft RPM from VFD frequency and motor pole count.", "N_sync = 120*f/p; N_actual = N_sync*(1 - s)", "IEC 60034"),
        "fiber-loss-budget-calculator": ("Calculate optical fiber link attenuation budget (dB) from cable length, attenuation, connectors, splices, and margin.", "Loss = L*alpha + 0.5*N_conn + 0.1*N_spl + margin", "TIA-568 / ITU-T G.652"),
        "ups-battery-runtime-calculator": ("Estimate UPS battery backup duration (hours, minutes) from capacity, voltage, count, efficiency, depth of discharge, and load.", "t = (Ah * V * N * eta * DoD) / W", "IEEE 485"),
        "hydraulic-cylinder-force-calculator": ("Calculate hydraulic cylinder extend and retract forces (N) from pressure, bore diameter, and rod diameter.", "F_ext = P*pi*D^2/4; F_ret = P*pi*(D^2-d^2)/4", "ISO 3320 / ISO 80000-4"),
        "4-20ma-scaling-calculator": ("Convert between 4-20 mA loop current, percentage span, engineering units (LRV-URV), and PLC raw counts with NAMUR NE43 diagnostics.", "pct = (I - 4)/16; PV = LRV + pct*(URV - LRV)", "NAMUR NE43 / IEC 60381-1"),
        "error-propagation-calculator": ("Propagate standard uncertainties via GUM (JCGM 100:2008) first-order Taylor quadrature with optional correlation or multi-variable expressions.", "u(f)^2 = sum((df/dx_i * u_i)^2) + 2*rho*(df/da)*(df/db)*u_a*u_b", "JCGM 100:2008 (GUM)"),
        "reynolds-number-calculator": ("Calculate pipe Reynolds number Re = rho*v*D/mu and classify laminar, transitional, or turbulent flow regime.", "Re = rho * v * D / mu", "ISO 80000-4"),
        "ohms-law-calculator": ("Solve Ohm's Law and Joule power relations (V = I*R, P = V*I) from any two known electrical quantities.", "V = I*R; P = V*I = I^2*R = V^2/R", "ISO 80000-6"),
        "rc-circuit-calculator": ("Calculate RC circuit time constant tau = R*C and -3 dB cutoff frequency fc = 1/(2*pi*R*C).", "tau = R*C; fc = 1/(2*pi*R*C)", "IEC 60027"),
        "rlc-resonance-calculator": ("Calculate series RLC resonant frequency f0, quality factor Q, and -3 dB bandwidth.", "f0 = 1/(2*pi*sqrt(L*C)); Q = (1/R)*sqrt(L/C)", "IEC 60027"),
        "ideal-gas-law-calculator": ("Solve Ideal Gas Law PV = nRT for any missing state variable using CODATA 2022 molar gas constant R.", "P * V = n * R * T", "ISO 80000-5 / CODATA 2022"),
        "beam-deflection-calculator": ("Calculate maximum elastic beam deflection for simply-supported center-load or cantilever end-load beams with L/360 serviceability check.", "d_max = F*L^3 / (k*E*I)", "Euler-Bernoulli / AISC 360"),
        "matrix-calculator": ("Compute matrix determinant, transpose, trace, addition, subtraction, multiplication, inverse, and rank.", "det(A), A^T, tr(A), A*B, A^-1, rank(A)", "Linear Algebra"),
        "root-finding-calculator": ("Find roots of f(x) = 0 using Bisection, Newton-Raphson, or Secant method.", "f(x) = 0", "Numerical Analysis"),
        "numerical-integration-calculator": ("Approximate definite integrals of f(x) over [a, b] using Composite Simpson's 1/3 Rule or Trapezoidal Rule.", "int_a^b f(x) dx", "Numerical Analysis"),
    }
    for tid, (s_desc, form, iso_s) in _CALC_META_UPDATES.items():
        conn.execute(
            "UPDATE tools SET short_desc = ?, formula = ?, iso_standard = ? WHERE tool_id = ?",
            (s_desc, form, iso_s, tid),
        )
    # Strip "Free online " web prefix from any remaining calculators and ensure non-null formula/iso_standard
    rem_calcs = conn.execute("SELECT tool_id, short_desc, formula, iso_standard FROM tools WHERE tool_type = 'calculator'").fetchall()
    for tid, s_desc, form, iso_s in rem_calcs:
        clean_desc = str(s_desc)
        if clean_desc.startswith("Free online "):
            clean_desc = clean_desc[len("Free online "):].strip()
            clean_desc = clean_desc[0].upper() + clean_desc[1:] if clean_desc else clean_desc
        new_form = form or "Deterministic algebraic / numerical evaluation"
        new_iso = iso_s or "Domain Reference Standard"
        if clean_desc != s_desc or new_form != form or new_iso != iso_s:
            conn.execute(
                "UPDATE tools SET short_desc = ?, formula = ?, iso_standard = ? WHERE tool_id = ?",
                (clean_desc, new_form, new_iso, tid),
            )
    # Ensure utilities have compact non-null formula/iso_standard metadata
    conn.execute(
        "UPDATE tools SET formula = COALESCE(formula, 'Transform'), iso_standard = COALESCE(iso_standard, 'RFC / NIST') WHERE tool_type = 'utility'"
    )

    util_rows = conn.execute(
        "SELECT tool_id, category_slug, requires_network FROM tools WHERE tool_type = 'utility'"
    ).fetchall()
    for tid, cat_slug, req_net in util_rows:
        schema_obj, ex_obj = resolve_utility_schema_and_example(
            str(tid), str(cat_slug), bool(req_net)
        )
        conn.execute(
            "UPDATE tools SET input_schema_json = ?, example_json = ? WHERE tool_id = ?",
            (
                json.dumps(schema_obj, separators=(",", ":"), ensure_ascii=False),
                json.dumps(ex_obj, separators=(",", ":"), ensure_ascii=False),
                str(tid),
            ),
        )

    # Refresh category tool_count across all categories
    conn.execute(
        """
        UPDATE categories
        SET tool_count = (SELECT COUNT(*) FROM tools WHERE tools.category_slug = categories.slug)
        """
    )

    # 4. Keep indexes compact (< 1.5 MiB wheel ceiling): unit_aliases PK already covers (alias, is_case_sensitive, category_slug)
    conn.execute("DROP INDEX IF EXISTS idx_aliases_lookup")
    conn.execute("DROP INDEX IF EXISTS idx_units_lower_key")
    conn.execute("DROP INDEX IF EXISTS idx_units_lower_slug")
    conn.execute("DROP INDEX IF EXISTS idx_units_lower_name")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tools_cat_type ON tools(category_slug, tool_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_units_lower_symbol ON units(LOWER(symbol))")

    # 5. Rebuild and optimize FTS5 tables
    conn.execute("INSERT INTO units_fts(units_fts) VALUES('rebuild')")
    conn.execute("INSERT INTO categories_fts(categories_fts) VALUES('rebuild')")
    if has_keywords:
        conn.execute("INSERT INTO tools_fts(tools_fts) VALUES('rebuild')")
    for fts_tbl in ("units_fts", "tools_fts", "categories_fts"):
        conn.execute(f"INSERT INTO {fts_tbl}({fts_tbl}) VALUES ('optimize')")

    # 6. Refresh meta counts, schema_version, and canonical catalog_sha256
    total_units = conn.execute("SELECT COUNT(*) FROM units").fetchone()[0]
    total_tools = conn.execute("SELECT COUNT(*) FROM tools").fetchone()[0]
    total_bridges = conn.execute("SELECT COUNT(*) FROM bridges").fetchone()[0]
    total_cats = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    total_active_pairs = conn.execute("SELECT COALESCE(SUM(active_pair_count), 0) FROM categories").fetchone()[0]
    total_catalog_tools = int(total_active_pairs) + int(total_tools)
    catalog_sha256 = compute_catalog_sha256(conn)

    meta_updates = {
        "schema_version": SCHEMA_VERSION,
        "catalog_sha256": catalog_sha256,
        "total_categories": str(total_cats),
        "total_units": str(total_units),
        "total_active_pairs": str(total_active_pairs),
        "total_tools": str(total_tools),
        "total_catalog_tools": str(total_catalog_tools),
        "total_bridges": str(total_bridges),
    }
    conn.executemany(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
        list(meta_updates.items()),
    )
    conn.commit()
    return meta_updates

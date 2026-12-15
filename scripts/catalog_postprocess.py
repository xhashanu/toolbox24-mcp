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

SCHEMA_VERSION = "0.4.22"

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

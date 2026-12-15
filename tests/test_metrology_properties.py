"""Property-based metrology tests, NIST SP 811 golden vectors, datasets, and catalog SHA-256 gates."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.bridge import execute_bridge
from toolbox24_mcp.engines.datasets import execute as execute_dataset
from toolbox24_mcp.engines.datasets import iapws_if97_psat_pa, solve_colebrook_white
from toolbox24_mcp.engines.units import convert_units, convert_units_batch, parse_number
from toolbox24_mcp.index.normalizer import normalize_unit_token
from toolbox24_mcp.index.search import CatalogIndex

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture(scope="module")
def catalog_index():
    with CatalogIndex(mode="stdio") as idx:
        yield idx


# ---------------------------------------------------------------------------
# 1. Hypothesis round-trip property tests across linear, affine & reciprocal scales
# ---------------------------------------------------------------------------

@given(val=st.floats(min_value=1e-6, max_value=1e6, allow_nan=False, allow_infinity=False))
@settings(max_examples=40, deadline=None)
def test_hypothesis_roundtrip_linear_energy(val: float):
    with CatalogIndex(mode="stdio") as idx:
        mid = convert_units(val, "kWh", "MJ", index=idx)
        back = convert_units(mid["value"], "MJ", "kWh", index=idx)
        assert back["value"] == pytest.approx(val, rel=1e-9, abs=1e-9)


@given(
    val=st.floats(
        min_value=-200.0,
        max_value=5000.0,
        allow_nan=False,
        allow_infinity=False,
        allow_subnormal=False,
    )
)
@settings(max_examples=40, deadline=None)
def test_hypothesis_roundtrip_affine_temperature(val: float):
    with CatalogIndex(mode="stdio") as idx:
        mid = convert_units(val, "degC", "degF", index=idx)
        back = convert_units(mid["value"], "degF", "degC", index=idx)
        assert back["value"] == pytest.approx(val, rel=1e-9, abs=1e-9)


@given(val=st.floats(min_value=1.0, max_value=200.0, allow_nan=False, allow_infinity=False))
@settings(max_examples=30, deadline=None)
def test_hypothesis_roundtrip_reciprocal_fuel_economy(val: float):
    with CatalogIndex(mode="stdio") as idx:
        mid = convert_units(val, "mpg", "L/100km", index=idx)
        back = convert_units(mid["value"], "L/100km", "mpg", index=idx)
        assert back["value"] == pytest.approx(val, rel=1e-9, abs=1e-9)


# ---------------------------------------------------------------------------
# 2. NIST SP 811, Unicode, SI-case, Delta & Gauge Pressure Golden Vectors
# ---------------------------------------------------------------------------

def test_nist_sp_811_and_normalizer_golden_vectors(catalog_index: CatalogIndex):
    # Exact NIST SP 811 vectors
    assert convert_units(1.0, "atm", "Pa", index=catalog_index)["value"] == pytest.approx(101325.0, rel=1e-12)
    assert convert_units(1.0, "in", "m", index=catalog_index)["value"] == pytest.approx(0.0254, rel=1e-12)
    assert convert_units(1.0, "BTU", "J", index=catalog_index)["value"] == pytest.approx(1055.05585262, rel=1e-9)
    assert convert_units(-40.0, "degC", "degF", index=catalog_index)["value"] == pytest.approx(-40.0, abs=1e-12)

    # Delta temperature vs absolute temperature
    abs_t = convert_units(20.0, "°C", "°F", index=catalog_index)
    assert abs_t["value"] == pytest.approx(68.0, rel=1e-12)
    assert abs_t["category"] == "temperature"
    assert abs_t["disambiguation"] is not None

    delta_t = convert_units(20.0, "Δ°C", "Δ°F", index=catalog_index)
    assert delta_t["value"] == pytest.approx(36.0, rel=1e-12)
    assert delta_t["category"] == "temperature-interval"

    # Gauge pressure vs absolute pressure + vacuum bounds
    g0 = convert_units(0.0, "psig", "Pa", index=catalog_index)
    assert g0["value"] == pytest.approx(101325.0, rel=1e-9)
    assert g0["disambiguation"] is not None and "101,325 Pa" in g0["disambiguation"]

    g_vac = convert_units(-10.0, "psig", "Pa", index=catalog_index)
    assert g_vac["value"] > 0.0
    assert g_vac["note"] is None or "below perfect vacuum" not in g_vac["note"]

    g_unphys = convert_units(-20.0, "psig", "Pa", index=catalog_index)
    assert g_unphys["value"] < 0.0
    assert g_unphys["note"] is not None and "below perfect vacuum" in g_unphys["note"]

    # Unicode & anchored ASCII micro-prefix protection
    uf_ascii = convert_units(100.0, "uF", "F", index=catalog_index)
    assert uf_ascii["category"] == "electrostatic-capacitance"
    assert uf_ascii["value"] == pytest.approx(1e-4, rel=1e-12)

    uf_greek = convert_units(100.0, "μF", "F", index=catalog_index)
    assert uf_greek["category"] == "electrostatic-capacitance"
    assert uf_greek["value"] == pytest.approx(1e-4, rel=1e-12)

    # Whole-token anchor: "gal us" must NOT rewrite "us" to microseconds
    assert normalize_unit_token("gal us").forced_category == "volume"
    assert convert_units(1.0, "gal us", "L", index=catalog_index)["value"] == pytest.approx(3.785411784, rel=1e-9)

    # Bare uppercase "C" stays Coulomb (charge), NEVER Celsius
    c_res = convert_units(1.0, "C", "mC", index=catalog_index)
    assert c_res["category"] == "charge"
    assert c_res["value"] == pytest.approx(1000.0, rel=1e-12)

    # Superscripts & customary aliases
    assert convert_units(1.0, "m3", "L", index=catalog_index)["value"] == pytest.approx(1000.0, rel=1e-12)
    assert convert_units(1.0, "m^3", "L", index=catalog_index)["value"] == pytest.approx(1000.0, rel=1e-12)
    assert convert_units(1.0, "fl oz", "mL", index=catalog_index)["category"] == "volume"
    assert convert_units(1.0, "ton", "lb", index=catalog_index)["value"] == pytest.approx(2000.0, rel=1e-5)


def test_honest_sigfigs_and_dos_guards(catalog_index: CatalogIndex):
    # String input preserves sigfigs; JSON float does NOT fabricate sigfigs
    res_str = convert_units("10.00", "m", "cm", index=catalog_index)
    assert res_str["provenance"]["sigfigs_source"] == "string_input"
    assert res_str["provenance"]["input_sigfigs"] == 4

    res_num = convert_units(10.0, "m", "cm", index=catalog_index)
    assert res_num["provenance"]["sigfigs_source"] == "json_numeric_unpreserved"
    assert "input_sigfigs" not in res_num["provenance"]

    # Big-number DoS guards
    with pytest.raises(ToolError, match="exceeds allowed range"):
        parse_number("1e9999999")
    with pytest.raises(ToolError, match="exceeds maximum allowed"):
        parse_number("9" * 100)
    with pytest.raises(ToolError, match="finite"):
        parse_number(float("inf"))


def test_heterogeneous_batch_conversion(catalog_index: CatalogIndex):
    batch_res = convert_units_batch(
        items=[
            {"value": 100, "from_unit": "psi", "to_unit": "bar"},
            {"value": "25.0", "from_unit": "degC", "to_unit": "K"},
            {"value": 10, "from_unit": "kWh", "to_unit": "MJ"},
        ],
        index=catalog_index,
    )
    assert len(batch_res["batch_results"]) == 3
    assert batch_res["batch_results"][0]["category"] == "pressure"
    assert batch_res["batch_results"][1]["value"] == pytest.approx(298.15, rel=1e-12)
    assert batch_res["batch_results"][2]["value"] == pytest.approx(36.0, rel=1e-12)


# ---------------------------------------------------------------------------
# 3. All 78 Engineering Bridges Invariants & Diagnostics
# ---------------------------------------------------------------------------

def test_all_78_bridges_execute_with_diagnostics(catalog_index: CatalogIndex):
    bridges = catalog_index.get_all_bridges()
    assert len(bridges) == 78
    for b in bridges:
        res = execute_bridge(b["bridge_id"], {"value": 10.0}, index=catalog_index)
        assert "diagnostics" in res
        assert res["diagnostics"]["status"] in ("OK", "WARN", "FAIL")
        assert len(res["derivation_steps"]) == 4
        if b["allow_reverse"]:
            rev = execute_bridge(
                b["bridge_id"],
                {"value": res["target_si"], "direction": "reverse"},
                index=catalog_index,
            )
            assert rev["target_si"] == pytest.approx(10.0, rel=1e-4)


# ---------------------------------------------------------------------------
# 4. High-Moat Reference Datasets & Solvers
# ---------------------------------------------------------------------------

def test_datasets_iapws_colebrook_awg_sellmeier_codata():
    # Closed-form IAPWS-IF97 Region 4 at 373.15 K (100.000 °C) == 101,417.98 Pa (boiling point at 101,325 Pa is 99.974 °C)
    p_100c = iapws_if97_psat_pa(373.15)
    assert p_100c == pytest.approx(101417.98, rel=1e-4)

    # Colebrook-White converges rapidly (<= 50 iter)
    f, iters = solve_colebrook_white(1e5, 0.0002)
    assert 0.015 < f < 0.025
    assert iters <= 10

    drop = execute_dataset("darcy-weisbach-drop", {"flow_rate_m3_s": 0.01, "nps": "2", "schedule": "40", "length_m": 100.0})
    assert drop["diagnostics"]["status"] == "WARN"  # > 3 m/s velocity triggers sizing hint
    assert any("NPS" in r for r in drop["diagnostics"]["recommendations"])

    # ASTM B258 AWG 12 copper
    awg12 = execute_dataset("awg-ampacity-lookup", {"awg": "12", "material": "copper", "temp_rating_c": 75})
    assert awg12["diameter_mm"] == pytest.approx(2.0525, rel=1e-3)
    assert awg12["ampacity_guideline_a"] == 25

    # Optical Sellmeier N-BK7 at d-line 587.56 nm -> n ~ 1.5168
    bk7 = execute_dataset("optical-dispersion-lookup", {"material": "N-BK7", "wavelength": 587.56, "wavelength_unit": "nm"})
    assert bk7["refractive_index_n"] == pytest.approx(1.5168, abs=2e-4)

    # Band rejection when passing nm as um
    with pytest.raises(ToolError, match="outside N-BK7 valid transmission band"):
        execute_dataset("optical-dispersion-lookup", {"material": "N-BK7", "wavelength": 587.56, "wavelength_unit": "um"})

    # CODATA 2022 & IAEA
    c_const = execute_dataset("codata-iaea-constants", {"kind": "constant", "key": "c"})
    assert c_const["value"] == 299792458.0
    co60 = execute_dataset("codata-iaea-constants", {"kind": "nuclide", "key": "Co-60"})
    assert co60["specific_activity_bq_per_g"] > 4e13


# ---------------------------------------------------------------------------
# 5. Catalog SHA-256 Integrity Contract
# ---------------------------------------------------------------------------

def test_catalog_sha256_integrity_contract(catalog_index: CatalogIndex):
    from catalog_postprocess import SCHEMA_VERSION, compute_catalog_sha256

    from toolbox24_mcp import __version__

    integrity = catalog_index.get_catalog_integrity()
    assert integrity["schema_version"] == SCHEMA_VERSION == __version__
    assert len(integrity["catalog_sha256"]) == 64

    conn = sqlite3.connect(str(catalog_index.db_path))
    try:
        actual = compute_catalog_sha256(conn)
    finally:
        conn.close()
    assert integrity["catalog_sha256"] == actual


def test_exact_nist_sp811_psi_and_psig_derivation(catalog_index: CatalogIndex):
    """Verify exact NIST SP 811 rational psi constant (8896443230521/1290320000 Pa) and clean SI proof."""
    res = convert_units("35.0", "psig", "kPa", include_proof=True, index=catalog_index)
    assert res["value"] == pytest.approx(342.64150526089264, rel=1e-13)
    assert res["value_exact"] == "342.641505260893"
    assert res["provenance"]["input_sigfigs"] == 3
    assert res["provenance"]["value_rounded_sigfigs"] == "343"
    proof = res["si_derivation_proof"]
    assert proof["exact_factor"] == "8896443230521/1290320000"
    assert "+ 101325 Pa = 342641.505260893 Pa" in proof["equation"]


def test_darcy_weisbach_dual_constraint_upsizing_and_no_self_reference():
    from toolbox24_mcp.engines import datasets

    # Case 1: 2" Sch 40 at 0.005 m3/s water -> 2.5" Sch 40 still > 400 Pa/m, must recommend NPS 3" Sch 40
    res_2in = datasets.execute(
        "darcy-weisbach-drop",
        {"flow_rate_m3_s": 0.005, "nps": "2", "schedule": "40", "length_m": 100.0},
    )
    recs_2in = res_2in["diagnostics"]["recommendations"]
    assert res_2in["diagnostics"]["status"] == "WARN"
    assert all("darcy-weisbach-drop" not in r for r in recs_2in)
    assert any('NPS 3" Sch 40' in r for r in recs_2in), recs_2in

    # Case 2: Small pipe 1/2" Sch 40 (ID 15.8 mm) at v=1.2 m/s (below 1.5 m/s!) still has ~1300 Pa/m > 400 Pa/m
    import math

    q_half_in = 1.2 * math.pi * (0.0158 / 2.0) ** 2
    res_half = datasets.execute(
        "darcy-weisbach-drop",
        {"flow_rate_m3_s": q_half_in, "nps": "1/2", "schedule": "40", "length_m": 50.0},
    )
    assert res_half["velocity_m_s"] < 1.5
    assert res_half["pressure_gradient_pa_m"] > 400.0
    assert res_half["diagnostics"]["status"] == "WARN"
    assert any('NPS 3/4" Sch 40' in r for r in res_half["diagnostics"]["recommendations"]), res_half["diagnostics"]

    # Case 3: Preserve caller's selected Schedule 80 when upsizing
    res_sch80 = datasets.execute(
        "darcy-weisbach-drop",
        {"flow_rate_m3_s": 0.005, "nps": "2", "schedule": "80", "length_m": 100.0},
    )
    assert any("Sch 80" in r for r in res_sch80["diagnostics"]["recommendations"]), res_sch80["diagnostics"]


def test_search_tools_deduplicates_converter_ids_and_preserves_unit_metadata(catalog_index: CatalogIndex):
    all_slugs = frozenset(c["slug"] for c in catalog_index.get_all_categories())
    res = catalog_index.search_tools("darcy weisbach pipe", active_categories=all_slugs, limit=10)
    tids = [r["tool_id"] for r in res["results"]]
    assert len(tids) == len(set(tids)), f"Duplicate tool_ids returned: {tids}"
    assert res["total"] == len(res["results"])
    geo = next((r for r in res["results"] if r["tool_id"] == "converter:geological-permeability"), None)
    assert geo is not None
    assert geo.get("symbol") == "D" or geo.get("unit_key") == "darcy"

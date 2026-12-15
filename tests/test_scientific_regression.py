"""Automated scientific regression tests for P0, P1, and P2 metrology & engineering fixes."""

from __future__ import annotations

import json
import math

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.bridge import execute_bridge
from toolbox24_mcp.engines.calculators.construction import execute as exec_construction
from toolbox24_mcp.engines.calculators.core_math import execute as exec_core
from toolbox24_mcp.engines.calculators.cs_net import execute as exec_cs
from toolbox24_mcp.engines.calculators.electrical import execute as exec_electrical
from toolbox24_mcp.engines.calculators.engineering_science import execute as exec_eng
from toolbox24_mcp.engines.calculators.math_stats import execute as exec_math
from toolbox24_mcp.engines.calculators.physics import execute as exec_physics
from toolbox24_mcp.engines.datasets import execute as exec_dataset
from toolbox24_mcp.engines.datasets import get_reference_dataset
from toolbox24_mcp.engines.metadata import VERIFICATION_CASES
from toolbox24_mcp.engines.utilities.checkers import execute as exec_checker
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server


@pytest.fixture(scope="module")
def catalog_index():
    with CatalogIndex(mode="stdio") as idx:
        yield idx


# ---------------------------------------------------------------------------
# P0: Immediate scientific & input-validation corrections
# ---------------------------------------------------------------------------


def test_p0_stress_strain_poisson_coupling():
    # Pure uniaxial vs biaxial plane stress with nu = 0.3
    res = exec_eng(
        "stress-strain-von-mises-calculator",
        {"sigma_x_mpa": 200.0, "sigma_y_mpa": 100.0, "tau_xy_mpa": 0.0, "youngs_modulus_gpa": 200.0, "poissons_ratio": 0.3},
    )
    # eps_x = (200 - 0.3*100) / 200000 = 170 / 200000 = 8.5e-4
    # eps_y = (100 - 0.3*200) / 200000 = 40 / 200000 = 2.0e-4
    # eps_z = -0.3*(200+100) / 200000 = -4.5e-4
    assert res["strain_x"] == pytest.approx(8.5e-4, rel=1e-6)
    assert res["strain_y"] == pytest.approx(2.0e-4, rel=1e-6)
    assert res["strain_z"] == pytest.approx(-4.5e-4, rel=1e-6)
    assert res["shear_modulus_gpa"] == pytest.approx(200.0 / 2.6, rel=1e-6)

    # Plane strain has eps_z == 0 and non-zero sigma_z
    ps = exec_eng(
        "stress-strain-von-mises-calculator",
        {"sigma_x_mpa": 200.0, "sigma_y_mpa": 100.0, "tau_xy_mpa": 0.0, "poissons_ratio": 0.3, "stress_state": "plane_strain"},
    )
    assert ps["strain_z"] == 0.0
    assert ps["sigma_z_mpa"] == pytest.approx(90.0, rel=1e-6)

    with pytest.raises(ToolError, match="poissons_ratio"):
        exec_eng("stress-strain-von-mises-calculator", {"poissons_ratio": 0.5})


def test_p0_blackbody_spectral_emissivity_scaling():
    bb = exec_eng("blackbody-planck-wien-calculator", {"temperature_k": 5778.0, "emissivity": 1.0, "wavelength_nm": 500.0})
    gb = exec_eng("blackbody-planck-wien-calculator", {"temperature_k": 5778.0, "emissivity": 0.4, "wavelength_nm": 500.0})
    assert gb["blackbody_spectral_radiance_w_sr_m3"] == pytest.approx(bb["blackbody_spectral_radiance_w_sr_m3"], rel=1e-6)
    assert gb["spectral_radiance_w_sr_m3"] == pytest.approx(0.4 * bb["spectral_radiance_w_sr_m3"], rel=1e-5)
    assert gb["radiant_exitance_w_m2"] == pytest.approx(0.4 * bb["radiant_exitance_w_m2"], rel=1e-5)


def test_p0_three_phase_power_factor_validation():
    with pytest.raises(ToolError, match="power_factor"):
        exec_electrical("three-phase-power", {"voltage_v": 400.0, "current_a": 10.0, "power_factor": 1.2})
    with pytest.raises(ToolError, match="power_factor"):
        exec_electrical("three-phase-power", {"voltage_v": 400.0, "current_a": 10.0, "power_factor": -0.1})
    leading = exec_electrical("three-phase-power", {"voltage_v": 400.0, "current_a": 10.0, "power_factor": 0.8, "pf_type": "leading"})
    assert leading["reactive_power_var"] < 0.0


def test_p0_heat_exchanger_u_and_temp_validation():
    with pytest.raises(ToolError, match="overall_u_w_m2k"):
        exec_eng("heat-exchanger-lmtd-calculator", {"overall_u_w_m2k": -100.0, "area_m2": 5.0})
    with pytest.raises(ToolError, match="overall_u_w_m2k"):
        exec_eng("heat-exchanger-lmtd-calculator", {"overall_u_w_m2k": 0.0})
    with pytest.raises(ToolError, match="absolute zero"):
        exec_eng("heat-exchanger-lmtd-calculator", {"t_cold_in_c": -300.0})


def test_p0_radiation_equivalent_dose_bridge_semantics(catalog_index: CatalogIndex):
    res = execute_bridge("bridge:radiation_equivalent_energy", {"value": 0.02, "preset": "alpha_heavy_ions"}, index=catalog_index)
    # 0.02 Sv / w_R=20 = 0.001 Gy (not 0.02 * 70 = 1.4 J!)
    assert res["primary_symbol"] == "Gy"
    assert res["target_si"] == pytest.approx(0.001, rel=1e-9)
    assert "D = H / w_R" in res["governing_law"]


def test_p0_password_strength_misleading_rating_removed():
    res = exec_cs("password-entropy", {"password": "Password123!"})
    assert "strength" not in res
    assert "theoretical_random_pool_bits" in res
    assert "NOT measure real-world password strength" in res["disclaimer"]

    chk = exec_checker("password_strength_checker", {"password": "aaa"})
    assert "strength" not in chk
    assert chk["meets_nist_min_length_8"] is False


def test_p0_overnight_time_calculation():
    # 22:00:00 -> 06:00:00 should be 8 hours, not 16 hours
    res = exec_core(
        "time-duration",
        {"start_hours": 22, "start_minutes": 0, "end_hours": 6, "end_minutes": 0},
    )
    assert res["hours"] == 8
    assert res["minutes"] == 0
    assert res["decimal_hours"] == pytest.approx(8.0)
    assert res["crossed_midnight"] is True
    assert res["formatted"] == "08:00:00"


def test_p0_real_cron_validation():
    with pytest.raises(ToolError):
        exec_cs("cron-expression", {"expression": "foo bar baz qux quux"})
    with pytest.raises(ToolError):
        exec_cs("cron-expression", {"expression": "99 25 * * *"})
    ok = exec_cs("cron-expression", {"expression": "*/15 9 * * MON-FRI", "next_runs": 3, "start_after_utc": "2026-01-05T08:50:00Z"})
    assert ok["valid"] is True
    assert len(ok["next_runs_utc"]) == 3
    assert ok["next_runs_utc"][0] == "2026-01-05T09:00:00Z"


def test_p0_p1_dimensional_and_physical_bounds():
    with pytest.raises(ToolError):
        exec_physics("reynolds-number", {"density_kg_m3": -1000.0, "velocity_m_s": 1.0, "diameter_m": 0.05, "viscosity_pa_s": 0.001})
    with pytest.raises(ToolError):
        exec_physics("ideal-gas-law", {"pressure_pa": -100.0, "volume_m3": 1.0, "moles": 1.0})
    with pytest.raises(ToolError):
        exec_electrical("hydraulic-cylinder-force", {"pressure_bar": 150.0, "bore_mm": 40.0, "rod_mm": 50.0})
    with pytest.raises(ToolError):
        exec_electrical("motor-fla", {"power_kw": 7.5, "voltage_v": 400.0, "efficiency": 1.2, "power_factor": 0.85})
    with pytest.raises(ToolError):
        exec_construction("concrete", {"length_m": -5.0, "width_m": 4.0, "depth_m": 0.15})


# ---------------------------------------------------------------------------
# P1: Scientific reliability
# ---------------------------------------------------------------------------


def test_p1_iso5167_cd_and_expansibility():
    liq = exec_eng(
        "orifice-venturi-flowmeter-calculator",
        {"pipe_diameter_m": 0.1, "throat_diameter_m": 0.05, "delta_p_pa": 25000.0, "density_kg_m3": 998.2, "meter_type": "orifice", "tapping": "flange"},
    )
    assert liq["expansibility_factor"] == 1.0
    assert 0.59 < liq["discharge_coefficient"] < 0.63
    assert liq["solver_iterations"] >= 1

    gas = exec_eng(
        "orifice-venturi-flowmeter-calculator",
        {"pipe_diameter_m": 0.1, "throat_diameter_m": 0.05, "delta_p_pa": 20000.0, "density_kg_m3": 5.0, "meter_type": "orifice", "fluid_phase": "gas", "upstream_pressure_pa": 200000.0},
    )
    assert 0.9 < gas["expansibility_factor"] < 1.0


def test_p1_separated_iapws_and_interpolated_backends():
    res = exec_dataset("fluid-properties-lookup", {"fluid": "water", "temperature_c": 100.0, "pressure_pa": 500000.0, "backend": "table"})
    assert res["backend"] == "iapws_if97_region4_plus_saturated_table"
    assert res["psat_method"] == "iapws_if97_region4_closed_form"
    assert res["is_interpolated"] is True
    assert res["diagnostics"]["status"] == "WARN"  # compressed liquid away from Psat


def test_p1_capillary_contact_angle(catalog_index: CatalogIndex):
    wet = execute_bridge("bridge:surface_tension_capillary_pressure", {"value": 0.0728, "preset": "tube_05mm", "contact_angle_deg": 0.0}, index=catalog_index)
    partial = execute_bridge("bridge:surface_tension_capillary_pressure", {"value": 0.0728, "preset": "tube_05mm", "contact_angle_deg": 60.0}, index=catalog_index)
    hydrophobic = execute_bridge("bridge:surface_tension_capillary_pressure", {"value": 0.0728, "preset": "tube_05mm", "contact_angle_deg": 120.0}, index=catalog_index)
    assert partial["target_si"] == pytest.approx(0.5 * wet["target_si"], rel=1e-6)
    assert hydrophobic["target_si"] < 0.0
    assert hydrophobic["diagnostics"]["status"] == "WARN"


def test_p1_gum_uncertainty_propagation():
    # Zero operand bug fix: (0 +/- 0.1) * (5 +/- 0.2) -> uncertainty = 5 * 0.1 = 0.5
    zero_mul = exec_physics("error-propagation", {"operation": "mul", "a": 0.0, "da": 0.1, "b": 5.0, "db": 0.2})
    assert zero_mul["uncertainty"] == pytest.approx(0.5, rel=1e-9)

    # Correlated addition (rho = +1): u(a + b) = da + db
    corr_add = exec_physics("error-propagation", {"operation": "add", "a": 10.0, "da": 0.3, "b": 20.0, "db": 0.4, "correlation": 1.0})
    assert corr_add["uncertainty"] == pytest.approx(0.7, rel=1e-9)

    # Power & expression modes
    pw = exec_physics("error-propagation", {"operation": "pow", "a": 2.0, "da": 0.1, "b": 3.0, "db": 0.0})
    assert pw["value"] == pytest.approx(8.0)
    assert pw["uncertainty"] == pytest.approx(12.0 * 0.1, rel=1e-9)

    expr = exec_physics("error-propagation", {"expression": "a^2 + b", "variables": {"a": {"value": 3.0, "uncertainty": 0.1}, "b": {"value": 1.0, "uncertainty": 0.2}}})
    assert expr["value"] == pytest.approx(10.0)
    assert expr["uncertainty"] == pytest.approx(math.hypot(6.0 * 0.1, 0.2), rel=1e-5)


def test_p1_realistic_bridge_examples_and_citations(catalog_index: CatalogIndex):
    rows = catalog_index._fetchall("SELECT tool_id, example_json FROM tools WHERE tool_type = 'bridge'")
    generic_ten_count = sum(1 for r in rows if json.loads(r["example_json"]).get("value") == 10)
    assert generic_ten_count < 5, f"Too many bridges still using generic value=10: {generic_ten_count}"

    b_res = execute_bridge("bridge:surface_tension_capillary_pressure", {"value": 0.0728, "preset": "tube_05mm"}, index=catalog_index)
    assert "ASTM D971" in b_res["citation"]["standard"]


# ---------------------------------------------------------------------------
# P2: MCP product quality (metadata, features, verification cases, datasets)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p2_schema_applicability_and_verification_cases(catalog_index: CatalogIndex):
    srv = create_server(transport_mode="stdio", all_categories=True, index=catalog_index)
    for tid, cases in VERIFICATION_CASES.items():
        schema_res = (await srv.call_tool("get_tool_schema", {"tool_id": tid})).structured_content
        details = schema_res["details"]
        assert details.get("formula"), f"{tid} missing formula"
        assert details.get("iso_standard"), f"{tid} missing iso_standard"
        assert details.get("applicability_limits"), f"{tid} missing applicability_limits"
        assert details.get("verification_cases"), f"{tid} missing verification_cases"

        for case in cases:
            out = (await srv.call_tool("execute_tool", {"tool_id": tid, "params": case["inputs"]})).structured_content
            assert "provenance" in out["outputs"]
            for k, exp in case["expected"].items():
                assert out["outputs"][k] == pytest.approx(exp, rel=case["tolerance_rel"])


def test_p2_versioned_reference_datasets():
    idx_ds = get_reference_dataset("index")
    assert "datasets" in idx_ds
    for name in ("pipe_schedules", "iapws_steam", "dry_air", "awg_wire", "sellmeier_optics", "codata_2022", "iaea_nuclides"):
        ds = get_reference_dataset(name)
        assert ds["dataset_version"]
        assert ds["edition"]
        assert len(ds["sha256"]) == 64


def test_p2_implemented_advertised_features():
    assert exec_construction("area", {"shape": "trapezoid", "a": 4.0, "b": 6.0, "height": 3.0})["area"] == pytest.approx(15.0)
    assert exec_construction("volume", {"shape": "cone", "radius": 3.0, "height": 4.0})["volume"] == pytest.approx(12.0 * math.pi, rel=1e-4)
    assert exec_math("matrix", {"operation": "rank", "a": [[1, 2], [2, 4]]})["rank"] == 1
    assert exec_math("root-finding", {"expression": "x^2 - 2", "method": "newton", "a": 1.5})["root"] == pytest.approx(math.sqrt(2.0), rel=1e-9)
    assert exec_math("numerical-integration", {"expression": "x^2", "method": "trapezoidal", "a": 0.0, "b": 1.0, "intervals": 200})["integral"] == pytest.approx(1.0 / 3.0, rel=1e-4)

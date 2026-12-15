"""Phase 2 & 3 tests: pipeline v2, smart_solve, server resources, and analysis/reports."""

from __future__ import annotations

import json
import math

import pytest

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server


@pytest.mark.asyncio
async def test_pipeline_named_vars_conditionals_assertions_and_compact(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        res = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "pipeline",
                    "compact": True,
                    "params": {
                        "steps": [
                            {
                                "op": "convert_units",
                                "assign": "p_pa",
                                "value": 100,
                                "from_unit": "psi",
                                "to_unit": "Pa",
                                "expected_unit": "Pa",
                            },
                            {
                                "op": "execute_tool",
                                "assign": "hyd",
                                "tool_id": "bridge:pressure_hydraulic_force",
                                "params": {"value": "$vars.p_pa.value", "input_unit": "Pa"},
                                "assert_checks": [{"ref": "$prev.outputs.primary_value", "gt": 1000}],
                            },
                            {
                                "op": "convert_units",
                                "when": {"ref": "$vars.hyd.outputs.primary_value", "gt": 1e9},
                                "value": 1,
                                "from_unit": "N",
                                "to_unit": "kN",
                            },
                        ]
                    },
                },
            )
        ).structured_content

        assert res["success"] is True
        assert res["failed_step_index"] is None
        assert res["outputs"]["executed_steps"] == 2
        assert res["pipeline_results"][2]["skipped"] is True
        assert "derivation_steps" not in res["pipeline_results"][1]["outputs"]
        assert res["outputs"]["final"]["outputs"]["primary_value"] == pytest.approx(5415.1306, rel=1e-4)

        # Failed assertion triggers structured partial failure
        fail_res = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "pipeline",
                    "params": {
                        "steps": [
                            {
                                "op": "convert_units",
                                "value": 1,
                                "from_unit": "kWh",
                                "to_unit": "MJ",
                                "assert_checks": [{"ref": "$prev.value", "gt": 100, "message": "Energy too low"}],
                            }
                        ]
                    },
                },
            )
        ).structured_content
        assert fail_res["success"] is False
        assert fail_res["failed_step_index"] == 0
        assert fail_res["diagnostics"]["status"] == "FAIL"


@pytest.mark.asyncio
async def test_smart_solve_workflows_and_server_resources(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        # 1. Reynolds NL request
        re_res = (
            await srv.call_tool(
                "smart_solve",
                {
                    "request": "A water pipe has a diameter of 50 mm, water flows at 2 m/s, and density is 998 kg/m3. Calculate Reynolds number.",
                },
            )
        ).structured_content
        assert re_res["success"] is True
        assert re_res["selected_tool"] == "reynolds-number-calculator"
        assert re_res["outputs"]["flow_regime"] == "turbulent"
        assert re_res["outputs"]["reynolds_number"] == pytest.approx((998 * 2 * 0.05) / 0.001002, rel=1e-4)

        # 2. Hydraulic cylinder NL request with target units
        hyd_res = (
            await srv.call_tool(
                "smart_solve",
                {
                    "request": "I have a 100 mm hydraulic cylinder operating at 150 bar. Calculate the output force in newtons, kN and pounds-force.",
                    "compact": True,
                },
            )
        ).structured_content
        assert hyd_res["success"] is True
        assert hyd_res["selected_tool"] == "bridge:pressure_hydraulic_force"
        expected_n = 150e5 * math.pi * (0.05**2)
        assert hyd_res["outputs"]["target_conversions"]["N"]["value"] == pytest.approx(expected_n, rel=1e-4)
        assert hyd_res["outputs"]["target_conversions"]["kN"]["value"] == pytest.approx(expected_n / 1000.0, rel=1e-4)
        assert hyd_res["outputs"]["target_conversions"]["lbf"]["value"] > 26_000

        # 3. Direct NL unit conversion
        conv_res = (
            await srv.call_tool("smart_solve", {"request": "Convert 100 psi to bar"})
        ).structured_content
        assert conv_res["success"] is True
        assert conv_res["selected_tool"] == "convert_units"
        assert conv_res["outputs"]["value"] == pytest.approx(6.894757, rel=1e-5)

        # 4. Server self-description resources
        resources = await srv.list_resources()
        uris = {str(r.uri) for r in resources}
        for required_uri in (
            "toolbox24://server/info",
            "toolbox24://server/capabilities",
            "toolbox24://server/limits",
            "toolbox24://server/health",
        ):
            assert required_uri in uris
            contents = await srv.read_resource(required_uri)
            doc = json.loads(contents[0].content)
            assert doc


@pytest.mark.asyncio
async def test_phase3_uncertainty_sensitivity_and_calculation_report(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        base = {"density_kg_m3": 998.2, "velocity_m_s": 2.0, "diameter_m": 0.05, "viscosity_pa_s": 0.001002}

        # 1. Uncertainty propagation
        unc = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "uncertainty-propagation",
                    "params": {
                        "target_tool_id": "reynolds-number-calculator",
                        "base_params": base,
                        "tolerances": {"velocity_m_s": {"pct": 5.0}, "diameter_m": 0.001},
                    },
                },
            )
        ).structured_content
        assert unc["success"] is True
        u_out = unc["outputs"]
        assert u_out["nominal_value"] == pytest.approx((998.2 * 2.0 * 0.05) / 0.001002, rel=1e-6)
        assert u_out["combined_standard_uncertainty"] > 0
        assert len(u_out["contributions"]) == 2
        assert sum(c["contribution_pct"] for c in u_out["contributions"]) == pytest.approx(100.0, abs=0.1)

        # 2. Sensitivity sweep
        sens = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "sensitivity-analysis",
                    "params": {
                        "target_tool_id": "reynolds-number-calculator",
                        "base_params": base,
                        "sweep_param": "velocity_m_s",
                        "values": [0.5, 1.0, 2.0, 4.0],
                    },
                },
            )
        ).structured_content
        assert sens["success"] is True
        assert sens["outputs"]["point_count"] == 4
        assert sens["outputs"]["arc_elasticity"] == pytest.approx(1.0, rel=1e-6)

        # 3. Calculation report
        rep = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "calculation-report",
                    "params": {
                        "target_tool_id": "reynolds-number-calculator",
                        "params": base,
                        "title": "Water Pipe Verification",
                    },
                },
            )
        ).structured_content
        assert rep["success"] is True
        md = rep["outputs"]["markdown_report"]
        assert "# Water Pipe Verification" in md
        assert "## Engineering Diagnostics" in md

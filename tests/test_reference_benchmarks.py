"""Exhaustive bridge, reference-calculator, and metrology benchmark suite (Phase 3)."""

from __future__ import annotations

import json
import math

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.bridge import execute_bridge
from toolbox24_mcp.engines.units import convert_units
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server


def test_all_78_bridges_forward_custom_and_reverse():
    with CatalogIndex() as idx:
        bridges = idx.get_all_bridges()
        assert len(bridges) == 78
        for b in bridges:
            bid = b["bridge_id"]
            cfg = idx.get_bridge_config(bid)
            assert cfg is not None
            # Default preset forward
            res_fwd = execute_bridge(bid, {"value": 10.0}, index=idx)
            assert math.isfinite(res_fwd["primary_value"])
            assert res_fwd["diagnostics"]["status"] in ("OK", "WARN", "FAIL")

            # Custom value forward
            res_custom = execute_bridge(bid, {"value": 10.0, "preset": "custom", "custom_value": 2.5}, index=idx)
            assert math.isfinite(res_custom["primary_value"])
            assert res_custom["preset_key"] == "custom"

            # Reverse direction if supported
            if cfg.get("allow_reverse"):
                res_rev = execute_bridge(bid, {"value": 10.0, "direction": "reverse"}, index=idx)
                assert math.isfinite(res_rev["primary_value"])


@pytest.mark.asyncio
async def test_scientific_calculators_against_published_reference_values(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex() as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        # 1. IAPWS-IF97 water saturation at 100 C (~101.325 kPa)
        steam = (
            await srv.call_tool(
                "execute_tool",
                {"tool_id": "fluid-properties-lookup", "params": {"fluid": "water", "temperature_c": 100.0}},
            )
        ).structured_content["outputs"]
        psat = steam.get("saturation_pressure_pa") or steam.get("pressure_pa")
        assert psat == pytest.approx(101325.0, rel=1e-2)

        # 2. ASTM B258 12 AWG diameter = 0.127 * 92^((36-12)/39) = 2.0525 mm
        awg = (
            await srv.call_tool(
                "execute_tool",
                {"tool_id": "awg-ampacity-lookup", "params": {"awg": "12", "material": "copper"}},
            )
        ).structured_content["outputs"]
        assert awg["diameter_mm"] == pytest.approx(2.0525, rel=1e-3)

        # 3. Optical dispersion N-BK7 at 587.56 nm (~1.5168)
        opt = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "optical-dispersion-lookup",
                    "params": {"material": "N-BK7", "wavelength": 587.56, "wavelength_unit": "nm"},
                },
            )
        ).structured_content["outputs"]
        assert opt["refractive_index_n"] == pytest.approx(1.5168, rel=1e-3)

        # 4. Heat Exchanger LMTD: dT1 = 120-50 = 70, dT2 = 60-20 = 40 -> LMTD = 30 / ln(70/40)
        lmtd = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "heat-exchanger-lmtd-calculator",
                    "params": {
                        "t_hot_in_c": 120,
                        "t_hot_out_c": 60,
                        "t_cold_in_c": 20,
                        "t_cold_out_c": 50,
                        "flow_arrangement": "counter_flow",
                        "overall_u_w_m2k": 500,
                        "area_m2": 4.0,
                    },
                },
            )
        ).structured_content["outputs"]
        expected_lmtd = 30.0 / math.log(70.0 / 40.0)
        assert lmtd["lmtd_k"] == pytest.approx(expected_lmtd, rel=1e-4)
        assert lmtd["heat_duty_w"] == pytest.approx(500.0 * 4.0 * expected_lmtd, rel=1e-4)

        # 5. Negative density Reynolds -> ToolError (dimensional/physical bounds)
        with pytest.raises(ToolError, match="density_kg_m3"):
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "reynolds-number-calculator",
                    "params": {"density_kg_m3": -998, "velocity_m_s": 2, "diameter_m": 0.05, "viscosity_pa_s": 0.001},
                },
            )


def test_unit_conversion_and_symbol_resolution_benchmarks():
    with CatalogIndex() as idx:
        # Representative cross-domain unit benchmark pairs
        cases = [
            (1.0, "kWh", "MJ", "energy", 3.6),
            (100.0, "psi", "Pa", "pressure", 689475.7293168361),
            (100.0, "°C", "K", "temperature", 373.15),
            (32.0, "°F", "°C", "temperature", 0.0),
            (1.0, "bar", "kPa", "pressure", 100.0),
            (1.0, "m", "in", "length", 1.0 / 0.0254),
            (1.0, "hp", "W", "power", 745.6998715822702),
            (10.0, "Δ°C", "Δ°F", "temperature-interval", 18.0),
            (10.0, "L/100km", "mpg", "fuel-economy", 23.52145833),
        ]
        for val, frm, to, cat, expected in cases:
            res = convert_units(val, frm, to, category=cat, index=idx)
            assert res["value"] == pytest.approx(expected, rel=1e-5), f"{val} {frm}->{to}"

        # Unicode micro symbol normalization
        um_matches = idx.resolve_unit_token("μm")
        assert any(m["unit_key"] == "micrometer" for m in um_matches)

        # Verify all 97 calculators have valid JSON examples in catalog
        calc_rows = idx._fetchall("SELECT tool_id, example_json FROM tools WHERE tool_type = 'calculator'")
        assert len(calc_rows) == 97
        for row in calc_rows:
            ex = json.loads(row["example_json"])
            assert isinstance(ex, dict) and ex

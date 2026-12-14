"""Unit tests for the pure-Python SI conversion engine and metrological integrity gates."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.units import convert_units, parse_number
from toolbox24_mcp.index.search import CatalogIndex


@pytest.fixture(scope="module")
def catalog_index():
    with CatalogIndex(mode="stdio") as idx:
        yield idx


def test_kwh_to_mj_exact(catalog_index: CatalogIndex):
    res = convert_units(1.0, "kWh", "MJ", index=catalog_index)
    assert res["value"] == pytest.approx(3.6, rel=1e-12)
    assert res["value_exact"] == "3.6"
    assert res["category"] == "energy"
    assert res["si_derivation_proof"] is not None
    assert res["si_derivation_proof"]["coherent_si_unit"] == "J"
    assert res["is_active_route"] is True


def test_temperature_celsius_to_kelvin(catalog_index: CatalogIndex):
    res = convert_units(100.0, "degC", "K", index=catalog_index)
    assert res["value"] == pytest.approx(373.15, rel=1e-12)
    assert res["value_exact"] == "373.15"
    assert res["category"] == "temperature"


def test_temperature_fahrenheit_to_celsius(catalog_index: CatalogIndex):
    res = convert_units(32.0, "degF", "degC", index=catalog_index)
    assert res["value"] == pytest.approx(0.0, abs=1e-12)
    assert res["value_exact"] == "0"
    assert res["category"] == "temperature"


def test_no_false_zero_small_factors(catalog_index: CatalogIndex):
    cats = catalog_index.get_all_categories()
    assert len(cats) == 93
    checked_units = 0
    for cat in cats:
        units = catalog_index.get_units_for_category(cat["slug"])
        for unit in units:
            checked_units += 1
            f = parse_number(unit["factor_to_si"])
            assert f != 0, f"Zero factor found in {cat['slug']}.{unit['unit_key']}"
    assert checked_units >= 2300


def test_dimensional_mismatch_torque_to_power(catalog_index: CatalogIndex):
    with pytest.raises(ToolError, match="Dimensional mismatch"):
        convert_units(10.0, "N·m", "W", index=catalog_index)


def test_energy_does_not_contain_newton_meter(catalog_index: CatalogIndex):
    energy_units = catalog_index.get_units_for_category("energy")
    unit_keys = {u["unit_key"] for u in energy_units}
    assert "newton_meter" not in unit_keys
    assert "joule" in unit_keys


def test_zero_top_level_engine_imports():
    script = (
        "import sys; "
        "import toolbox24_mcp.index.search; "
        "import toolbox24_mcp.server; "
        "loaded = sorted(m for m in sys.modules if m.startswith('toolbox24_mcp.engines')); "
        "import json; print(json.dumps(loaded))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = json.loads(proc.stdout.strip())
    assert loaded == [], f"Unexpected top-level engine imports: {loaded}"

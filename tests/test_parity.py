"""Differential parity and catalog integrity tests against ToolBox24 PHP/MySQL."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.bridge import execute_bridge
from toolbox24_mcp.engines.units import convert_units, parse_number
from toolbox24_mcp.index.search import CatalogIndex

PHP_EXE = Path(r"c:\xampp\php\php.exe")
TOOLBOX24_DIR = Path(r"c:\xampp\htdocs\toolbox24")
CATALOG_PATH = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "toolbox24_mcp"
    / "index"
    / "catalog.sqlite"
)
MAX_CATALOG_BYTES = 1_572_864  # 1.5 MiB


def _run_php_batch(php_code: str, payload: dict[str, Any], tmp_path: Path) -> dict[str, Any]:
    if not PHP_EXE.is_file() or not TOOLBOX24_DIR.is_dir():
        pytest.skip("Sibling PHP runtime or toolbox24 checkout not available")

    script_file = tmp_path / "parity_runner.php"
    input_file = tmp_path / "parity_input.json"
    script_file.write_text(php_code, encoding="utf-8")
    input_file.write_text(json.dumps(payload), encoding="utf-8")

    proc = subprocess.run(
        [str(PHP_EXE), str(script_file), str(input_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def catalog_index():
    with CatalogIndex(mode="stdio") as idx:
        yield idx


def test_catalog_sqlite_structure_and_size(catalog_index: CatalogIndex):
    assert CATALOG_PATH.is_file(), f"Missing {CATALOG_PATH}"
    size_bytes = CATALOG_PATH.stat().st_size
    print(f"\n[catalog] catalog.sqlite size={size_bytes} bytes")
    assert size_bytes <= MAX_CATALOG_BYTES

    cats = catalog_index.get_all_categories()
    assert len(cats) == 93
    converter_cats = [c for c in cats if c["kind"] == "converter"]
    assert len(converter_cats) == 85

    bridge_rows = catalog_index._fetchall("SELECT bridge_id, category_slug FROM bridges")
    bridge_ids = {str(r["bridge_id"]) for r in bridge_rows}
    bridge_cats = {str(r["category_slug"]) for r in bridge_rows}
    assert len(bridge_rows) == 78
    assert "radiation_dose_accumulation" not in bridge_ids
    assert "currency" not in bridge_cats

    # Verify zero/non-finite factor_to_si rejection
    unit_rows = catalog_index._fetchall(
        "SELECT category_slug, unit_key, factor_to_si, offset_to_si FROM units"
    )
    assert len(unit_rows) >= 2300
    for row in unit_rows:
        f = parse_number(str(row["factor_to_si"]))
        assert f != 0, f"Zero factor_to_si in {row['category_slug']}.{row['unit_key']}"
        assert math.isfinite(float(f))
        o = parse_number(str(row["offset_to_si"]))
        assert math.isfinite(float(o))

    # newton_meter must be excluded from energy
    energy_keys = {u["unit_key"] for u in catalog_index.get_units_for_category("energy")}
    assert "newton_meter" not in energy_keys


def test_three_point_probing_classifications(catalog_index: CatalogIndex):
    # Temperature scales normalized to SI Kelvin with exact rational recovery
    temp_cat = catalog_index.get_category("temperature")
    assert temp_cat is not None
    assert temp_cat["coherent_si_unit"] == "K"
    temp_units = {u["unit_key"]: u for u in catalog_index.get_units_for_category("temperature")}
    for key in (
        "celsius",
        "fahrenheit",
        "kelvin",
        "rankine",
        "delisle",
        "newton",
        "reaumur",
        "romer",
        "triple_point_of_water",
    ):
        assert temp_units[key]["conversion_type"] in ("affine", "linear")
    assert temp_units["celsius"]["factor_to_si"] == "1"
    assert temp_units["celsius"]["offset_to_si"] == "273.15"
    assert temp_units["fahrenheit"]["factor_to_si"] == "5/9"
    assert temp_units["fahrenheit"]["offset_to_si"] == "459.67"
    assert temp_units["kelvin"]["offset_to_si"] == "0"
    assert temp_units["delisle"]["factor_to_si"] == "-2/3"
    assert temp_units["delisle"]["offset_to_si"] == "-559.725"
    assert temp_units["newton"]["factor_to_si"] == "100/33"
    assert temp_units["romer"]["factor_to_si"] == "40/21"

    # Frequency: 31 wavelength units classified as reciprocal
    freq_units = catalog_index.get_units_for_category("frequency")
    freq_recip = [u for u in freq_units if u["conversion_type"] == "reciprocal"]
    assert len(freq_recip) == 31
    assert all("wavelength" in u["unit_key"] for u in freq_recip)

    # Fuel economy: 6 volume_per_distance reciprocal + 5 distance_per_volume linear
    fuel_units = catalog_index.get_units_for_category("fuel-economy")
    fuel_recip = {u["unit_key"] for u in fuel_units if u["conversion_type"] == "reciprocal"}
    fuel_lin = {u["unit_key"] for u in fuel_units if u["conversion_type"] == "linear"}
    assert fuel_recip == {
        "liters_per_100_kilometers",
        "liter_per_100_kilometers",
        "gallons_us_per_100_miles",
        "gallon_us_per_100_miles",
        "gallons_uk_per_100_miles",
        "gallon_uk_per_100_miles",
    }
    assert fuel_lin == {
        "kilometer_per_liter",
        "kilometers_per_liter",
        "miles_per_gallon_us",
        "miles_per_gallon_uk",
        "miles_per_liter",
    }

    # Numbers: 39 radix units
    num_units = catalog_index.get_units_for_category("numbers")
    assert len(num_units) == 39
    assert all(u["conversion_type"] == "radix" for u in num_units)

    # Color: 7 color formats
    color_units = catalog_index.get_units_for_category("color")
    assert len(color_units) == 7
    assert all(u["conversion_type"] == "color" for u in color_units)


def test_php_differential_parity_all_85_converter_categories(
    catalog_index: CatalogIndex,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # Ensure deterministic currency snapshot comparison without external cached rates
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))

    converter_cats = [c for c in catalog_index.get_all_categories() if c["kind"] == "converter"]
    assert len(converter_cats) == 85

    numeric_routes: list[dict[str, Any]] = []
    for c in converter_cats:
        slug = str(c["slug"])
        if slug in ("color", "numbers"):
            continue
        units = catalog_index.get_units_for_category(slug)
        u_from = units[0]["unit_key"]
        u_to = units[1]["unit_key"] if len(units) > 1 else units[0]["unit_key"]
        numeric_routes.append(
            {
                "category": slug,
                "key": str(c["key"]),
                "from": str(u_from),
                "to": str(u_to),
                "value": 10.0,
            }
        )

    # Targeted high-risk & metrological edge cases
    numeric_routes.extend(
        [
            # CGS electrostatic <-> SI
            {"category": "electric-potential", "key": "electric_potential", "from": "volt", "to": "statvolt", "value": 300.0},
            {"category": "electric-potential", "key": "electric_potential", "from": "statvolt", "to": "volt", "value": 1.0},
            {"category": "charge", "key": "charge", "from": "coulomb", "to": "statcoulomb", "value": 1.0},
            # Affine temperatures including negative-slope Delisle
            {"category": "temperature", "key": "temperature", "from": "celsius", "to": "delisle", "value": 100.0},
            {"category": "temperature", "key": "temperature", "from": "delisle", "to": "celsius", "value": 0.0},
            {"category": "temperature", "key": "temperature", "from": "fahrenheit", "to": "celsius", "value": 212.0},
            {"category": "temperature", "key": "temperature", "from": "kelvin", "to": "rankine", "value": 373.15},
            {"category": "temperature", "key": "temperature", "from": "romer", "to": "newton", "value": 60.0},
            # Reciprocal fuel economy & frequency wavelength
            {"category": "fuel-economy", "key": "fuel_economy", "from": "miles_per_gallon_us", "to": "liters_per_100_kilometers", "value": 30.0},
            {"category": "fuel-economy", "key": "fuel_economy", "from": "liters_per_100_kilometers", "to": "miles_per_gallon_us", "value": 8.0},
            {"category": "fuel-economy", "key": "fuel_economy", "from": "miles_per_gallon_uk", "to": "gallons_uk_per_100_miles", "value": 40.0},
            {"category": "frequency", "key": "frequency", "from": "hertz", "to": "wavelength_in_nanometres", "value": 5e14},
            {"category": "frequency", "key": "frequency", "from": "wavelength_in_nanometres", "to": "terahertz", "value": 600.0},
            # 6 categories where PHP base_unit != coherent_si_unit
            {"category": "angle", "key": "angle", "from": "degree", "to": "radian", "value": 180.0},
            {"category": "concentration-solution", "key": "concentration_solution", "from": "kilogram_per_liter", "to": "gram_per_liter", "value": 1.5},
            {"category": "digital-image-resolution", "key": "digital_image_resolution", "from": "dot_per_inch", "to": "dot_per_meter", "value": 300.0},
            {"category": "volume-dry", "key": "volume_dry", "from": "bushel_us", "to": "cubic_meter", "value": 10.0},
            {"category": "volume-lumber", "key": "volume_lumber", "from": "board_feet", "to": "cubic_meter", "value": 100.0},
        ]
    )

    radix_routes = [
        {"from": "binary", "to": "hexadecimal", "value": "11111111"},
        {"from": "hexadecimal", "to": "decimal", "value": "DEAD"},
        {"from": "decimal", "to": "base_36", "value": "123456"},
        {"from": "base_36", "to": "base_2", "value": "Z9"},
        {"from": "decimal", "to": "binary", "value": "10.625"},
        {"from": "octal", "to": "base_12", "value": "-77"},
    ]

    color_routes = [
        {"from": "hex", "to": "rgb", "value": "#ff8000"},
        {"from": "hex", "to": "hsl", "value": "#ff8000"},
        {"from": "hex", "to": "hsv", "value": "#336699"},
        {"from": "rgb", "to": "hex", "value": "rgb(51, 102, 153)"},
        {"from": "rgba", "to": "hexa", "value": "rgba(255, 0, 128, 0.5)"},
        {"from": "rgba", "to": "hsla", "value": "rgba(100, 150, 200, 0.25)"},
        {"from": "rgba", "to": "hsla", "value": "rgba(255, 0, 128, 0.5)"},
        {"from": "rgba", "to": "hsla", "value": "rgba(0, 0, 0, 0)"},
        {"from": "hsl", "to": "rgb", "value": "hsl(120, 100%, 50%)"},
        {"from": "hsla", "to": "rgba", "value": "hsla(240, 100%, 50%, 0.4)"},
        {"from": "hsv", "to": "hex", "value": "hsv(30, 100%, 100%)"},
    ]

    php_code = r"""<?php
error_reporting(E_ALL & ~E_DEPRECATED & ~E_WARNING);
define('ALTUMCODE', 66);
define('APP_PATH', 'c:/xampp/htdocs/toolbox24/app/');
require 'c:/xampp/htdocs/toolbox24/vendor/autoload.php';
require APP_PATH . 'helpers/Taxonomy.php';
require APP_PATH . 'helpers/ConverterEngine.php';

$payload = json_decode(file_get_contents($argv[1]), true);
$numeric_out = [];
foreach ($payload['numeric'] as $r) {
    $numeric_out[] = \Altum\Helpers\ConverterEngine::convert($r['value'], $r['from'], $r['to'], $r['key']);
}
$radix_out = [];
foreach ($payload['radix'] as $r) {
    $radix_out[] = \Altum\Helpers\ConverterEngine::convert_radix($r['value'], $r['from'], $r['to']);
}
$color_out = [];
foreach ($payload['color'] as $r) {
    $class = '\\OzdemirBurak\\Iris\\Color\\' . ucfirst($r['from']);
    $c = new $class($r['value']);
    $method = 'to' . ucfirst($r['to']);
    $color_out[] = (string) $c->$method();
}
echo json_encode(['numeric' => $numeric_out, 'radix' => $radix_out, 'color' => $color_out]);
"""
    php_res = _run_php_batch(
        php_code,
        {"numeric": numeric_routes, "radix": radix_routes, "color": color_routes},
        tmp_path,
    )

    covered_cats: set[str] = set()
    for route, php_val in zip(numeric_routes, php_res["numeric"], strict=True):
        covered_cats.add(route["category"])
        py_res = convert_units(
            route["value"],
            route["from"],
            route["to"],
            category=route["category"],
            index=catalog_index,
        )
        assert math.isclose(float(py_res["value"]), float(php_val), rel_tol=1e-8, abs_tol=1e-12), (
            f"Parity mismatch on {route}: py={py_res['value']} vs php={php_val}"
        )

    for route, php_val in zip(radix_routes, php_res["radix"], strict=True):
        covered_cats.add("numbers")
        py_res = convert_units(
            route["value"],
            route["from"],
            route["to"],
            category="numbers",
            index=catalog_index,
        )
        assert str(py_res["value"]) == str(php_val), (
            f"Radix mismatch on {route}: py={py_res['value']} vs php={php_val}"
        )

    for route, php_val in zip(color_routes, php_res["color"], strict=True):
        covered_cats.add("color")
        py_res = convert_units(
            route["value"],
            route["from"],
            route["to"],
            category="color",
            index=catalog_index,
        )
        assert str(py_res["value"]) == str(php_val), (
            f"Color mismatch on {route}: py={py_res['value']} vs php={php_val}"
        )

    assert len(covered_cats) == 85


@pytest.mark.parametrize(
    ("rgba_input", "expected_hsla"),
    [
        ("rgba(100, 150, 200, 0.25)", "hsla(211,47%,90%,0.25)"),
        ("rgba(255, 0, 128, 0.5)", "hsla(330,100%,75%,0.5)"),
        ("rgba(0, 0, 0, 0)", "hsla(0,0%,100%,0)"),
    ],
)
def test_rgba_to_hsla_white_blending_regression(
    catalog_index: CatalogIndex,
    rgba_input: str,
    expected_hsla: str,
):
    res = convert_units(
        rgba_input,
        "rgba",
        "hsla",
        category="color",
        index=catalog_index,
    )
    assert res["value"] == expected_hsla


def test_php_differential_parity_all_78_engineering_bridges(
    catalog_index: CatalogIndex,
    tmp_path: Path,
):
    bridges = catalog_index._fetchall(
        "SELECT bridge_id, category_slug, config_json FROM bridges ORDER BY bridge_id"
    )
    assert len(bridges) == 78

    php_code = r"""<?php
error_reporting(E_ALL & ~E_DEPRECATED & ~E_WARNING);
define('ALTUMCODE', 66);
define('APP_PATH', 'c:/xampp/htdocs/toolbox24/app/');
require APP_PATH . 'helpers/Taxonomy.php';
require APP_PATH . 'helpers/ConverterEngine.php';
require APP_PATH . 'helpers/EngineeringBridge.php';

$payload = json_decode(file_get_contents($argv[1]), true);
$out = [];
foreach ($payload['cases'] as $case) {
    $cfg = \Altum\Helpers\EngineeringBridge::get_bridge_config($case['category_slug']);
    $units_data = \Altum\Helpers\ConverterEngine::get_units($case['category_slug']);
    $units = $units_data['units'] ?? [];
    $from_clean = str_replace('-', '_', strtolower(trim($case['input_unit'] ?? ($units_data['base_unit'] ?? ''))));
    $unit_info = $units[$from_clean] ?? \Altum\Helpers\ConverterEngine::resolve_unit_def($units, $from_clean);

    $amount = (float) $case['value'];
    if (!empty($cfg['is_temperature_affine'])) {
        if ($from_clean === 'celsius') $val_in_base = $amount;
        elseif ($from_clean === 'fahrenheit') $val_in_base = ($amount - 32.0) * 5.0 / 9.0;
        elseif ($from_clean === 'kelvin') $val_in_base = $amount - 273.15;
        elseif ($from_clean === 'rankine') $val_in_base = ($amount - 491.67) * 5.0 / 9.0;
        else $val_in_base = $amount;
    } else {
        $factor = (float) ($unit_info['factor'] ?? 1.0);
        $val_in_base = $amount * ($factor > 0 ? (1.0 / $factor) : 1.0);
    }

    if (isset($case['custom_value']) && $case['custom_value'] !== null) {
        $preset_val = (float) $case['custom_value'];
    } else {
        $pkey = $case['preset'] ?? $cfg['default_preset_key'];
        $preset_val = (float) $cfg['presets'][$pkey]['value'];
    }

    $op = $cfg['operation'] ?? 'divide';
    $dir = $case['direction'] ?? 'forward';
    $const = (float) ($cfg['constant_value'] ?? 1.0);
    if ($const == 0.0) $const = 1.0;

    if ($dir === 'reverse') {
        if ($op === 'divide') $target_si = $val_in_base * $preset_val * $const;
        elseif ($op === 'multiply') $target_si = ($val_in_base / $preset_val) * $const;
        elseif ($op === 'inverse_divide') $target_si = ($preset_val / $val_in_base) * $const;
        else $target_si = $val_in_base * $preset_val * $const;
    } else {
        if ($op === 'divide') $target_si = ($val_in_base / $preset_val) * $const;
        elseif ($op === 'multiply') $target_si = $val_in_base * $preset_val * $const;
        elseif ($op === 'inverse_divide') $target_si = ($preset_val / $val_in_base) * $const;
        else $target_si = ($val_in_base / $preset_val) * $const;
    }

    $pk = $cfg['primary_output_key'];
    $primary = $target_si * (float) $cfg['outputs'][$pk]['factor_from_si'];
    $out[] = ['bridge_id' => $cfg['engine_id'], 'target_si' => $target_si, 'primary' => $primary];
}
echo json_encode(['results' => $out]);
"""

    cases: list[dict[str, Any]] = [
        {"bridge_id": str(b["bridge_id"]), "category_slug": str(b["category_slug"]), "value": 10.0}
        for b in bridges
        if str(b["bridge_id"]) != "radiation_equivalent_energy"
    ]

    # Add targeted edge cases: multiply, divide, inverse_divide, thermal expansion,
    # volume material mass, allow_reverse, alternate preset, custom_value, non-base input_unit
    by_id = {str(b["bridge_id"]): json.loads(str(b["config_json"])) for b in bridges}

    # inverse_divide bridge (frequency_electromagnetic_wavelength)
    cases.append(
        {
            "bridge_id": "frequency_electromagnetic_wavelength",
            "category_slug": "frequency",
            "value": 100.0,
            "input_unit": "megahertz",
        }
    )
    # temperature_thermal_expansion (affine input + constant_value = 10.0)
    cases.append(
        {
            "bridge_id": "temperature_thermal_expansion",
            "category_slug": "temperature",
            "value": 212.0,
            "input_unit": "fahrenheit",
            "custom_value": 1.2e-5,
        }
    )
    # volume_material_mass (constant_value = 0.001 + non-base liter input)
    cases.append(
        {
            "bridge_id": "volume_material_mass",
            "category_slug": "volume",
            "value": 500.0,
            "input_unit": "liter",
        }
    )

    # First multiply, first divide, and first allow_reverse bridge with alternate preset + reverse
    for bid, cfg in by_id.items():
        if bid == "radiation_equivalent_energy":
            continue
        if cfg.get("allow_reverse"):
            non_default_presets = [
                k for k in cfg.get("presets", {}) if k != cfg.get("default_preset_key") and k != "custom"
            ]
            cases.append(
                {
                    "bridge_id": bid,
                    "category_slug": cfg["category_slug"],
                    "value": 25.0,
                    "preset": non_default_presets[0] if non_default_presets else cfg["default_preset_key"],
                    "direction": "reverse",
                }
            )
            break

    for bid, cfg in by_id.items():
        if cfg.get("operation") == "multiply":
            cases.append(
                {
                    "bridge_id": bid,
                    "category_slug": cfg["category_slug"],
                    "value": 12.5,
                    "custom_value": 3.25,
                }
            )
            break

    for bid, cfg in by_id.items():
        if cfg.get("operation") == "divide":
            cases.append(
                {
                    "bridge_id": bid,
                    "category_slug": cfg["category_slug"],
                    "value": 42.0,
                    "custom_value": 2.5,
                }
            )
            break

    php_res = _run_php_batch(php_code, {"cases": cases}, tmp_path)

    for case, php_out in zip(cases, php_res["results"], strict=True):
        # These two bridges were intentionally corrected in toolbox24-mcp (P0/P1):
        # radiation_equivalent_energy (Sv -> Gy via D = H / w_R) and
        # surface_tension_capillary_pressure (Young-Laplace with cos(theta)).
        if case["bridge_id"] == "radiation_equivalent_energy":
            continue
        params: dict[str, Any] = {"value": case["value"]}
        if "input_unit" in case:
            params["input_unit"] = case["input_unit"]
        if "preset" in case:
            params["preset"] = case["preset"]
        if "custom_value" in case:
            params["custom_value"] = case["custom_value"]
        if "direction" in case:
            params["direction"] = case["direction"]

        py_out = execute_bridge(f"bridge:{case['bridge_id']}", params, index=catalog_index)
        assert math.isclose(
            float(py_out["target_si"]), float(php_out["target_si"]), rel_tol=1e-9, abs_tol=1e-12
        ), f"Bridge target_si mismatch for {case}"
        assert math.isclose(
            float(py_out["primary_value"]), float(php_out["primary"]), rel_tol=1e-9, abs_tol=1e-12
        ), f"Bridge primary mismatch for {case}"
        assert len(py_out["outputs"]) >= 1
        assert len(py_out["derivation_steps"]) == 4


def test_complement_table_inactive_pairs_behavior(catalog_index: CatalogIndex):
    # Pick an inactive pair directly from catalog.sqlite
    row = catalog_index._fetchone(
        """
        SELECT ip.category_slug, ip.from_key, ip.to_key,
               uf.slug AS from_slug, ut.slug AS to_slug
        FROM inactive_pairs ip
        JOIN units uf ON uf.category_slug = ip.category_slug AND uf.unit_key = ip.from_key
        JOIN units ut ON ut.category_slug = ip.category_slug AND ut.unit_key = ip.to_key
        LIMIT 1
        """
    )
    assert row is not None
    cat_slug = str(row["category_slug"])
    from_key = str(row["from_key"])
    to_key = str(row["to_key"])

    # hub_fallback computes exact result and falls back to category hub URL
    hub_res = convert_units(
        1.0,
        from_key,
        to_key,
        category=cat_slug,
        index=catalog_index,
        inactive_pair_mode="hub_fallback",
    )
    assert hub_res["is_active_route"] is False
    assert hub_res["citation"]["canonical_url"] == f"https://www.toolbox24.org/{cat_slug}"
    assert math.isfinite(float(hub_res["value"]))

    # strict mode raises ToolError
    with pytest.raises(ToolError, match="inactive"):
        convert_units(
            1.0,
            from_key,
            to_key,
            category=cat_slug,
            index=catalog_index,
            inactive_pair_mode="strict",
        )

    # Active pair returns canonical pair URL and is_active_route=True
    active_res = convert_units(
        1.0,
        "kilowatt_hour",
        "megajoule",
        category="energy",
        index=catalog_index,
        inactive_pair_mode="strict",
    )
    assert active_res["is_active_route"] is True
    assert active_res["citation"]["canonical_url"] == "https://www.toolbox24.org/kilowatt-hour-to-megajoule"

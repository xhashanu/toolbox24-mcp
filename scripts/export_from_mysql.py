"""Export ToolBox24 PHP unit/bridge/calculator registries and MySQL routes into catalog.sqlite.

Usage:
    python scripts/export_from_mysql.py \
        --toolbox24-dir c:/xampp/htdocs/toolbox24 \
        --out src/toolbox24_mcp/index/catalog.sqlite
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

MAX_CATALOG_BYTES = 1_572_864  # 1.5 MiB hard ceiling
TOL_PROBE = 1e-9
TOL_RATIONAL = 1e-11

# Categories whose PHP `base_unit` differs from their metrological `coherent_si_unit`.
# Value is either a known exact multiplier (1 base_unit = factor * coherent_si_unit)
# or a unit_key in that category whose PHP `factor` gives (1 base_unit = unit_factor * coherent_si).
COHERENT_SI_OVERRIDES: dict[str, dict[str, Any]] = {
    "angle": {"si_unit": "rad", "ref_unit_key": "radian"},
    "concentration_solution": {"si_unit": "kg/m³", "exact_base_to_si": Fraction(1000)},
    "digital_image_resolution": {"si_unit": "dot/m", "ref_unit_key": "dot_per_meter"},
    "temperature": {"si_unit": "K", "exact_base_to_si": Fraction(1), "offset_c_to_k": Fraction("273.15")},
    "volume_dry": {"si_unit": "m³", "ref_unit_key": "cubic_meter"},
    "volume_lumber": {"si_unit": "m³", "ref_unit_key": "cubic_meter"},
}

FALLBACK_DIM_META: dict[str, dict[str, str]] = {
    "moisture_vapor_permeance": {
        "vector": "[M⁻¹ L⁻² T³]",
        "quantity": "Moisture Vapor Permeance",
        "si_base": "kilogram per pascal second square meter (kg/(Pa·s·m²))",
        "law": "Fickian Water Vapor Permeance Relation (WVP = J_v / Δp_v)",
        "standard": "ISO 12572:2016, ASTM E96",
    },
    "radiation_dose_rate": {
        "vector": "[L² T⁻³]",
        "quantity": "Radiation Absorbed Dose Rate",
        "si_base": "gray per second (Gy/s)",
        "law": "Ionizing Radiation Energy Deposition Rate (Ḋ = dD / dt)",
        "standard": "ISO 80000-10:2019, ICRU Report 90",
    },
    "color": {
        "vector": "Color Space",
        "quantity": "Digital Color Formats",
        "si_base": "hex",
        "law": "sRGB / CIE Trichromatic Colorimetric Transform",
        "standard": "IEC 61966-2-1, W3C CSS Color Module",
    },
}

CALCULATOR_SUBCATEGORY_MODULES: dict[str, str] = {
    "core_math": "toolbox24_mcp.engines.calculators.core_math",
    "physics_engineering": "toolbox24_mcp.engines.calculators.physics",
    "industrial_electrical": "toolbox24_mcp.engines.calculators.electrical",
    "cs_networking": "toolbox24_mcp.engines.calculators.cs_net",
    "math_stats": "toolbox24_mcp.engines.calculators.math_stats",
    "construction": "toolbox24_mcp.engines.calculators.construction",
    "finance_business": "toolbox24_mcp.engines.calculators.finance",
}

UTILITY_CATEGORY_MODULES: dict[str, str] = {
    "encoding": "toolbox24_mcp.engines.utilities.encoding",
    "text": "toolbox24_mcp.engines.utilities.text",
    "developer": "toolbox24_mcp.engines.utilities.developer",
    "generator": "toolbox24_mcp.engines.utilities.generators",
    "checker": "toolbox24_mcp.engines.utilities.checkers",
    "image": "toolbox24_mcp.engines.utilities.media",
    "misc": "toolbox24_mcp.engines.utilities.media",
}

LOCAL_ONLY_CHECKERS = {"password-strength-checker", "file-mime-type-checker"}
NETWORK_MISC_TOOLS = {"youtube-thumbnail-downloader"}

# High-frequency ConverterEngine alias maps (from ConverterEngine::resolve_unit_def)
CONVERTER_ENGINE_ALIASES: dict[str, str] = {
    "kg": "kilogram",
    "g": "gram",
    "mg": "milligram",
    "ug": "microgram",
    "lb": "pound",
    "lbs": "pound",
    "oz": "ounce",
    "t": "tonne",
    "ct": "carat",
    "m": "meter",
    "cm": "centimeter",
    "mm": "millimeter",
    "km": "kilometer",
    "in": "inch",
    "inches": "inch",
    "ft": "foot",
    "feet": "foot",
    "yd": "yard",
    "yards": "yard",
    "mi": "mile",
    "miles": "mile",
    "au": "astronomical_unit",
    "kph": "kilometer_per_hour",
    "kmh": "kilometer_per_hour",
    "mph": "mile_per_hour",
    "mps": "meter_per_second",
    "fps": "foot_per_second",
    "knots": "knot",
    "c": "celsius",
    "f": "fahrenheit",
    "k": "kelvin",
    "l": "liter",
    "liters": "liter",
    "ml": "milliliter",
    "gal": "gallon_us",
    "gallon": "gallon_us",
    "gallons": "gallon_us",
    "qt": "quart_us",
    "quart": "quart_us",
    "quarts": "quart_us",
    "pt": "pint_us",
    "pint": "pint_us",
    "pints": "pint_us",
    "tbsp": "tablespoon_us",
    "tablespoon": "tablespoon_us",
    "tablespoons": "tablespoon_us",
    "tsp": "teaspoon_us",
    "teaspoon": "teaspoon_us",
    "teaspoons": "teaspoon_us",
    "cup": "cup_us",
    "cups": "cup_us",
    "sq_ft": "square_foot",
    "square_feet": "square_foot",
    "sq_feet": "square_foot",
    "sq_m": "square_meter",
    "square_meters": "square_meter",
    "sq_meters": "square_meter",
    "acres": "acre",
    "ha": "hectare",
    "hectares": "hectare",
    "psi": "pound_force_per_square_inch",
    "pa": "pascal",
    "kpa": "kilopascal",
    "mpa": "megapascal",
    "gpa": "gigapascal",
    "atm": "standard_atmosphere",
    "j": "joule",
    "kj": "kilojoule",
    "cal": "calorie_thermochemical",
    "kcal": "kilocalorie_thermochemical",
    "btu": "british_thermal_unit_it",
    "w": "watt",
    "kw": "kilowatt",
    "mw": "megawatt",
    "gw": "gigawatt",
    "hp": "horsepower_mechanical",
    "nm": "newton_meter",
    "ft_lb": "pound_force_foot",
    "ft_lbs": "pound_force_foot",
    "b": "byte",
    "bytes": "byte",
    "kb": "kilobyte",
    "mb": "megabyte",
    "gb": "gigabyte",
    "tb": "terabyte",
    "pb": "petabyte",
    "kbps": "kilobit_per_second",
    "mbps": "megabit_per_second",
    "gbps": "gigabit_per_second",
    "s": "second",
    "sec": "second",
    "seconds": "second",
    "ms": "millisecond",
    "us": "microsecond",
    "ns": "nanosecond",
    "min": "minute",
    "mins": "minute",
    "minutes": "minute",
    "h": "hour",
    "hr": "hour",
    "hrs": "hour",
    "hours": "hour",
    "d": "day",
    "days": "day",
    "wk": "week",
    "weeks": "week",
    "mo": "month",
    "months": "month",
    "yr": "year",
    "years": "year",
    "hz": "hertz",
    "khz": "kilohertz",
    "mhz": "megahertz",
    "ghz": "gigahertz",
    "a": "ampere",
    "amp": "ampere",
    "amps": "ampere",
    "ma": "milliampere",
    "v": "volt",
    "kv": "kilovolt",
    "mv": "millivolt",
    "n": "newton",
    "kn": "kilonewton",
    "cubic_feet": "cubic_foot",
    "cubic_inches": "cubic_inch",
    "cubic_yards": "cubic_yard",
    "meters_per_second": "meter_per_second",
    "miles_per_hour": "mile_per_hour",
    "feet_per_second": "foot_per_second",
    "kilometers_per_hour": "kilometer_per_hour",
    "milliamps": "milliampere",
    "esu_of_electric_potential": "statvolt",
    "emu_of_electric_potential": "abvolt",
    "watt_ampere": "volt",
    "esu_of_charge": "statcoulomb",
    "emu_of_charge": "abcoulomb",
    "esu_of_resistance": "statohm",
    "emu_of_resistance": "abohm",
    "esu_of_capacitance": "statfarad",
    "emu_of_capacitance": "abfarad",
    "esu_of_current": "statampere",
    "emu_of_current": "abampere",
    "esu_of_inductance": "stathenry",
    "emu_of_inductance": "abhenry",
    "volt_ampere": "ohm",
    "ampere_volt": "siemens",
    "coulomb_volt": "farad",
    "statvolt_centimeter": "statvolt_per_centimeter",
    "statvolt_inch": "statvolt_per_inch",
    "statvolt_cm": "statvolt_per_centimeter",
    "atmosphere": "standard_atmosphere",
    "atmosphere_standard": "standard_atmosphere",
    "atmosphere_technical": "technical_atmosphere",
    "revolutions_per_minute": "revolution_per_minute",
    "cgs_e_m_unit": "abampere",
    "cgs_e_s_unit": "statampere",
    "franklin": "statcoulomb",
    "biot": "abampere",
    "part_million_ppm": "part_per_million",
    "part_per_million_ppm": "part_per_million",
    "dot_inch": "dot_per_inch",
    "pixel_inch": "pixel_per_inch",
    "meter_candle": "lux",
    "centimeter_candle": "phot",
    "flame": "candela",
    "candle_international": "international_candle",
    "postscript_point": "point_postscript",
    "pica_printers": "pica_computer",
    "point_printers": "point_printer",
    "one_second": "becquerel",
    "disintegrations_second": "becquerel",
    "disintegrations_minute": "disintegrations_per_minute",
    "newton_coulomb": "volt_per_meter",
    "weber_ampere": "henry",
    "reciprocal_siemens": "ohm",
    "siemens_meter": "siemens_per_meter",
    "picosiemens_meter": "picosiemens_per_meter",
    "abmho_meter": "abmho_per_meter",
    "abmho_centimeter": "abmho_per_centimeter",
    "statmho_meter": "statmho_per_meter",
    "statmho_centimeter": "statmho_per_centimeter",
    "mho_meter": "siemens_per_meter",
    "mho_centimeter": "mho_per_centimeter",
    "arcminute": "minute_of_arc",
    "arcsecond": "second_of_arc",
    "arcmin": "minute_of_arc",
    "arcsec": "second_of_arc",
    "permeability_0_c": "permeability_0c",
    "permeability_23_c": "permeability_23c",
    "pound_foot": "pound_force_foot",
    "pound_inch": "pound_force_inch",
    "ounce_foot": "ounce_force_foot",
    "ounce_inch": "ounce_force_inch",
    "gram_centimeter": "gram_force_centimeter",
    "kilogram_meter": "kilogram_force_meter",
    "gram_liter": "gram_per_liter",
    "milligram_liter": "milligram_per_liter",
    "kilogram_liter": "kilogram_per_liter",
    "pound_gallon_us": "pound_per_gallon_us",
    "pound_gallon_uk": "pound_per_gallon_uk",
    "grain_gallon_us": "grain_per_gallon_us",
    "grain_gallon_uk": "grain_per_gallon_uk",
    "pound_cubic_foot": "pound_per_cubic_foot",
    "pound_million_gallon_us": "pound_per_million_gallon_us",
    "pound_million_gallon_uk": "pound_per_million_gallon_uk",
    "ampere_turn_meter": "ampere_turn_per_meter",
    "centimeter_of_water": "centimeter_water_4_c",
    "inch_of_water": "inch_water_4_c",
    "inch_of_mercury": "inch_mercury_0_c",
    "millimeter_of_mercury": "millimeter_mercury_0_c",
    "millimeter_of_water": "millimeter_water_4_c",
    "foot_of_water": "foot_water_4_c",
    "centimeter_water_4c": "centimeter_water_4_c",
    "millimeter_water_4c": "millimeter_water_4_c",
    "centimeter_mercury_0c": "centimeter_mercury_0_c",
    "millimeter_mercury_0c": "millimeter_mercury_0_c",
    "inch_mercury_32f": "inch_mercury_32_f",
    "inch_mercury_60f": "inch_mercury_60_f",
    "foot_water_4c": "foot_water_4_c",
    "foot_water_60f": "foot_water_60_f",
    "darcys": "darcy",
    "millidarcys": "millidarcy",
    "watt_meter_k": "watt_per_meter_kelvin",
    "kilowatt_meter_k": "kilowatt_per_meter_kelvin",
    "watt_square_meter_k": "watt_per_square_meter_kelvin",
    "degc": "celsius",
    "degf": "fahrenheit",
    "degr": "rankine",
    "degre": "reaumur",
    "degn": "newton",
    "degde": "delisle",
    "degro": "romer",
}

PHP_EXTRACTOR = r"""<?php
error_reporting(E_ALL & ~E_DEPRECATED & ~E_WARNING);
$tbDir = $argv[1];
define('ALTUMCODE', 66);
define('APP_PATH', $tbDir . DIRECTORY_SEPARATOR . 'app' . DIRECTORY_SEPARATOR);

require $tbDir . DIRECTORY_SEPARATOR . 'config.php';
require APP_PATH . 'helpers/ConverterEngine.php';
require APP_PATH . 'helpers/EngineeringBridge.php';
require APP_PATH . 'helpers/Taxonomy.php';
require APP_PATH . 'helpers/66toolkit.php';

$groups = require APP_PATH . 'includes/tool_groups.php';
$categories = require APP_PATH . 'includes/tools_categories.php';
$dimMeta = require APP_PATH . 'includes/category_dimensional_metadata.php';
$calcs = require $tbDir . DIRECTORY_SEPARATOR . 'calculators_registry' . DIRECTORY_SEPARATOR . 'registry.php';
$colorUnits = require APP_PATH . 'includes/tools/color_converter_units.php';

$unitFiles = [];
foreach (glob(APP_PATH . 'includes/unit_definitions/*.php') as $file) {
    $catKey = basename($file, '.php');
    $def = require $file;
    if (!is_array($def) || empty($def['units'])) {
        continue;
    }
    $unitsOut = [];
    foreach ($def['units'] as $uKey => $uInfo) {
        $probe = null;
        if ($catKey !== 'numbers' && isset($uInfo['to_base']) && is_callable($uInfo['to_base'])) {
            $probe = [
                'p1' => (float) $uInfo['to_base'](1.0),
                'p2' => (float) $uInfo['to_base'](2.0),
                'p4' => (float) $uInfo['to_base'](4.0),
            ];
        }
        $unitsOut[$uKey] = [
            'name' => \Altum\Helpers\Taxonomy::clean_unit_name((string) ($uInfo['name'] ?? $uKey)),
            'symbol' => (string) ($uInfo['symbol'] ?? $uKey),
            'factor' => isset($uInfo['factor']) && is_numeric($uInfo['factor']) ? (float) $uInfo['factor'] : null,
            'has_closure' => isset($uInfo['to_base']) && is_callable($uInfo['to_base']),
            'probe' => $probe,
            'radix' => $uInfo['radix'] ?? null,
        ];
    }
    $unitFiles[$catKey] = [
        'base_unit' => $def['base_unit'] ?? array_key_first($unitsOut),
        'units' => $unitsOut,
    ];
}

// Active category-coupled bridges ONLY
$bridges = [];
foreach ($categories as $catSlug => $catMeta) {
    $cfg = \Altum\Helpers\EngineeringBridge::get_bridge_config($catSlug);
    if ($cfg) {
        $bridges[$cfg['engine_id']] = $cfg;
    }
}

// Non-calculator standalone/generator/checker PHP fallback list
$fallbackTools = array_merge(
    require APP_PATH . 'includes/tools/checker_tools.php',
    require APP_PATH . 'includes/tools/text_tools.php',
    require APP_PATH . 'includes/tools/encoding_tools.php',
    require APP_PATH . 'includes/tools/generator_tools.php',
    require APP_PATH . 'includes/tools/developer_tools.php',
    require APP_PATH . 'includes/tools/image_manipulation_tools.php',
    require APP_PATH . 'includes/tools/misc_tools.php'
);
$fallbackToolMeta = [];
foreach ($fallbackTools as $tKey => $tInfo) {
    $slug = str_replace('_', '-', $tKey);
    $name = ucwords(str_replace('_', ' ', $tKey));
    $desc = function_exists('get_tool_micro_description')
        ? get_tool_micro_description($tKey, $name)
        : "Online {$name} tool";
    $fallbackToolMeta[$slug] = [
        'tool_slug' => $slug,
        'category_key' => $tInfo['category'] ?? 'misc_tools',
        'name' => $name,
        'short_desc' => $desc,
    ];
}

// MySQL tools_registry + tools_seo_content
$mysqlSynced = false;
$mysqlError = null;
$enabledPairsByCat = [];
$mysqlTools = [];

mysqli_report(MYSQLI_REPORT_OFF);
$mysqli = @new mysqli(DATABASE_SERVER, DATABASE_USERNAME, DATABASE_PASSWORD, DATABASE_NAME);
if ($mysqli && !$mysqli->connect_errno) {
    $mysqli->set_charset('utf8mb4');
    $mysqlSynced = true;

    $res = $mysqli->query(
        "SELECT category_slug, tool_slug FROM tools_registry WHERE type = 'converter_combinatorial' AND is_enabled = 1"
    );
    if ($res) {
        while ($row = $res->fetch_assoc()) {
            $cs = $row['category_slug'];
            if (!isset($enabledPairsByCat[$cs])) {
                $enabledPairsByCat[$cs] = [];
            }
            $enabledPairsByCat[$cs][] = $row['tool_slug'];
        }
        $res->free();
    }

    $res2 = $mysqli->query(
        "SELECT r.category_slug, r.tool_slug, r.type, r.search_volume_tier, "
        . "s.h1_title, s.meta_title, s.meta_description "
        . "FROM tools_registry r "
        . "LEFT JOIN tools_seo_content s ON s.tool_id = r.tool_id AND s.language = 'english' "
        . "WHERE r.type != 'converter_combinatorial' AND r.is_enabled = 1 "
        . "ORDER BY r.category_slug, r.tool_slug"
    );
    if ($res2) {
        while ($row = $res2->fetch_assoc()) {
            $mysqlTools[] = $row;
        }
        $res2->free();
    }
    $mysqli->close();
} else {
    $mysqlError = $mysqli ? $mysqli->connect_error : 'mysqli_init_failed';
}

echo json_encode([
    'groups' => $groups,
    'categories' => $categories,
    'dim_meta' => $dimMeta,
    'unit_files' => $unitFiles,
    'color_units' => $colorUnits,
    'bridges' => $bridges,
    'calculators' => $calcs,
    'fallback_tools' => $fallbackToolMeta,
    'mysql_synced' => $mysqlSynced,
    'mysql_error' => $mysqlError,
    'enabled_pairs_by_cat' => $enabledPairsByCat,
    'mysql_tools' => $mysqlTools,
], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
"""


def find_php_executable(explicit: str | None) -> str:
    if explicit:
        return explicit
    candidates = [
        r"c:\xampp\php\php.exe",
        shutil.which("php"),
        "/usr/bin/php",
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            return str(cand)
    raise FileNotFoundError("Could not locate php executable; pass --php <path>.")


def extract_si_symbol(si_base: str) -> str:
    """Extract SI symbol from strings like 'watt per square meter kelvin (W/(m²·K))'."""
    text = si_base.strip()
    if text.endswith(")"):
        depth = 0
        for idx in range(len(text) - 1, -1, -1):
            ch = text[idx]
            if ch == ")":
                depth += 1
            elif ch == "(":
                depth -= 1
                if depth == 0:
                    inner = text[idx + 1 : -1].strip()
                    if inner:
                        return inner
                    break
    return text


def format_decimal_clean(val: float) -> str:
    if val == 0.0:
        return "0"
    # Preserve exact Python float representation cleanly without trailing .0
    s = f"{val:.17g}"
    if "e" not in s and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def recover_rational_or_float(val: float, max_denom: int = 10_000) -> tuple[Fraction | None, str]:
    """Attempt exact rational recovery via Fraction.limit_denominator(10**4) first."""
    if not math.isfinite(val):
        raise ValueError(f"Non-finite value encountered: {val!r}")
    if val == 0.0:
        return Fraction(0), "0"

    frac = Fraction(val).limit_denominator(max_denom)
    tol = TOL_RATIONAL * max(1.0, abs(val))
    if abs(float(frac) - val) <= tol:
        if frac.denominator == 1:
            return frac, str(frac.numerator)
        # Prefer exact decimal if terminating with short representation (e.g. 273.15, 459.67, 90.1395)
        d = frac.denominator
        while d % 2 == 0:
            d //= 2
        while d % 5 == 0:
            d //= 5
        if d == 1 and frac.denominator <= 10_000:
            dec = Decimal(frac.numerator) / Decimal(frac.denominator)
            s = format(dec.normalize(), "f")
            if "." in s:
                s = s.rstrip("0").rstrip(".")
            return frac, s
        return frac, f"{frac.numerator}/{frac.denominator}"

    return None, format_decimal_clean(val)


def format_fraction(frac: Fraction) -> str:
    if frac == 0:
        return "0"
    if frac.denominator == 1:
        return str(frac.numerator)
    d = frac.denominator
    while d % 2 == 0:
        d //= 2
    while d % 5 == 0:
        d //= 5
    if d == 1 and frac.denominator <= 1_000_000:
        dec = Decimal(frac.numerator) / Decimal(frac.denominator)
        s = format(dec.normalize(), "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s
    return f"{frac.numerator}/{frac.denominator}"


def probe_closure_and_normalize(
    cat_key: str,
    u_key: str,
    u_info: dict[str, Any],
    base_to_si_factor: float | Fraction,
    base_to_si_offset: Fraction,
) -> tuple[str, str, str]:
    """Return (conversion_type, factor_to_si_str, offset_to_si_str) normalized to coherent_si_unit."""
    if cat_key == "numbers":
        return "radix", "1", "0"

    probe = u_info.get("probe")
    if probe is not None:
        p1 = float(probe["p1"])
        p2 = float(probe["p2"])
        p4 = float(probe["p4"])

        # 1. Check reciprocal: 1*f(1) == 2*f(2) == 4*f(4) == k (non-zero)
        k1, k2, k4 = p1, 2.0 * p2, 4.0 * p4
        if (
            p1 != 0.0
            and p2 != 0.0
            and p4 != 0.0
            and abs(k1 - k2) <= TOL_PROBE * abs(k1)
            and abs(k1 - k4) <= TOL_PROBE * abs(k1)
            and abs((p4 - p2) - 2.0 * (p2 - p1)) > TOL_PROBE * abs(p2 - p1)
        ):
            k_si = k1 * float(base_to_si_factor)
            _, k_str = recover_rational_or_float(k_si)
            return "reciprocal", k_str, "0"

        # 2. Check linear / affine: f(4) - f(2) == 2 * (f(2) - f(1))
        slope1 = p2 - p1
        slope2 = (p4 - p2) / 2.0
        scale = max(abs(slope1), abs(slope2), abs(p1), 1e-30)
        if abs(slope1 - slope2) > TOL_PROBE * scale:
            raise ValueError(
                f"Closure for {cat_key}.{u_key} is neither reciprocal nor affine/linear: "
                f"f(1)={p1}, f(2)={p2}, f(4)={p4}"
            )

        slope = (slope1 + slope2) / 2.0
        intercept = 2.0 * p1 - p2

        slope_frac, _ = recover_rational_or_float(slope)
        intercept_frac, _ = recover_rational_or_float(intercept)

        if slope_frac is not None and isinstance(base_to_si_factor, Fraction):
            f_si_frac = slope_frac * base_to_si_factor
            factor_str = format_fraction(f_si_frac)
        else:
            f_si_val = slope * float(base_to_si_factor)
            f_si_frac, factor_str = recover_rational_or_float(f_si_val)

        if base_to_si_offset != 0 or abs(intercept) > TOL_RATIONAL:
            # si = (val + offset_to_si) * factor_to_si = slope * base_to_si * val + (intercept * base_to_si + base_to_si_offset)
            # Wait: for temperature, base_to_si_factor == 1 and base_to_si_offset == 273.15
            if slope_frac is not None and intercept_frac is not None and isinstance(base_to_si_factor, Fraction):
                si_intercept = intercept_frac * base_to_si_factor + base_to_si_offset
                offset_frac = si_intercept / (slope_frac * base_to_si_factor)
                offset_str = format_fraction(offset_frac)
            else:
                si_intercept_val = intercept * float(base_to_si_factor) + float(base_to_si_offset)
                offset_val = si_intercept_val / (slope * float(base_to_si_factor))
                _, offset_str = recover_rational_or_float(offset_val)
            return "affine", factor_str, offset_str

        if cat_key == "temperature":
            return "affine", factor_str, "0"
        return "linear", factor_str, "0"

    # Factor-only unit: PHP computes base_val = val / factor_php
    factor_php = u_info.get("factor")
    if factor_php is None or not math.isfinite(factor_php) or factor_php == 0.0:
        raise ValueError(f"Zero or non-finite factor for {cat_key}.{u_key}: {factor_php!r}")

    if isinstance(base_to_si_factor, Fraction):
        php_frac, _ = recover_rational_or_float(factor_php)
        if php_frac is not None and php_frac != 0:
            f_si_frac = base_to_si_factor / php_frac
            factor_str = format_fraction(f_si_frac)
        else:
            f_si_val = float(base_to_si_factor) / factor_php
            _, factor_str = recover_rational_or_float(f_si_val)
    else:
        # Exact 1.0 when factor_php matches base_to_si_factor (e.g. radian -> rad, cubic_meter -> m³)
        if abs(factor_php - float(base_to_si_factor)) <= 1e-12 * max(1.0, abs(factor_php)):
            factor_str = "1"
        else:
            f_si_val = float(base_to_si_factor) / factor_php
            _, factor_str = recover_rational_or_float(f_si_val)

    if cat_key == "temperature":
        # e.g. triple_point_of_water (factor=1, no closure -> treated as °C -> +273.15 K)
        offset_str = format_fraction(base_to_si_offset)
        return "affine", factor_str, offset_str

    return "linear", factor_str, "0"


def build_calc_schema(calc: dict[str, Any]) -> tuple[str, str]:
    variables = calc.get("variables") or {}
    if not isinstance(variables, dict) or not variables:
        schema = {
            "type": "object",
            "properties": {"input": {"type": "number"}},
            "required": ["input"],
        }
        return json.dumps(schema, separators=(",", ":")), "{}"

    props: dict[str, dict[str, str]] = {}
    for var_key, var_desc in variables.items():
        clean_k = re.sub(r"[^a-zA-Z0-9_]+", "_", str(var_key)).strip("_").lower()
        if not clean_k:
            clean_k = "param"
        props[clean_k] = {"type": "string", "description": str(var_desc)}

    schema = {"type": "object", "properties": props}
    return json.dumps(schema, separators=(",", ":"), ensure_ascii=False), "{}"


def build_bridge_schema(cfg: dict[str, Any]) -> tuple[str, str]:
    preset_keys = list((cfg.get("presets") or {}).keys())
    default_preset = cfg.get("default_preset_key") or (preset_keys[0] if preset_keys else "custom")
    props: dict[str, Any] = {
        "value": {
            "type": "number",
            "description": f"{cfg['input_var_name']} ({cfg['input_base_unit']}).",
            "examples": [10, 100],
        },
        "input_unit": {"type": "string", "description": f"Optional input unit in {cfg['category_slug']} (defaults to {cfg['input_base_unit']})."},
        "preset": {
            "type": "string",
            "enum": preset_keys,
            "default": default_preset,
            "description": f"Engineering preset in {cfg['preset_unit'] or 'SI'} (select 'custom' and supply custom_value to override).",
        },
        "custom_value": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": f"Required positive value ({cfg['preset_unit'] or 'SI'}) when preset='custom'.",
            "examples": [1.0, 0.05],
        },
    }
    if cfg.get("allow_reverse"):
        props["direction"] = {
            "type": "string",
            "enum": ["forward", "reverse"],
            "default": "forward",
            "description": "Calculation direction ('forward' or 'reverse').",
        }
    schema: dict[str, Any] = {"type": "object", "properties": props, "required": ["value"]}
    if "custom" in preset_keys:
        schema["if"] = {"properties": {"preset": {"const": "custom"}}}
        schema["then"] = {"required": ["custom_value"]}
    example = {"value": 10, "preset": default_preset}
    return (
        json.dumps(schema, separators=(",", ":"), ensure_ascii=False),
        json.dumps(example, separators=(",", ":"), ensure_ascii=False),
    )


def trim_bridge_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Keep all execution/schema fields while stripping verbose HTML-only fields."""
    trimmed = {
        k: v
        for k, v in cfg.items()
        if k not in ("faqs", "subtitle_pills", "target_hub_title")
    }
    if isinstance(trimmed.get("presets"), dict):
        trimmed["presets"] = {
            pk: {k2: v2 for k2, v2 in pv.items() if k2 != "sublabel"}
            for pk, pv in trimmed["presets"].items()
        }
    return trimmed


def create_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA page_size = 4096")
    conn.executescript(
        """
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE categories (
            slug TEXT PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            discipline_group TEXT NOT NULL,
            kind TEXT NOT NULL,
            base_unit_key TEXT,
            coherent_si_unit TEXT,
            isq_dimension TEXT,
            governing_law TEXT,
            iso_standard TEXT,
            description TEXT,
            all_pairs_active INTEGER NOT NULL DEFAULT 1,
            unit_count INTEGER NOT NULL DEFAULT 0,
            active_pair_count INTEGER NOT NULL DEFAULT 0,
            tool_count INTEGER NOT NULL DEFAULT 0,
            bridge_id TEXT
        );

        CREATE TABLE units (
            category_slug TEXT NOT NULL REFERENCES categories(slug),
            unit_key TEXT NOT NULL,
            slug TEXT NOT NULL,
            name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            factor_to_si TEXT NOT NULL,
            offset_to_si TEXT NOT NULL DEFAULT '0',
            conversion_type TEXT NOT NULL,
            aliases TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (category_slug, unit_key)
        );

        CREATE TABLE unit_aliases (
            alias TEXT NOT NULL,
            is_case_sensitive INTEGER NOT NULL DEFAULT 0,
            category_slug TEXT NOT NULL,
            unit_key TEXT NOT NULL,
            PRIMARY KEY (alias, is_case_sensitive, category_slug, unit_key)
        ) WITHOUT ROWID;

        CREATE TABLE inactive_pairs (
            category_slug TEXT NOT NULL,
            from_key TEXT NOT NULL,
            to_key TEXT NOT NULL,
            PRIMARY KEY (category_slug, from_key, to_key)
        ) WITHOUT ROWID;

        CREATE TABLE tools (
            tool_id TEXT PRIMARY KEY,
            slug TEXT NOT NULL,
            name TEXT NOT NULL,
            category_slug TEXT NOT NULL REFERENCES categories(slug),
            sub_category TEXT,
            tool_type TEXT NOT NULL,
            short_desc TEXT NOT NULL,
            formula TEXT,
            iso_standard TEXT,
            canonical_url TEXT NOT NULL,
            engine_module TEXT NOT NULL,
            engine_func TEXT NOT NULL,
            input_schema_json TEXT NOT NULL,
            example_json TEXT NOT NULL,
            requires_extra TEXT,
            requires_network INTEGER NOT NULL DEFAULT 0,
            search_tier INTEGER NOT NULL DEFAULT 3,
            keywords TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE bridges (
            bridge_id TEXT PRIMARY KEY,
            category_slug TEXT NOT NULL,
            config_json TEXT NOT NULL
        );

        CREATE VIRTUAL TABLE units_fts USING fts5(
            category_slug, unit_key, name, symbol, aliases,
            content='units',
            detail=column,
            tokenize = 'porter unicode61'
        );

        CREATE VIRTUAL TABLE tools_fts USING fts5(
            tool_id, category_slug, tool_type, name, short_desc, keywords,
            content='tools',
            detail=column,
            tokenize = 'porter unicode61'
        );

        CREATE VIRTUAL TABLE categories_fts USING fts5(
            slug, discipline_group, name, isq_dimension, governing_law, description,
            content='categories',
            detail=column,
            tokenize = 'porter unicode61'
        );
        """
    )


def export_catalog(toolbox24_dir: Path, out_path: Path, php_exe: str) -> None:
    proc = subprocess.run(
        [php_exe, "--", str(toolbox24_dir)],
        input=PHP_EXTRACTOR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"PHP extraction failed ({proc.returncode}):\n{proc.stderr}")

    raw = json.loads(proc.stdout)
    groups: dict[str, Any] = raw["groups"]
    php_categories: dict[str, Any] = raw["categories"]
    dim_meta: dict[str, Any] = raw["dim_meta"]
    unit_files: dict[str, Any] = raw["unit_files"]
    color_units: dict[str, str] = raw["color_units"]
    bridges: dict[str, Any] = raw["bridges"]
    calculators: dict[str, Any] = raw["calculators"]
    fallback_tools: dict[str, Any] = raw["fallback_tools"]
    mysql_synced: bool = bool(raw["mysql_synced"])
    enabled_pairs_by_cat: dict[str, list[str]] = raw["enabled_pairs_by_cat"] or {}
    mysql_tools: list[dict[str, Any]] = raw["mysql_tools"] or []

    # Map category_slug -> bridge config
    bridge_by_cat: dict[str, dict[str, Any]] = {}
    for cfg in bridges.values():
        bridge_by_cat[cfg["category_slug"]] = cfg

    # Gate 5: Exactly 78 active category-coupled bridges (radiation_dose_accumulation excluded)
    assert len(bridges) == 78, f"Expected 78 active bridges, got {len(bridges)}"
    assert "radiation_dose_accumulation" not in bridges

    # Build reverse map from category_key (e.g. 'checker_tools') to category_slug ('checker')
    cat_key_to_slug: dict[str, str] = {}
    for slug, cinfo in php_categories.items():
        if "category_key" in cinfo:
            cat_key_to_slug[cinfo["category_key"]] = slug

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".sqlite.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = sqlite3.connect(str(tmp_path))
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.execute("PRAGMA synchronous = OFF")
    create_schema(conn)

    total_units = 0
    total_active_pairs = 0
    mysql_enabled_pairs = sum(len(v) for v in enabled_pairs_by_cat.values())
    total_inactive_pairs = 0
    total_tools = 0

    # Prepare tool lists per category for tool_count calculation
    utility_tools_rows: list[tuple[Any, ...]] = []
    seen_non_calc_slugs: set[str] = set()

    if mysql_synced and mysql_tools:
        for row in mysql_tools:
            c_slug = row["category_slug"]
            t_slug = row["tool_slug"]
            if c_slug == "calculators":
                continue
            seen_non_calc_slugs.add(t_slug)
            name = (row.get("h1_title") or "").strip()
            if not name:
                meta_t = (row.get("meta_title") or "").split("|")[0].strip()
                name = meta_t or t_slug.replace("-", " ").title()
            short_desc = (row.get("meta_description") or "").strip()
            if not short_desc:
                short_desc = fallback_tools.get(t_slug, {}).get("short_desc") or f"Online {name}"
            engine_mod = UTILITY_CATEGORY_MODULES.get(c_slug, "toolbox24_mcp.engines.utilities.developer")
            engine_fn = t_slug.replace("-", "_")
            req_extra = "media" if (c_slug == "image" or (c_slug == "misc" and t_slug != "color-picker")) else None
            req_net = 1 if (
                (c_slug == "checker" and t_slug not in LOCAL_ONLY_CHECKERS)
                or t_slug in NETWORK_MISC_TOOLS
            ) else 0
            tier = int(row.get("search_volume_tier") or 3)
            utility_tools_rows.append(
                (
                    t_slug,
                    t_slug,
                    name,
                    c_slug,
                    row.get("type") or "standalone",
                    "utility",
                    short_desc,
                    None,
                    None,
                    f"https://www.toolbox24.org/{t_slug}",
                    engine_mod,
                    engine_fn,
                    '{"type":"object","properties":{"input":{"type":"string"}},"required":["input"]}',
                    "{}",
                    req_extra,
                    req_net,
                    tier,
                )
            )
    else:
        for t_slug, info in sorted(fallback_tools.items()):
            c_slug = cat_key_to_slug.get(info["category_key"], "misc")
            engine_mod = UTILITY_CATEGORY_MODULES.get(c_slug, "toolbox24_mcp.engines.utilities.developer")
            req_extra = "media" if (c_slug == "image" or (c_slug == "misc" and t_slug != "color-picker")) else None
            req_net = 1 if (
                (c_slug == "checker" and t_slug not in LOCAL_ONLY_CHECKERS)
                or t_slug in NETWORK_MISC_TOOLS
            ) else 0
            utility_tools_rows.append(
                (
                    t_slug,
                    t_slug,
                    info["name"],
                    c_slug,
                    "standalone",
                    "utility",
                    info["short_desc"],
                    None,
                    None,
                    f"https://www.toolbox24.org/{t_slug}",
                    engine_mod,
                    t_slug.replace("-", "_"),
                    '{"type":"object","properties":{"input":{"type":"string"}},"required":["input"]}',
                    "{}",
                    req_extra,
                    req_net,
                    3,
                )
            )

    calc_tools_rows: list[tuple[Any, ...]] = []
    for calc_key, calc in calculators.items():
        c_slug = calc["slug"]
        sub_cat = calc.get("category", "core_math")
        engine_mod = CALCULATOR_SUBCATEGORY_MODULES.get(
            sub_cat, "toolbox24_mcp.engines.calculators.core_math"
        )
        schema_json, example_json = build_calc_schema(calc)
        short_desc = (calc.get("seo_description") or calc.get("description") or calc["name"]).strip()
        iso_std = "ISO 80000" if "ISO 80000" in short_desc else None
        calc_tools_rows.append(
            (
                c_slug,
                c_slug,
                calc["name"],
                "calculators",
                sub_cat,
                "calculator",
                short_desc,
                calc.get("formula"),
                iso_std,
                f"https://www.toolbox24.org/{c_slug}",
                engine_mod,
                calc_key,
                schema_json,
                example_json,
                None,
                0,
                2,
                calc.get("keywords") or "",
            )
        )

    tool_count_by_cat: dict[str, int] = {}
    for row in utility_tools_rows:
        tool_count_by_cat[row[3]] = tool_count_by_cat.get(row[3], 0) + 1
    tool_count_by_cat["calculators"] = len(calc_tools_rows)

    # 1. Insert categories, units, unit_aliases, inactive_pairs
    for cat_slug, cat_meta in php_categories.items():
        cat_key = cat_slug.replace("-", "_")
        group_key = cat_meta.get("super_group", "computing_information")
        group_info = groups.get(group_key, {})

        is_unit_def = cat_key in unit_files
        is_color = cat_key == "color"
        is_converter = is_unit_def or is_color

        if is_converter:
            kind = "converter"
        elif cat_key == "calculators":
            kind = "calculator"
        else:
            kind = "utility"

        dmeta = dict(dim_meta.get(cat_key) or FALLBACK_DIM_META.get(cat_key) or {})
        if cat_key == "surface_current_density":
            dmeta["si_base"] = "ampere per square meter (A/m²)"

        isq_dim = dmeta.get("vector")
        gov_law = dmeta.get("law")
        iso_std = dmeta.get("standard") or group_info.get("iso_standard")
        desc = dmeta.get("quantity") or group_info.get("description") or cat_meta.get("title")

        bridge_cfg = bridge_by_cat.get(cat_slug)
        bridge_id = bridge_cfg["engine_id"] if bridge_cfg else None
        if bridge_cfg:
            tool_count_by_cat[cat_slug] = tool_count_by_cat.get(cat_slug, 0) + 1

        if is_color:
            base_unit_key = "hex"
            coherent_si_unit = "hex"
            unit_defs_map: dict[str, dict[str, Any]] = {
                k: {"name": k.upper(), "symbol": k, "factor": 1.0, "has_closure": False, "probe": None}
                for k in color_units
            }
        elif is_unit_def:
            u_bundle = unit_files[cat_key]
            base_unit_key = u_bundle["base_unit"]
            unit_defs_map = dict(u_bundle["units"])
            # Gate 2: Exclude newton_meter from energy
            if cat_key == "energy" and "newton_meter" in unit_defs_map:
                del unit_defs_map["newton_meter"]

            if cat_key in COHERENT_SI_OVERRIDES:
                coherent_si_unit = COHERENT_SI_OVERRIDES[cat_key]["si_unit"]
            else:
                coherent_si_unit = extract_si_symbol(dmeta.get("si_base") or base_unit_key)
        else:
            base_unit_key = None
            coherent_si_unit = None
            unit_defs_map = {}

        # Determine base_to_si normalization for converter categories
        base_to_si_factor: float | Fraction = Fraction(1)
        base_to_si_offset = Fraction(0)
        if cat_key in COHERENT_SI_OVERRIDES:
            ov = COHERENT_SI_OVERRIDES[cat_key]
            if "exact_base_to_si" in ov:
                base_to_si_factor = ov["exact_base_to_si"]
            elif "ref_unit_key" in ov:
                ref_u = unit_defs_map[ov["ref_unit_key"]]
                base_to_si_factor = float(ref_u["factor"])
            if "offset_c_to_k" in ov:
                base_to_si_offset = ov["offset_c_to_k"]

        # Process units
        unit_keys = list(unit_defs_map.keys())
        unit_count = len(unit_keys)
        total_units += unit_count

        # Complement table computation
        if is_converter:
            if mysql_synced:
                enabled_set = set(enabled_pairs_by_cat.get(cat_slug, []))
                missing_pairs: list[tuple[str, str, str]] = []
                for fk in unit_keys:
                    f_slug = fk.replace("_", "-")
                    for tk in unit_keys:
                        if fk == tk:
                            continue
                        t_slug = tk.replace("_", "-")
                        if f"{f_slug}-to-{t_slug}" not in enabled_set:
                            missing_pairs.append((cat_slug, fk, tk))
                all_pairs_active = 1 if not missing_pairs else 0
                active_pair_count = unit_count * max(0, unit_count - 1) - len(missing_pairs)
                if missing_pairs:
                    conn.executemany(
                        "INSERT INTO inactive_pairs (category_slug, from_key, to_key) VALUES (?, ?, ?)",
                        missing_pairs,
                    )
                    total_inactive_pairs += len(missing_pairs)
            else:
                all_pairs_active = 1
                active_pair_count = unit_count * max(0, unit_count - 1)
            total_active_pairs += active_pair_count
        else:
            all_pairs_active = 1
            active_pair_count = 0

        t_count = tool_count_by_cat.get(cat_slug, 0)
        cat_name = cat_meta.get("title") or cat_slug.replace("-", " ").title()

        conn.execute(
            """
            INSERT INTO categories (
                slug, key, name, discipline_group, kind, base_unit_key, coherent_si_unit,
                isq_dimension, governing_law, iso_standard, description,
                all_pairs_active, unit_count, active_pair_count, tool_count, bridge_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cat_slug,
                cat_key,
                cat_name,
                group_key,
                kind,
                base_unit_key,
                coherent_si_unit,
                isq_dim,
                gov_law,
                iso_std,
                desc,
                all_pairs_active,
                unit_count,
                active_pair_count,
                t_count,
                bridge_id,
            ),
        )

        # Insert units + aliases
        alias_rows_set: set[tuple[str, int, str, str]] = set()
        for u_key, u_info in unit_defs_map.items():
            u_slug = u_key.replace("_", "-")
            u_name = u_info["name"]
            u_sym = u_info["symbol"]

            if is_color:
                conv_type, f_str, o_str = "color", "1", "0"
            else:
                conv_type, f_str, o_str = probe_closure_and_normalize(
                    cat_key, u_key, u_info, base_to_si_factor, base_to_si_offset
                )

            # Gate 1: Reject zero or non-finite factor_to_si
            if "/" in f_str:
                num, den = f_str.split("/", 1)
                f_val = float(Fraction(int(num), int(den)))
            else:
                f_val = float(f_str)
            assert f_val != 0.0 and math.isfinite(f_val), (
                f"Invalid factor_to_si for {cat_slug}.{u_key}: {f_str!r}"
            )

            extra_aliases: set[str] = set()
            for a_tok, a_target in CONVERTER_ENGINE_ALIASES.items():
                if a_target == u_key:
                    extra_aliases.add(a_tok.lower())
                    extra_aliases.add(a_tok.replace("_", "-").lower())
                    extra_aliases.add(a_tok.replace("_", " ").lower())

            space_name = u_key.replace("_", " ").lower()
            if space_name != u_name.lower():
                extra_aliases.add(space_name)
            extra_aliases.discard("")

            norm_aliases: set[str] = {
                u_key.lower(),
                u_slug.lower(),
                u_name.lower(),
                u_sym.lower(),
                *extra_aliases,
            }
            norm_aliases.discard("")
            sorted_extra_aliases = sorted(extra_aliases)

            conn.execute(
                """
                INSERT INTO units (
                    category_slug, unit_key, slug, name, symbol,
                    factor_to_si, offset_to_si, conversion_type, aliases
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cat_slug,
                    u_key,
                    u_slug,
                    u_name,
                    u_sym,
                    f_str,
                    o_str,
                    conv_type,
                    json.dumps(sorted_extra_aliases, separators=(",", ":"), ensure_ascii=False),
                ),
            )

            # Case-sensitive symbol entry when symbol has case distinction
            sym_clean = u_sym.strip()
            if sym_clean and sym_clean != sym_clean.lower():
                alias_rows_set.add((sym_clean, 1, cat_slug, u_key))
            # Case-insensitive extra aliases (units table already indexes key/slug/name/symbol)
            for a in sorted_extra_aliases:
                alias_rows_set.add((a, 0, cat_slug, u_key))

        if alias_rows_set:
            conn.executemany(
                "INSERT INTO unit_aliases (alias, is_case_sensitive, category_slug, unit_key) VALUES (?, ?, ?, ?)",
                list(alias_rows_set),
            )

    # 2. Insert bridges & bridge tools
    for engine_id, cfg in sorted(bridges.items()):
        c_slug = cfg["category_slug"]
        cfg_json = json.dumps(trim_bridge_config(cfg), separators=(",", ":"), ensure_ascii=False)
        conn.execute(
            "INSERT INTO bridges (bridge_id, category_slug, config_json) VALUES (?, ?, ?)",
            (engine_id, c_slug, cfg_json),
        )

        b_tool_id = f"bridge:{engine_id}"
        b_schema, b_example = build_bridge_schema(cfg)
        dmeta = dim_meta.get(c_slug.replace("-", "_")) or FALLBACK_DIM_META.get(c_slug.replace("-", "_")) or {}
        iso_std = dmeta.get("standard")
        short_desc = cfg.get("description") or cfg.get("title")
        keywords = f"{cfg.get('badge', '')} {cfg.get('dimensional_transformation', '')} {c_slug}".strip()

        conn.execute(
            """
            INSERT INTO tools (
                tool_id, slug, name, category_slug, sub_category, tool_type,
                short_desc, formula, iso_standard, canonical_url,
                engine_module, engine_func, input_schema_json, example_json,
                requires_extra, requires_network, search_tier, keywords
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                b_tool_id,
                c_slug,
                cfg["title"],
                c_slug,
                php_categories.get(c_slug, {}).get("super_group"),
                "bridge",
                short_desc,
                cfg.get("governing_law_forward"),
                iso_std,
                f"https://www.toolbox24.org/{c_slug}",
                "toolbox24_mcp.engines.bridge",
                "execute_bridge",
                b_schema,
                b_example,
                None,
                0,
                1,
                keywords,
            ),
        )
        total_tools += 1

    # 3. Insert calculators
    for row in calc_tools_rows:
        conn.execute(
            """
            INSERT INTO tools (
                tool_id, slug, name, category_slug, sub_category, tool_type,
                short_desc, formula, iso_standard, canonical_url,
                engine_module, engine_func, input_schema_json, example_json,
                requires_extra, requires_network, search_tier, keywords
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
        total_tools += 1

    # 4. Insert utilities (standalone / generator / checker / image / misc / text / encoding / developer)
    for row in utility_tools_rows:
        conn.execute(
            """
            INSERT INTO tools (
                tool_id, slug, name, category_slug, sub_category, tool_type,
                short_desc, formula, iso_standard, canonical_url,
                engine_module, engine_func, input_schema_json, example_json,
                requires_extra, requires_network, search_tier, keywords
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*row, row[1].replace("-", " ")),
        )
        total_tools += 1

    # 5. Insert meta
    meta_entries = {
        "schema_version": "0.2.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "mysql_synced": "1" if mysql_synced else "0",
        "total_categories": str(len(php_categories)),
        "total_units": str(total_units),
        "total_active_pairs": str(total_active_pairs),
        "mysql_enabled_pairs": str(mysql_enabled_pairs),
        "total_inactive_pairs": str(total_inactive_pairs),
        "total_bridges": str(len(bridges)),
        "total_tools": str(total_tools),
    }
    conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", list(meta_entries.items()))

    # Apply shared v0.4.0 post-processing (gauge units, aliases, dataset tools, expression indexes, SHA-256)
    from catalog_postprocess import apply_catalog_postprocess

    post_meta = apply_catalog_postprocess(conn)

    # Build-Time Integrity Gates
    # Gate 2: newton_meter excluded from energy
    nm_row = conn.execute(
        "SELECT 1 FROM units WHERE category_slug='energy' AND unit_key='newton_meter'"
    ).fetchone()
    assert nm_row is None, "Integrity Gate failed: newton_meter found in energy"

    # Gate 3: 3-point probe classification checks
    rec_freq = conn.execute(
        "SELECT COUNT(*) FROM units WHERE category_slug='frequency' AND conversion_type='reciprocal'"
    ).fetchone()[0]
    assert rec_freq == 31, f"Expected 31 reciprocal wavelength units in frequency, got {rec_freq}"

    rec_fuel = conn.execute(
        "SELECT COUNT(*) FROM units WHERE category_slug='fuel-economy' AND conversion_type='reciprocal'"
    ).fetchone()[0]
    assert rec_fuel == 6, f"Expected 6 reciprocal units in fuel-economy, got {rec_fuel}"

    lin_fuel = conn.execute(
        "SELECT COUNT(*) FROM units WHERE category_slug='fuel-economy' AND conversion_type='linear'"
    ).fetchone()[0]
    assert lin_fuel == 5, f"Expected 5 linear units in fuel-economy, got {lin_fuel}"

    rad_cnt = conn.execute(
        "SELECT COUNT(*) FROM units WHERE category_slug='numbers' AND conversion_type='radix'"
    ).fetchone()[0]
    assert rad_cnt == 39, f"Expected 39 radix units in numbers, got {rad_cnt}"

    col_cnt = conn.execute(
        "SELECT COUNT(*) FROM units WHERE category_slug='color' AND conversion_type='color'"
    ).fetchone()[0]
    assert col_cnt == 7, f"Expected 7 color units in color, got {col_cnt}"

    # Verify exact temperature rational recovery normalized to Kelvin
    temp_rows = {
        r[0]: (r[1], r[2], r[3])
        for r in conn.execute(
            "SELECT unit_key, factor_to_si, offset_to_si, conversion_type FROM units WHERE category_slug='temperature'"
        ).fetchall()
    }
    expected_temp = {
        "celsius": ("1", "273.15", "affine"),
        "kelvin": ("1", "0", "affine"),
        "fahrenheit": ("5/9", "459.67", "affine"),
        "rankine": ("5/9", "0", "affine"),
        "delisle": ("-2/3", "-559.725", "affine"),
        "newton": ("100/33", "90.1395", "affine"),
        "reaumur": ("1.25", "218.52", "affine"),
        "romer": ("40/21", "135.90375", "affine"),
        "triple_point_of_water": ("1", "273.15", "affine"),
    }
    assert temp_rows == expected_temp, f"Temperature mismatch: {temp_rows!r}"

    # Gate 4: Fallback dimensional metadata + surface_current_density fix
    scd = conn.execute(
        "SELECT coherent_si_unit FROM categories WHERE slug='surface-current-density'"
    ).fetchone()[0]
    assert scd == "A/m²", f"Expected A/m² for surface-current-density, got {scd!r}"

    for fb_slug, exp_si in (
        ("moisture-vapor-permeance", "kg/(Pa·s·m²)"),
        ("radiation-dose-rate", "Gy/s"),
        ("color", "hex"),
    ):
        row = conn.execute(
            "SELECT coherent_si_unit, isq_dimension FROM categories WHERE slug=?", (fb_slug,)
        ).fetchone()
        assert row and row[0] == exp_si and row[1], f"Fallback metadata check failed for {fb_slug}: {row}"

    # Gate 6: VACUUM + Size Gate (< 1.5 MB)
    conn.commit()
    conn.execute("VACUUM")
    conn.close()

    size_bytes = tmp_path.stat().st_size
    assert size_bytes < MAX_CATALOG_BYTES, (
        f"catalog.sqlite ({size_bytes} bytes) exceeds 1.5 MB ({MAX_CATALOG_BYTES} bytes)"
    )

    try:
        tmp_path.replace(out_path)
    except PermissionError:
        shutil.copyfile(tmp_path, out_path)
        tmp_path.unlink(missing_ok=True)
    print(
        f"Exported {len(php_categories)} categories, {post_meta['total_units']} units, "
        f"{total_active_pairs} active pairs (MySQL raw: {mysql_enabled_pairs}, "
        f"inactive_pairs: {total_inactive_pairs}), {len(bridges)} bridges, "
        f"{post_meta['total_tools']} tools to {out_path} ({size_bytes:,} bytes, "
        f"sha256={post_meta['catalog_sha256'][:12]}..., mysql_synced={mysql_synced})."
    )


def patch_existing_sqlite(db_path: Path) -> None:
    """Apply shared v0.4.0 post-processing directly to an existing catalog.sqlite."""
    from catalog_postprocess import apply_catalog_postprocess

    if not db_path.is_file():
        raise FileNotFoundError(f"Catalog database not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        meta = apply_catalog_postprocess(conn)
        conn.execute("VACUUM")
    finally:
        conn.close()
    size_bytes = db_path.stat().st_size
    assert size_bytes <= MAX_CATALOG_BYTES, (
        f"catalog.sqlite ({size_bytes} bytes) exceeds 1.5 MB ({MAX_CATALOG_BYTES} bytes)"
    )
    print(
        f"Patched {db_path}: schema={meta['schema_version']}, "
        f"units={meta['total_units']}, tools={meta['total_tools']}, "
        f"sha256={meta['catalog_sha256']} ({size_bytes:,} bytes)."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Export ToolBox24 catalog to SQLite FTS5.")
    parser.add_argument(
        "--toolbox24-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "toolbox24",
        help="Path to sibling toolbox24 PHP/MySQL directory",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "src" / "toolbox24_mcp" / "index" / "catalog.sqlite",
        help="Output SQLite file path",
    )
    parser.add_argument("--php", type=str, default=None, help="Path to php CLI executable")
    parser.add_argument(
        "--patch-sqlite",
        action="store_true",
        help="Patch an existing catalog.sqlite in-place with v0.4.0 aliases, indexes, dataset tools & SHA-256",
    )
    args = parser.parse_args()

    if args.patch_sqlite:
        patch_existing_sqlite(args.out.resolve())
        return 0

    php_exe = find_php_executable(args.php)
    export_catalog(args.toolbox24_dir.resolve(), args.out.resolve(), php_exe)
    return 0


if __name__ == "__main__":
    sys.exit(main())

<?php
/**
 * Export ToolBox24 PHP unit registries to JSON for the Python MCP server.
 *
 * Usage:
 *   php scripts/export_units.php <path-to-toolbox24> <output-json-path>
 */

if ($argc < 3) {
    fwrite(STDERR, "Usage: php export_units.php <toolbox24_dir> <output_json>\n");
    exit(1);
}

$tb_dir = rtrim($argv[1], "/\\");
$out_path = $argv[2];

define('ALTUMCODE', 66);
define('APP_PATH', $tb_dir . DIRECTORY_SEPARATOR . 'app' . DIRECTORY_SEPARATOR);

$categories = require APP_PATH . 'includes/tools_categories.php';
$dim_meta   = require APP_PATH . 'includes/category_dimensional_metadata.php';

// Non-physical categories excluded from ISO 80000 physical metrology v0.1.0
$excluded = [
    'currency',
    'color',
    'numbers',
    'prefix',
    'typography',
    'digital_image_resolution',
    'data',
    'data_transfer',
];

// Explicit affine temperature definitions relative to Kelvin: K = (val + offset) * factor
$temperature_units = [
    'kelvin'     => ['name' => 'Kelvin',             'symbol' => 'K',   'factor' => '1',      'offset' => '0',         'aliases' => ['k', 'kelvin', 'kelvins']],
    'celsius'    => ['name' => 'Degree Celsius',     'symbol' => '°C',  'factor' => '1',      'offset' => '273.15',    'aliases' => ['c', 'degc', '°c', 'celsius', 'centigrade']],
    'fahrenheit' => ['name' => 'Degree Fahrenheit',  'symbol' => '°F',  'factor' => '5/9',    'offset' => '459.67',    'aliases' => ['f', 'degf', '°f', 'fahrenheit']],
    'rankine'    => ['name' => 'Degree Rankine',     'symbol' => '°R',  'factor' => '5/9',    'offset' => '0',         'aliases' => ['r', 'degr', '°r', 'rankine']],
    'reaumur'    => ['name' => 'Degree Réaumur',     'symbol' => '°Ré', 'factor' => '5/4',    'offset' => '218.52',    'aliases' => ['re', '°re', '°ré', 'reaumur', 'réaumur']],
    'newton'     => ['name' => 'Degree Newton',      'symbol' => '°N',  'factor' => '100/33', 'offset' => '90.1395',   'aliases' => ['°n', 'degn', 'newton_temp']],
    'delisle'    => ['name' => 'Degree Delisle',     'symbol' => '°De', 'factor' => '-2/3',   'offset' => '-559.725',  'aliases' => ['de', '°de', 'delisle']],
    'romer'      => ['name' => 'Degree Rømer',       'symbol' => '°Rø', 'factor' => '40/21',  'offset' => '135.90375', 'aliases' => ['ro', '°ro', '°rø', 'romer', 'rømer']],
];

function format_exact_float(float $val): string {
    // Format with 17 significant digits to preserve full IEEE 754 double precision
    $s = sprintf('%.17G', $val);
    return $s;
}

function extract_si_symbol(string $si_base): string {
    if (preg_match('/\(([^)]+)\)\s*$/', $si_base, $m)) {
        return $m[1];
    }
    return $si_base;
}

$exported = [];
$total_units = 0;

// Discover all unit_definitions/*.php files plus temperature
$def_files = glob(APP_PATH . 'includes/unit_definitions/*.php');
$all_keys = ['temperature'];
foreach ($def_files as $f) {
    $all_keys[] = basename($f, '.php');
}
$all_keys = array_values(array_unique($all_keys));
sort($all_keys);

foreach ($all_keys as $cat_key) {
    if (in_array($cat_key, $excluded, true)) {
        continue;
    }

    $cat_info = $categories[$cat_key] ?? [];
    $slug = $cat_info['slug'] ?? str_replace('_', '-', $cat_key);
    $meta = $dim_meta[$cat_key] ?? $dim_meta[str_replace('-', '_', $slug)] ?? null;
    if (!$meta || empty($meta['vector'])) {
        continue;
    }

    // Special handling for affine temperature
    if ($cat_key === 'temperature') {
        $exported['temperature'] = [
            'quantity'         => 'temperature',
            'title'            => $meta['quantity'] ?? 'Thermodynamic Temperature',
            'iso_80000'        => $meta['standard'] ?? 'ISO 80000-5',
            'dimension_vector' => $meta['vector'],
            'coherent_si_unit' => 'K',
            'base_unit'        => 'kelvin',
            'canonical_slug'   => 'converters/' . $slug,
            'affine'           => true,
            'units'            => $temperature_units,
        ];
        $total_units += count($temperature_units);
        continue;
    }

    // Load unit_definitions (preferred for names/symbols) and legacy _converter_units.php (preferred for exact to-SI multipliers)
    $def_file = APP_PATH . 'includes/unit_definitions/' . $cat_key . '.php';
    $legacy_file = APP_PATH . 'includes/tools/' . $cat_key . '_converter_units.php';

    $def_data = file_exists($def_file) ? require $def_file : null;
    $legacy_data = file_exists($legacy_file) ? require $legacy_file : null;

    if (!is_array($def_data) || empty($def_data['units'])) {
        continue;
    }

    $units_out = [];
    foreach ($def_data['units'] as $u_key => $u_info) {
        // Integrity Gate: never mix torque (newton_meter) into energy
        if ($cat_key === 'energy' && $u_key === 'newton_meter') {
            continue;
        }

        // Determine exact to-SI factor (1 unit = factor * coherent_si_unit)
        $to_si = null;
        if (is_array($legacy_data) && isset($legacy_data[$u_key]) && is_numeric($legacy_data[$u_key])) {
            $to_si = (float) $legacy_data[$u_key];
        } elseif (isset($u_info['factor']) && is_numeric($u_info['factor']) && (float) $u_info['factor'] != 0.0) {
            $to_si = 1.0 / (float) $u_info['factor'];
        }

        if ($to_si === null || $to_si == 0.0 || !is_finite($to_si)) {
            fwrite(STDERR, "INTEGRITY ERROR: Zero or invalid factor for {$cat_key}.{$u_key}\n");
            exit(2);
        }

        $name = trim((string) ($u_info['name'] ?? ucwords(str_replace('_', ' ', $u_key))));
        $symbol = trim((string) ($u_info['symbol'] ?? $u_key));

        $aliases = array_values(array_unique(array_filter([
            strtolower($u_key),
            strtolower(str_replace('_', ' ', $u_key)),
            strtolower(str_replace('_', '-', $u_key)),
            strtolower($name),
            strtolower($symbol),
        ])));

        $units_out[$u_key] = [
            'name'    => $name,
            'symbol'  => $symbol,
            'factor'  => format_exact_float($to_si),
            'offset'  => '0',
            'aliases' => $aliases,
        ];
    }

    if (empty($units_out)) {
        continue;
    }

    $si_unit = extract_si_symbol($meta['si_base'] ?? ($def_data['base_unit'] ?? ''));

    $exported[$cat_key] = [
        'quantity'         => $cat_key,
        'title'            => $meta['quantity'] ?? ($cat_info['title'] ?? ucwords(str_replace('_', ' ', $cat_key))),
        'iso_80000'        => $meta['standard'] ?? 'ISO 80000',
        'dimension_vector' => $meta['vector'],
        'coherent_si_unit' => $si_unit,
        'base_unit'        => $def_data['base_unit'] ?? array_key_first($units_out),
        'canonical_slug'   => 'converters/' . $slug,
        'affine'           => false,
        'units'            => $units_out,
    ];
    $total_units += count($units_out);
}

ksort($exported);

$dir = dirname($out_path);
if (!is_dir($dir)) {
    mkdir($dir, 0777, true);
}

$json = json_encode($exported, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
file_put_contents($out_path, $json . "\n");

echo "Exported " . count($exported) . " physical quantities and {$total_units} units to {$out_path}\n";

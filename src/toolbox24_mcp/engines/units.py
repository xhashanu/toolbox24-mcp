"""Pure-Python exact unit conversion engine backed by SQLite catalog metadata.

Supports all 5 conversion types:
- ``linear``: ``si = val * factor_to_si``
- ``affine``: ``si = (val + offset_to_si) * factor_to_si``
- ``reciprocal``: ``si = k / val`` (including mixed linear <-> reciprocal conversions)
- ``radix``: arbitrary base 2..36 integer + fractional conversion (``numbers``)
- ``color``: ``hex``, ``hexa``, ``rgb``, ``rgba``, ``hsl``, ``hsla``, ``hsv``, ``cmyk``
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Set as AbstractSet
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, getcontext
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.errors import (
    raise_dimensional_mismatch_error,
    raise_unknown_unit_error,
)

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

# High-precision decimal context for exact formatting
getcontext().prec = 60

MAX_NUMERIC_STR_LEN = 64
MAX_ABS_EXPONENT = 300
MAX_BATCH_ITEMS = 100
_EXP_RE = re.compile(r"[eE]([+-]?\d+)")

_RADIX_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_CURRENCY_CACHE_TTL_SECONDS = 86_400

# Deterministic tie-breakers for known physical/interval duals
_PAIR_TIE_BREAKERS: dict[frozenset[str], str] = {
    frozenset({"temperature", "temperature-interval"}): "temperature",
    frozenset({"frequency", "velocity-angular"}): "frequency",
    frozenset({"length", "typography"}): "length",
    frozenset({"volume", "volume-dry"}): "volume",
}

# CSS / Iris named colors: name -> (hex_no_hash, rgb_csv, hsl_csv, hsv_csv)
_DEFINED_COLORS: dict[str, tuple[str, str, str, str]] = {
    "aliceblue": ("f0f8ff", "240,248,255", "208,100,97", "208,6,100"),
    "antiquewhite": ("faebd7", "250,235,215", "34,78,91", "34,14,98"),
    "aqua": ("00ffff", "0,255,255", "180,100,50", "180,100,100"),
    "aquamarine": ("7fffd4", "127,255,212", "160,100,75", "160,50,100"),
    "azure": ("f0ffff", "240,255,255", "180,100,97", "180,6,100"),
    "beige": ("f5f5dc", "245,245,220", "60,56,91", "60,10,96"),
    "bisque": ("ffe4c4", "255,228,196", "33,100,88", "33,23,100"),
    "black": ("000000", "0,0,0", "0,0,0", "0,0,0"),
    "blanchedalmond": ("ffebcd", "255,235,205", "36,100,90", "36,20,100"),
    "blue": ("0000ff", "0,0,255", "240,100,50", "240,100,100"),
    "blueviolet": ("8a2be2", "138,43,226", "271,76,53", "271,81,89"),
    "brown": ("a52a2a", "165,42,42", "0,59,41", "0,75,65"),
    "burlywood": ("deb887", "222,184,135", "34,57,70", "34,39,87"),
    "cadetblue": ("5f9ea0", "95,158,160", "182,25,50", "182,41,63"),
    "chartreuse": ("7fff00", "127,255,0", "90,100,50", "90,100,100"),
    "chocolate": ("d2691e", "210,105,30", "25,75,47", "25,86,82"),
    "coral": ("ff7f50", "255,127,80", "16,100,66", "16,69,100"),
    "cornflowerblue": ("6495ed", "100,149,237", "219,79,66", "219,58,93"),
    "cornsilk": ("fff8dc", "255,248,220", "48,100,93", "48,14,100"),
    "crimson": ("dc143c", "220,20,60", "348,83,47", "348,91,86"),
    "cyan": ("00ffff", "0,255,255", "180,100,50", "180,100,100"),
    "darkblue": ("00008b", "0,0,139", "240,100,27", "240,100,55"),
    "darkcyan": ("008b8b", "0,139,139", "180,100,27", "180,100,55"),
    "darkgoldenrod": ("b8860b", "184,134,11", "43,89,38", "43,94,72"),
    "darkgray": ("a9a9a9", "169,169,169", "0,0,66", "0,0,66"),
    "darkgreen": ("006400", "0,100,0", "120,100,20", "120,100,39"),
    "darkgrey": ("a9a9a9", "169,169,169", "0,0,66", "0,0,66"),
    "darkkhaki": ("bdb76b", "189,183,107", "56,38,58", "56,43,74"),
    "darkmagenta": ("8b008b", "139,0,139", "300,100,27", "300,100,55"),
    "darkolivegreen": ("556b2f", "85,107,47", "82,39,30", "82,56,42"),
    "darkorange": ("ff8c00", "255,140,0", "33,100,50", "33,100,100"),
    "darkorchid": ("9932cc", "153,50,204", "280,61,50", "280,75,80"),
    "darkred": ("8b0000", "139,0,0", "0,100,27", "0,100,55"),
    "darksalmon": ("e9967a", "233,150,122", "15,72,70", "15,48,91"),
    "darkseagreen": ("8fbc8f", "143,188,143", "120,25,65", "120,24,74"),
    "darkslateblue": ("483d8b", "72,61,139", "248,39,39", "248,56,55"),
    "darkslategray": ("2f4f4f", "47,79,79", "180,25,25", "180,41,31"),
    "darkslategrey": ("2f4f4f", "47,79,79", "180,25,25", "180,41,31"),
    "darkturquoise": ("00ced1", "0,206,209", "181,100,41", "181,100,82"),
    "darkviolet": ("9400d3", "148,0,211", "282,100,41", "282,100,83"),
    "deeppink": ("ff1493", "255,20,147", "328,100,54", "328,92,100"),
    "deepskyblue": ("00bfff", "0,191,255", "195,100,50", "195,100,100"),
    "dimgray": ("696969", "105,105,105", "0,0,41", "0,0,41"),
    "dimgrey": ("696969", "105,105,105", "0,0,41", "0,0,41"),
    "dodgerblue": ("1e90ff", "30,144,255", "210,100,56", "210,88,100"),
    "firebrick": ("b22222", "178,34,34", "0,68,42", "0,81,70"),
    "floralwhite": ("fffaf0", "255,250,240", "40,100,97", "40,6,100"),
    "forestgreen": ("228b22", "34,139,34", "120,61,34", "120,76,55"),
    "fuchsia": ("ff00ff", "255,0,255", "300,100,50", "300,100,100"),
    "gainsboro": ("dcdcdc", "220,220,220", "0,0,86", "0,0,86"),
    "ghostwhite": ("f8f8ff", "248,248,255", "240,100,99", "240,3,100"),
    "gold": ("ffd700", "255,215,0", "51,100,50", "51,100,100"),
    "goldenrod": ("daa520", "218,165,32", "43,74,49", "43,85,85"),
    "gray": ("808080", "128,128,128", "0,0,50", "0,0,50"),
    "green": ("008000", "0,128,0", "120,100,25", "120,100,50"),
    "greenyellow": ("adff2f", "173,255,47", "84,100,59", "84,82,100"),
    "grey": ("808080", "128,128,128", "0,0,50", "0,0,50"),
    "honeydew": ("f0fff0", "240,255,240", "120,100,97", "120,6,100"),
    "hotpink": ("ff69b4", "255,105,180", "330,100,71", "330,59,100"),
    "indianred": ("cd5c5c", "205,92,92", "0,53,58", "0,55,80"),
    "indigo": ("4b0082", "75,0,130", "275,100,25", "275,100,51"),
    "ivory": ("fffff0", "255,255,240", "60,100,97", "60,6,100"),
    "khaki": ("f0e68c", "240,230,140", "54,77,75", "54,42,94"),
    "lavender": ("e6e6fa", "230,230,250", "240,67,94", "240,8,98"),
    "lavenderblush": ("fff0f5", "255,240,245", "340,100,97", "340,6,100"),
    "lawngreen": ("7cfc00", "124,252,0", "90,100,49", "90,100,99"),
    "lemonchiffon": ("fffacd", "255,250,205", "54,100,90", "54,20,100"),
    "lightblue": ("add8e6", "173,216,230", "195,53,79", "195,25,90"),
    "lightcoral": ("f08080", "240,128,128", "0,79,72", "0,47,94"),
    "lightcyan": ("e0ffff", "224,255,255", "180,100,94", "180,12,100"),
    "lightgoldenrodyellow": ("fafad2", "250,250,210", "60,80,90", "60,16,98"),
    "lightgray": ("d3d3d3", "211,211,211", "0,0,83", "0,0,83"),
    "lightgreen": ("90ee90", "144,238,144", "120,73,75", "120,39,93"),
    "lightgrey": ("d3d3d3", "211,211,211", "0,0,83", "0,0,83"),
    "lightpink": ("ffb6c1", "255,182,193", "351,100,86", "351,29,100"),
    "lightsalmon": ("ffa07a", "255,160,122", "17,100,74", "17,52,100"),
    "lightseagreen": ("20b2aa", "32,178,170", "177,70,41", "177,82,70"),
    "lightskyblue": ("87cefa", "135,206,250", "203,92,75", "203,46,98"),
    "lightslategray": ("778899", "119,136,153", "210,14,53", "210,22,60"),
    "lightslategrey": ("778899", "119,136,153", "210,14,53", "210,22,60"),
    "lightsteelblue": ("b0c4de", "176,196,222", "214,41,78", "214,21,87"),
    "lightyellow": ("ffffe0", "255,255,224", "60,100,94", "60,12,100"),
    "lime": ("00ff00", "0,255,0", "120,100,50", "120,100,100"),
    "limegreen": ("32cd32", "50,205,50", "120,61,50", "120,76,80"),
    "linen": ("faf0e6", "250,240,230", "30,67,94", "30,8,98"),
    "magenta": ("ff00ff", "255,0,255", "300,100,50", "300,100,100"),
    "maroon": ("800000", "128,0,0", "0,100,25", "0,100,50"),
    "mediumaquamarine": ("66cdaa", "102,205,170", "160,51,60", "160,50,80"),
    "mediumblue": ("0000cd", "0,0,205", "240,100,40", "240,100,80"),
    "mediumorchid": ("ba55d3", "186,85,211", "288,59,58", "288,60,83"),
    "mediumpurple": ("9370db", "147,112,219", "260,60,65", "260,49,86"),
    "mediumseagreen": ("3cb371", "60,179,113", "147,50,47", "147,66,70"),
    "mediumslateblue": ("7b68ee", "123,104,238", "249,80,67", "249,56,93"),
    "mediumspringgreen": ("00fa9a", "0,250,154", "157,100,49", "157,100,98"),
    "mediumturquoise": ("48d1cc", "72,209,204", "178,60,55", "178,66,82"),
    "mediumvioletred": ("c71585", "199,21,133", "322,81,43", "322,89,78"),
    "midnightblue": ("191970", "25,25,112", "240,64,27", "240,78,44"),
    "mintcream": ("f5fffa", "245,255,250", "150,100,98", "150,4,100"),
    "mistyrose": ("ffe4e1", "255,228,225", "6,100,94", "6,12,100"),
    "moccasin": ("ffe4b5", "255,228,181", "38,100,85", "38,29,100"),
    "navajowhite": ("ffdead", "255,222,173", "36,100,84", "36,32,100"),
    "navy": ("000080", "0,0,128", "240,100,25", "240,100,50"),
    "oldlace": ("fdf5e6", "253,245,230", "39,85,95", "39,9,99"),
    "olive": ("808000", "128,128,0", "60,100,25", "60,100,50"),
    "olivedrab": ("6b8e23", "107,142,35", "80,60,35", "80,75,56"),
    "orange": ("ffa500", "255,165,0", "39,100,50", "39,100,100"),
    "orangered": ("ff4500", "255,69,0", "16,100,50", "16,100,100"),
    "orchid": ("da70d6", "218,112,214", "302,59,65", "302,49,85"),
    "palegoldenrod": ("eee8aa", "238,232,170", "55,67,80", "55,29,93"),
    "palegreen": ("98fb98", "152,251,152", "120,93,79", "120,39,98"),
    "paleturquoise": ("afeeee", "175,238,238", "180,65,81", "180,26,93"),
    "palevioletred": ("db7093", "219,112,147", "340,60,65", "340,49,86"),
    "papayawhip": ("ffefd5", "255,239,213", "37,100,92", "37,16,100"),
    "peachpuff": ("ffdab9", "255,218,185", "28,100,86", "28,27,100"),
    "peru": ("cd853f", "205,133,63", "30,59,53", "30,69,80"),
    "pink": ("ffc0cb", "255,192,203", "350,100,88", "350,25,100"),
    "plum": ("dda0dd", "221,160,221", "300,47,75", "300,28,87"),
    "powderblue": ("b0e0e6", "176,224,230", "187,52,80", "187,23,90"),
    "purple": ("800080", "128,0,128", "300,100,25", "300,100,50"),
    "rebeccapurple": ("663399", "102,51,153", "270,50,40", "270,67,60"),
    "red": ("ff0000", "255,0,0", "0,100,50", "0,100,100"),
    "rosybrown": ("bc8f8f", "188,143,143", "0,25,65", "0,24,74"),
    "royalblue": ("4169e1", "65,105,225", "225,73,57", "225,71,88"),
    "saddlebrown": ("8b4513", "139,69,19", "25,76,31", "25,86,55"),
    "salmon": ("fa8072", "250,128,114", "6,93,71", "6,54,98"),
    "sandybrown": ("f4a460", "244,164,96", "28,87,67", "28,61,96"),
    "seagreen": ("2e8b57", "46,139,87", "146,50,36", "146,67,55"),
    "seashell": ("fff5ee", "255,245,238", "25,100,97", "25,7,100"),
    "sienna": ("a0522d", "160,82,45", "19,56,40", "19,72,63"),
    "silver": ("c0c0c0", "192,192,192", "0,0,75", "0,0,75"),
    "skyblue": ("87ceeb", "135,206,235", "197,71,73", "197,43,92"),
    "slateblue": ("6a5acd", "106,90,205", "248,53,58", "248,56,80"),
    "slategray": ("708090", "112,128,144", "210,13,50", "210,22,56"),
    "slategrey": ("708090", "112,128,144", "210,13,50", "210,22,56"),
    "snow": ("fffafa", "255,250,250", "0,100,99", "0,2,100"),
    "springgreen": ("00ff7f", "0,255,127", "150,100,50", "150,100,100"),
    "steelblue": ("4682b4", "70,130,180", "207,44,49", "207,61,71"),
    "tan": ("d2b48c", "210,180,140", "34,44,69", "34,33,82"),
    "teal": ("008080", "0,128,128", "180,100,25", "180,100,50"),
    "thistle": ("d8bfd8", "216,191,216", "300,24,80", "300,12,85"),
    "tomato": ("ff6347", "255,99,71", "9,100,64", "9,72,100"),
    "turquoise": ("40e0d0", "64,224,208", "174,72,56", "174,71,88"),
    "violet": ("ee82ee", "238,130,238", "300,76,72", "300,45,93"),
    "wheat": ("f5deb3", "245,222,179", "39,77,83", "39,27,96"),
    "white": ("ffffff", "255,255,255", "0,0,100", "0,0,100"),
    "whitesmoke": ("f5f5f5", "245,245,245", "0,0,96", "0,0,96"),
    "yellow": ("ffff00", "255,255,0", "60,100,50", "60,100,100"),
    "yellowgreen": ("9acd32", "154,205,50", "80,61,50", "80,76,80"),
}


def _get_default_index() -> CatalogIndex:
    from toolbox24_mcp.index.search import CatalogIndex

    return CatalogIndex()


def _count_string_sigfigs(raw_str: str) -> int | None:
    """Count significant figures ONLY from an explicit string numeric literal."""
    s = raw_str.strip()
    if not s or "/" in s:
        return None
    mantissa = s.lstrip("+-").lower().split("e")[0]
    if "." in mantissa:
        stripped = mantissa.replace(".", "").lstrip("0")
        return len(stripped) if stripped else 1
    stripped = mantissa.lstrip("0").rstrip("0")
    return len(stripped) if stripped else 1


def parse_number(value: float | str) -> Fraction:
    """Parse an int, float, decimal/scientific string, or rational 'a/b' into an exact Fraction.

    Enforces pre-compute DoS guards (string length <= 64, finite, |exponent| <= 300)
    before Decimal/Fraction construction.
    """
    if isinstance(value, bool):
        raise ToolError(f"Numeric value expected, got boolean {value!r}.")
    if isinstance(value, int):
        if value != 0 and abs(value) > 10**MAX_ABS_EXPONENT:
            raise ToolError(f"Numeric magnitude exceeds exponent limit (1e{MAX_ABS_EXPONENT}).")
        return Fraction(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ToolError(f"Input value must be finite, got {value!r}.")
        if value != 0.0 and abs(math.log10(abs(value))) > 309:
            raise ToolError(f"Numeric magnitude exceeds exponent limit (1e{MAX_ABS_EXPONENT}).")
        return Fraction(Decimal(str(value)))
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ToolError("Input numeric value cannot be empty.")
        if len(raw) > MAX_NUMERIC_STR_LEN:
            raise ToolError(
                f"Numeric input string length ({len(raw)}) exceeds maximum allowed ({MAX_NUMERIC_STR_LEN} chars)."
            )
        for exp_m in _EXP_RE.finditer(raw):
            try:
                exp_val = int(exp_m.group(1))
            except ValueError as exc:
                raise ToolError(f"Invalid scientific exponent in {value!r}.") from exc
            if abs(exp_val) > MAX_ABS_EXPONENT:
                raise ToolError(
                    f"Exponent {exp_val} in {value!r} exceeds allowed range [-{MAX_ABS_EXPONENT}, +{MAX_ABS_EXPONENT}]."
                )
        if "/" in raw:
            parts = raw.split("/", 1)
            try:
                num = Fraction(Decimal(parts[0].strip()))
                den = Fraction(Decimal(parts[1].strip()))
            except (InvalidOperation, ValueError) as exc:
                raise ToolError(f"Invalid rational number {value!r}.") from exc
            if den == 0:
                raise ToolError(f"Division by zero in rational input {value!r}.")
            return num / den
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ToolError(f"Invalid numeric value {value!r}.") from exc
        if not dec.is_finite():
            raise ToolError(f"Input value must be finite, got {value!r}.")
        return Fraction(dec)
    raise ToolError(f"Unsupported numeric value type: {type(value).__name__}.")


def fraction_to_decimal_str(frac: Fraction, max_sigfigs: int = 15) -> str:
    """Convert an exact Fraction to a clean decimal or scientific notation string without false zero."""
    if frac == 0:
        return "0"
    sigfigs = max(1, min(60, int(max_sigfigs)))
    dec = Decimal(frac.numerator) / Decimal(frac.denominator)
    abs_dec = abs(dec)

    if abs_dec < Decimal("1e-4") or abs_dec >= Decimal("1e9"):
        s = f"{dec:.{sigfigs - 1}e}"
        mantissa, exp = s.lower().split("e")
        if "." in mantissa:
            mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa}e{int(exp):+d}"

    s = f"{dec:.{sigfigs}g}"
    if "e" in s or "E" in s:
        mantissa, exp = s.lower().split("e")
        if "." in mantissa:
            mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa}e{int(exp):+d}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def _php_round(val: float) -> int:
    """Match PHP's round() (half away from zero)."""
    return int(Decimal(str(val)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _load_cached_currency_rates_with_meta() -> tuple[dict[str, Decimal], dict[str, Any]]:
    """Read optional cached live ECB rates from ~/.cache/toolbox24/rates.json if present and fresh.

    Returns ``(rates_map, metadata)`` where ``rates_map`` maps lowercase currency code -> units per 1 USD.
    Never blocks on network.
    """
    cache_path = Path.home() / ".cache" / "toolbox24" / "rates.json"
    default_meta: dict[str, Any] = {
        "source": "catalog_static_snapshot",
        "rate_date": "static_catalog_snapshot",
        "ttl_seconds": _CURRENCY_CACHE_TTL_SECONDS,
        "is_live_cached": False,
    }
    try:
        if not cache_path.is_file():
            return {}, default_meta
        stat = cache_path.stat()
        if (time.time() - stat.st_mtime) > _CURRENCY_CACHE_TTL_SECONDS:
            return {}, default_meta
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return {}, default_meta

        # Optional embedded timestamp freshness check
        fetched_at = payload.get("fetched_at") or payload.get("timestamp")
        if isinstance(fetched_at, (int, float)) and (time.time() - float(fetched_at)) > _CURRENCY_CACHE_TTL_SECONDS:
            return {}, default_meta

        raw_rates = payload.get("rates") if isinstance(payload.get("rates"), dict) else payload
        if not isinstance(raw_rates, dict):
            return {}, default_meta

        base = str(payload.get("base", "USD")).strip().upper()
        parsed: dict[str, Decimal] = {}
        for k, v in raw_rates.items():
            if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float, str)):
                continue
            try:
                dec = Decimal(str(v))
            except InvalidOperation:
                continue
            if dec.is_finite() and dec > 0:
                parsed[k.strip().lower()] = dec

        if not parsed:
            return {}, default_meta

        ts = float(fetched_at) if isinstance(fetched_at, (int, float)) else stat.st_mtime
        iso_ts = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rate_date = str(payload.get("date") or iso_ts[:10])
        meta: dict[str, Any] = {
            "source": str(payload.get("source") or "ecb_cached"),
            "rate_date": rate_date,
            "rate_timestamp_utc": iso_ts,
            "ttl_seconds": _CURRENCY_CACHE_TTL_SECONDS,
            "is_live_cached": True,
        }

        if base == "USD":
            parsed.setdefault("usd", Decimal(1))
            return parsed, meta

        parsed.setdefault(base.lower(), Decimal(1))
        usd_per_base = parsed.get("usd")
        if usd_per_base is None or usd_per_base <= 0:
            return {}, default_meta

        normalized: dict[str, Decimal] = {"usd": Decimal(1)}
        for code, rate_in_base in parsed.items():
            if code != "usd":
                normalized[code] = rate_in_base / usd_per_base
        return normalized, meta
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return {}, default_meta


def _load_cached_currency_rates() -> dict[str, Decimal]:
    """Return cached currency rates mapping lowercase code -> units per 1 USD."""
    rates, _ = _load_cached_currency_rates_with_meta()
    return rates


# ---------------------------------------------------------------------------
# Radix (numbers) conversion — exact parity with ConverterEngine::convert_radix
# ---------------------------------------------------------------------------

def get_radix_base(unit_key: str) -> int:
    clean = unit_key.strip().lower().replace("_", "-")
    if clean == "binary":
        return 2
    if clean == "octal":
        return 8
    if clean == "decimal":
        return 10
    if clean == "hexadecimal":
        return 16
    m = re.match(r"^base-(\d+)$", clean)
    if m:
        b = int(m.group(1))
        if 2 <= b <= 36:
            return b
    raise ToolError(f"Unsupported radix unit {unit_key!r}.")


def convert_radix(
    value: float | str,
    from_unit: str,
    to_unit: str,
    frac_precision: int = 8,
) -> tuple[str, str]:
    """Convert numbers between arbitrary radix bases (2 to 36).

    Returns ``(converted_string, decimal_intermediate_string)``.
    """
    from_base = get_radix_base(from_unit)
    to_base = get_radix_base(to_unit)

    if isinstance(value, bool):
        raise ToolError(f"Invalid radix value: {value!r}.")
    if isinstance(value, int):
        raw_str = str(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ToolError(f"Radix input value must be finite, got {value!r}.")
        raw_str = str(int(value)) if value.is_integer() else format(Decimal(str(value)), "f")
    else:
        raw_str = str(value).strip()

    raw_upper = raw_str.upper()
    if not raw_upper:
        raise ToolError("Radix input value cannot be empty.")

    is_negative = False
    if raw_upper.startswith("-"):
        is_negative = True
        raw_upper = raw_upper[1:]
    elif raw_upper.startswith("+"):
        raw_upper = raw_upper[1:]

    if not raw_upper or raw_upper == ".":
        raise ToolError(f"Invalid radix value {value!r}.")

    parts = raw_upper.split(".", 1)
    int_part = parts[0] if parts[0] != "" else "0"
    frac_part = parts[1] if len(parts) > 1 else ""

    for ch in int_part:
        idx = _RADIX_DIGITS.find(ch)
        if idx < 0 or idx >= from_base:
            raise ToolError(f"Invalid digit {ch!r} for base {from_base} in {value!r}.")
    for ch in frac_part:
        idx = _RADIX_DIGITS.find(ch)
        if idx < 0 or idx >= from_base:
            raise ToolError(f"Invalid fractional digit {ch!r} for base {from_base} in {value!r}.")

    dec_int = int(int_part, from_base)
    if frac_part:
        frac_exact = Fraction(int(frac_part, from_base), from_base ** len(frac_part))
    else:
        frac_exact = Fraction(0)

    if dec_int == 0 and frac_exact == 0:
        return "0", "0"

    # Build decimal representation for proof
    if frac_exact == 0:
        dec_repr = f"{'-' if is_negative else ''}{dec_int}"
    else:
        dec_val = Decimal(dec_int) + (Decimal(frac_exact.numerator) / Decimal(frac_exact.denominator))
        dec_s = format(dec_val.quantize(Decimal("1." + "0" * max(1, frac_precision))), "f").rstrip("0").rstrip(".")
        dec_repr = f"{'-' if is_negative else ''}{dec_s}"

    if from_base == to_base:
        normalized_frac = frac_part.rstrip("0")
        out = f"{'-' if is_negative else ''}{int_part}{('.' + normalized_frac) if normalized_frac else ''}"
        return out, dec_repr

    # Integer conversion to target base
    if to_base == 10:
        res_int = str(dec_int)
    elif dec_int == 0:
        res_int = "0"
    else:
        digits_out: list[str] = []
        curr = dec_int
        while curr > 0:
            curr, rem = divmod(curr, to_base)
            digits_out.append(_RADIX_DIGITS[rem])
        res_int = "".join(reversed(digits_out))

    # Fractional conversion to target base (matching ConverterEngine 8-digit default loop)
    res_frac_chars: list[str] = []
    if frac_exact > 0:
        rem_frac = frac_exact
        limit = max(1, min(60, int(frac_precision)))
        for _ in range(limit):
            if rem_frac <= Fraction(1, 10**12):
                break
            rem_frac *= to_base
            digit = int(rem_frac)
            res_frac_chars.append(_RADIX_DIGITS[digit])
            rem_frac -= digit

    res_frac = "".join(res_frac_chars)
    out = f"{'-' if is_negative else ''}{res_int}{('.' + res_frac) if res_frac else ''}"
    return out, dec_repr


# ---------------------------------------------------------------------------
# Color conversion — exact parity with OzdemirBurak\Iris + CMYK support
# ---------------------------------------------------------------------------

def _fmt_alpha(alpha: float) -> str:
    a = max(0.0, min(1.0, float(alpha)))
    if a == 1.0:
        return "1"
    if a == 0.0:
        return "0"
    s = f"{a:.6f}".rstrip("0").rstrip(".")
    return s


def _rgb_to_hsl_tuple(r: int, g: int, b: int) -> tuple[int, int, int]:
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    cmin = min(rn, gn, bn)
    cmax = max(rn, gn, bn)
    l = (cmax + cmin) / 2.0
    if cmax == cmin:
        h = s = 0.0
    else:
        d = cmax - cmin
        s = d / (2.0 - cmax - cmin) if l > 0.5 else d / (cmax + cmin)
        if cmax == rn:
            h = (gn - bn) / d + (6.0 if gn < bn else 0.0)
        elif cmax == gn:
            h = (bn - rn) / d + 2.0
        else:
            h = (rn - gn) / d + 4.0
        h /= 6.0
    return (_php_round(h * 360.0), _php_round(s * 100.0), _php_round(l * 100.0))


def _rgb_to_hsv_tuple(r: int, g: int, b: int) -> tuple[int, int, int]:
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    cmin = min(rn, gn, bn)
    cmax = max(rn, gn, bn)
    v = cmax
    d = cmax - cmin
    s = 0.0 if cmax == 0.0 else d / cmax
    if cmax == cmin:
        h = 0.0
    else:
        if cmax == rn:
            h = (gn - bn) / d + (6.0 if gn < bn else 0.0)
        elif cmax == gn:
            h = (bn - rn) / d + 2.0
        else:
            h = (rn - gn) / d + 4.0
        h /= 6.0
    return (_php_round(h * 360.0), _php_round(s * 100.0), _php_round(v * 100.0))


def _hue_to_rgb(p: float, q: float, t: float) -> float:
    if t < 0.0:
        t += 1.0
    if t > 1.0:
        t -= 1.0
    if t < 1.0 / 6.0:
        return p + (q - p) * 6.0 * t
    if t < 1.0 / 2.0:
        return q
    if t < 2.0 / 3.0:
        return p + (q - p) * (2.0 / 3.0 - t) * 6.0
    return p


def _hsl_to_rgb_tuple(h: int, s: int, l: int) -> tuple[int, int, int]:
    hn, sn, ln = h / 360.0, s / 100.0, l / 100.0
    if sn == 0.0:
        r = g = b = ln
    else:
        q = ln * (1.0 + sn) if ln < 0.5 else ln + sn - ln * sn
        p = 2.0 * ln - q
        r = _hue_to_rgb(p, q, hn + 1.0 / 3.0)
        g = _hue_to_rgb(p, q, hn)
        b = _hue_to_rgb(p, q, hn - 1.0 / 3.0)
    return (_php_round(r * 255.0), _php_round(g * 255.0), _php_round(b * 255.0))


def _hsv_to_rgb_tuple(h: int, s: int, v: int) -> tuple[int, int, int]:
    hn, sn, vn = h / 360.0, s / 100.0, v / 100.0
    i = math.floor(hn * 6.0)
    f = hn * 6.0 - i
    p = vn * (1.0 - sn)
    q = vn * (1.0 - f * sn)
    t = vn * (1.0 - (1.0 - f) * sn)
    mod = i % 6
    if mod == 0:
        r, g, b = vn, t, p
    elif mod == 1:
        r, g, b = q, vn, p
    elif mod == 2:
        r, g, b = p, vn, t
    elif mod == 3:
        r, g, b = p, q, vn
    elif mod == 4:
        r, g, b = t, p, vn
    else:
        r, g, b = vn, p, q
    return (_php_round(r * 255.0), _php_round(g * 255.0), _php_round(b * 255.0))


def _hsl_to_hsv_tuple(h: int, s: int, l: int) -> tuple[int, int, int]:
    hn, sn, ln = h / 360.0, s / 100.0, l / 100.0
    v = sn * min(ln, 1.0 - ln) + ln
    sv = 2.0 * (1.0 - ln / v) if v else 0.0
    return (_php_round(hn * 360.0), _php_round(sv * 100.0), _php_round(v * 100.0))


def _hsv_to_hsl_tuple(h: int, s: int, v: int) -> tuple[int, int, int]:
    hn, sn, vn = h / 360.0, s / 100.0, v / 100.0
    l = vn * (1.0 - sn / 2.0)
    m = min(l, 1.0 - l)
    sl = (vn - l) / m if (l and l < 1.0) else 0.0
    return (_php_round(hn * 360.0), _php_round(sl * 100.0), _php_round(l * 100.0))


def _rgb_to_cmyk_tuple(r: int, g: int, b: int) -> tuple[int, int, int, int]:
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    k = 1.0 - max(rn, gn, bn)
    if k >= 1.0:
        return (0, 0, 0, 100)
    c = (1.0 - rn - k) / (1.0 - k)
    m = (1.0 - gn - k) / (1.0 - k)
    y = (1.0 - bn - k) / (1.0 - k)
    return (_php_round(c * 100.0), _php_round(m * 100.0), _php_round(y * 100.0), _php_round(k * 100.0))


def convert_color(value: str, from_unit: str, to_unit: str) -> tuple[str, str]:
    """Convert color representations with exact OzdemirBurak\\Iris parity plus CMYK.

    Returns ``(converted_color_str, rgb_intermediate_str)``.
    """
    if not isinstance(value, str):
        value = str(value)
    raw = value.strip()
    if not raw:
        raise ToolError("Color input value cannot be empty.")

    fk = from_unit.strip().lower()
    tk = to_unit.strip().lower()
    named = _DEFINED_COLORS.get(raw.lower())

    # Represent parsed color cleanly matching Iris class semantics:
    # - opaque_rgb: unblended (r, g, b)
    # - blended_rgb: white-blended (r, g, b) for Rgba / Hsla -> opaque targets
    # - alpha: 0.0..1.0
    # - optional exact hsl/hsv when input is hsl/hsla/hsv
    r: int
    g: int
    b: int
    blended_r: int
    blended_g: int
    blended_b: int
    alpha: float = 1.0
    src_hsl: tuple[int, int, int] | None = None
    src_hsv: tuple[int, int, int] | None = None

    if fk == "hex":
        code = named[0] if named else raw.lstrip("#")
        if len(code) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", code):
            code = "".join(ch * 2 for ch in code)
        if not re.fullmatch(r"[0-9a-fA-F]{6}", code):
            raise ToolError(f"Invalid HEX color value: {value!r}.")
        r, g, b = int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)
        blended_r, blended_g, blended_b = r, g, b
    elif fk == "hexa":
        code = (named[0] + "ff") if named else raw.lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", code):
            code = code + "ff"
        if not re.fullmatch(r"[0-9a-fA-F]{8}", code):
            raise ToolError(f"Invalid HEXA color value: {value!r}.")
        r, g, b = int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)
        # Iris AlphaTrait::alphaHexToFloat -> round(hexdec / 255, 2)
        alpha = round(int(code[6:8], 16) / 255.0, 2)
        blended_r, blended_g, blended_b = r, g, b
    elif fk == "rgb":
        s = named[1] if named else re.sub(r"^(rgb)|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        m = re.fullmatch(r"(\d{1,3}),(\d{1,3}),(\d{1,3})", s)
        if not m:
            raise ToolError(f"Invalid RGB color value: {value!r}.")
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if max(r, g, b) > 255:
            raise ToolError(f"RGB channels must be <= 255 in {value!r}.")
        blended_r, blended_g, blended_b = r, g, b
    elif fk == "rgba":
        s = (named[1] + ",1.0") if named else re.sub(r"^(rgba)|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        parts = s.split(",")
        if len(parts) == 3:
            parts.append("1.0")
        if len(parts) != 4:
            raise ToolError(f"Invalid RGBA color value: {value!r}.")
        try:
            r, g, b = int(parts[0]), int(parts[1]), int(parts[2])
            alpha = float(parts[3])
        except ValueError as exc:
            raise ToolError(f"Invalid RGBA color value: {value!r}.") from exc
        if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255 and 0.0 <= alpha <= 1.0):
            raise ToolError(f"RGBA values out of range in {value!r}.")
        blended_r = math.floor((1.0 - alpha) * 255.0 + alpha * r)
        blended_g = math.floor((1.0 - alpha) * 255.0 + alpha * g)
        blended_b = math.floor((1.0 - alpha) * 255.0 + alpha * b)
    elif fk == "hsl":
        s = named[2] if named else re.sub(r"^(hsl)|%|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        m = re.fullmatch(r"(\d{1,3}),(\d{1,3}),(\d{1,3})", s)
        if not m:
            raise ToolError(f"Invalid HSL color value: {value!r}.")
        h, sat, lit = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if h > 360 or sat > 100 or lit > 100:
            raise ToolError(f"HSL values out of range in {value!r}.")
        src_hsl = (h, sat, lit)
        r, g, b = _hsl_to_rgb_tuple(h, sat, lit)
        blended_r, blended_g, blended_b = r, g, b
    elif fk == "hsla":
        s = (named[2] + ",1.0") if named else re.sub(r"^(hsla)|%|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        parts = s.split(",")
        if len(parts) == 3:
            parts.append("1.0")
        if len(parts) != 4:
            raise ToolError(f"Invalid HSLA color value: {value!r}.")
        try:
            h, sat, lit = int(parts[0]), int(parts[1]), int(parts[2])
            alpha = float(parts[3])
        except ValueError as exc:
            raise ToolError(f"Invalid HSLA color value: {value!r}.") from exc
        if not (0 <= h <= 360 and 0 <= sat <= 100 and 0 <= lit <= 100 and 0.0 <= alpha <= 1.0):
            raise ToolError(f"HSLA values out of range in {value!r}.")
        src_hsl = (h, sat, lit)
        r, g, b = _hsl_to_rgb_tuple(h, sat, lit)
        blended_r = math.floor((1.0 - alpha) * 255.0 + alpha * r)
        blended_g = math.floor((1.0 - alpha) * 255.0 + alpha * g)
        blended_b = math.floor((1.0 - alpha) * 255.0 + alpha * b)
    elif fk == "hsv":
        s = named[3] if named else re.sub(r"^(hsv|hsb)|%|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        m = re.fullmatch(r"(\d{1,3}),(\d{1,3}),(\d{1,3})", s)
        if not m:
            raise ToolError(f"Invalid HSV color value: {value!r}.")
        h, sat, val = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if h > 360 or sat > 100 or val > 100:
            raise ToolError(f"HSV values out of range in {value!r}.")
        src_hsv = (h, sat, val)
        r, g, b = _hsv_to_rgb_tuple(h, sat, val)
        blended_r, blended_g, blended_b = r, g, b
    elif fk == "cmyk":
        s = re.sub(r"^(cmyk)|\s|\(|\)", "", raw, flags=re.IGNORECASE)
        parts = s.split(",")
        if len(parts) != 4:
            raise ToolError(f"Invalid CMYK color value: {value!r}.")
        try:
            vals: list[float] = []
            for p in parts:
                is_pct = p.endswith("%")
                num = float(p.rstrip("%"))
                if is_pct or num > 1.0:
                    num /= 100.0
                vals.append(num)
        except ValueError as exc:
            raise ToolError(f"Invalid CMYK color value: {value!r}.") from exc
        c, m_c, y, k = vals
        if any(v < 0.0 or v > 1.0 for v in (c, m_c, y, k)):
            raise ToolError(f"CMYK components out of range in {value!r}.")
        r = _php_round(255.0 * (1.0 - c) * (1.0 - k))
        g = _php_round(255.0 * (1.0 - m_c) * (1.0 - k))
        b = _php_round(255.0 * (1.0 - y) * (1.0 - k))
        blended_r, blended_g, blended_b = r, g, b
    else:
        raise ToolError(f"Unsupported source color format {from_unit!r}.")

    rgb_intermediate = f"rgb({blended_r},{blended_g},{blended_b})"

    if tk == "hex":
        return f"#{blended_r:02x}{blended_g:02x}{blended_b:02x}", rgb_intermediate
    if tk == "hexa":
        a_byte = int(alpha * 255.0)
        return f"#{blended_r:02x}{blended_g:02x}{blended_b:02x}{a_byte:02x}", rgb_intermediate
    if tk == "rgb":
        return rgb_intermediate, rgb_intermediate
    if tk == "rgba":
        return f"rgba({r},{g},{b},{_fmt_alpha(alpha)})", rgb_intermediate
    if tk == "hsl":
        if fk == "hsl" and src_hsl is not None:
            h, sat, lit = src_hsl
        elif fk == "hsv" and src_hsv is not None:
            h, sat, lit = _hsv_to_hsl_tuple(*src_hsv)
        else:
            h, sat, lit = _rgb_to_hsl_tuple(blended_r, blended_g, blended_b)
        return f"hsl({h},{sat}%,{lit}%)", rgb_intermediate
    if tk == "hsla":
        if fk in ("hsl", "hsla") and src_hsl is not None:
            h, sat, lit = src_hsl
        elif fk == "hsv" and src_hsv is not None:
            h, sat, lit = _hsv_to_hsl_tuple(*src_hsv)
        else:
            h, sat, lit = _rgb_to_hsl_tuple(blended_r, blended_g, blended_b)
        return f"hsla({h},{sat}%,{lit}%,{_fmt_alpha(alpha)})", rgb_intermediate
    if tk == "hsv":
        if fk == "hsv" and src_hsv is not None:
            h, sat, val = src_hsv
        elif fk == "hsl" and src_hsl is not None:
            h, sat, val = _hsl_to_hsv_tuple(*src_hsl)
        else:
            h, sat, val = _rgb_to_hsv_tuple(blended_r, blended_g, blended_b)
        return f"hsv({h},{sat}%,{val}%)", rgb_intermediate
    if tk == "cmyk":
        c, m_c, y, k = _rgb_to_cmyk_tuple(blended_r, blended_g, blended_b)
        return f"cmyk({c}%,{m_c}%,{y}%,{k}%)", rgb_intermediate

    raise ToolError(f"Unsupported target color format {to_unit!r}.")


# ---------------------------------------------------------------------------
# Numeric conversion core (linear, affine, reciprocal, mixed)
# ---------------------------------------------------------------------------

def _convert_numeric_fraction(
    val_frac: Fraction,
    src_unit: dict[str, Any],
    dst_unit: dict[str, Any],
    factor_override_src: Fraction | None = None,
    factor_override_dst: Fraction | None = None,
) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    """Compute exact (si_frac, out_frac, f_src, o_src) between two numeric units."""
    src_type = str(src_unit.get("conversion_type") or "linear")
    dst_type = str(dst_unit.get("conversion_type") or "linear")

    f_src = factor_override_src if factor_override_src is not None else parse_number(src_unit["factor_to_si"])
    o_src = parse_number(src_unit.get("offset_to_si", "0"))
    f_dst = factor_override_dst if factor_override_dst is not None else parse_number(dst_unit["factor_to_si"])
    o_dst = parse_number(dst_unit.get("offset_to_si", "0"))

    if f_src == 0 or f_dst == 0:
        raise ToolError("Invalid unit definition: zero factor_to_si.")

    if src_type == "reciprocal":
        if val_frac == 0:
            raise ToolError(
                "Division by zero: reciprocal unit conversion requires a non-zero input value."
            )
        si_frac = f_src / val_frac
    else:
        si_frac = (val_frac + o_src) * f_src

    if dst_type == "reciprocal":
        if si_frac == 0:
            raise ToolError("Division by zero: cannot convert zero into a reciprocal unit.")
        out_frac = f_dst / si_frac
    else:
        out_frac = (si_frac / f_dst) - o_dst

    return si_frac, out_frac, f_src, o_src


def convert_to_base_unit(
    value: float | str,
    from_unit: str | None,
    category_slug: str,
    index: CatalogIndex,
) -> tuple[float, str]:
    """Convert ``value`` from ``from_unit`` (or category base unit) into ``category.base_unit_key``.

    Handles ``linear``, ``affine``, and ``reciprocal`` conversions accurately using exact
    rational arithmetic. Returns ``(val_in_base_float, resolved_from_symbol)``.
    """
    cat = index.get_category(category_slug)
    if cat is None:
        raise ToolError(f"Unknown category {category_slug!r}.")

    cat_slug = str(cat["slug"])
    base_key = cat.get("base_unit_key")
    if not base_key:
        raise ToolError(f"Category {cat_slug!r} has no base_unit_key defined.")

    base_unit = index.get_unit(cat_slug, str(base_key))
    if base_unit is None:
        raise ToolError(f"Base unit {base_key!r} not found in category {cat_slug!r}.")

    val_frac = parse_number(value)

    if from_unit is None or not str(from_unit).strip():
        sym = str(base_unit.get("symbol") or base_key)
        return float(val_frac), sym

    matches = index.resolve_unit_token(str(from_unit), category_slug=cat_slug)
    if not matches:
        raise ToolError(f"Unit {from_unit!r} is not in category {cat_slug!r}.")

    src_unit = matches[0]
    src_sym = str(src_unit.get("symbol") or src_unit["unit_key"])

    if src_unit["unit_key"] == base_unit["unit_key"]:
        if src_unit.get("conversion_type") == "reciprocal" and val_frac == 0:
            raise ToolError(
                "Division by zero: reciprocal unit conversion requires a non-zero input value."
            )
        return float(val_frac), src_sym

    _, base_frac, _, _ = _convert_numeric_fraction(val_frac, src_unit, base_unit)
    return float(base_frac), src_sym


def _disambiguate_pair(
    matches: list[dict[str, Any]],
    from_unit: str,
    to_unit: str,
    active_categories: AbstractSet[str] | None,
) -> dict[str, Any]:
    if len(matches) == 1:
        return matches[0]

    candidates = matches
    if active_categories is not None:
        active_matches = [m for m in matches if m["category_slug"] in active_categories]
        if len(active_matches) == 1:
            return active_matches[0]
        if active_matches:
            candidates = active_matches

    cand_slugs = frozenset(m["category_slug"] for m in candidates)
    tie_winner = _PAIR_TIE_BREAKERS.get(cand_slugs)
    if tie_winner is not None:
        for m in candidates:
            if m["category_slug"] == tie_winner:
                return m

    raise ToolError(
        f"Ambiguous unit pair ({from_unit!r} -> {to_unit!r}) matches multiple categories: "
        f"{sorted(cand_slugs)}. Specify category='...' to disambiguate."
    )


def convert_units(
    value: float | str,
    from_unit: str,
    to_unit: str,
    category: str | None = None,
    precision: int = 8,
    include_proof: bool = True,
    index: CatalogIndex | None = None,
    active_categories: AbstractSet[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
) -> dict[str, Any]:
    """Convert ``value`` from ``from_unit`` to ``to_unit`` using ``CatalogIndex``.

    Returns a dictionary matching ``ConvertResult`` fields.
    """
    if inactive_pair_mode not in ("hub_fallback", "strict"):
        raise ToolError(
            f"Invalid inactive_pair_mode {inactive_pair_mode!r}; expected 'hub_fallback' or 'strict'."
        )

    idx = index if index is not None else _get_default_index()
    pair_res = idx.resolve_unit_pair(from_unit, to_unit, category_slug=category)

    if not pair_res["ok"] or not pair_res["matches"]:
        from_cats = pair_res.get("from_categories") or []
        to_cats = pair_res.get("to_categories") or []
        if not from_cats and to_cats:
            raise_unknown_unit_error(from_unit, "source", idx, category_slug=category)
        if from_cats and not to_cats:
            raise_unknown_unit_error(to_unit, "target", idx, category_slug=category)
        if from_cats and to_cats:
            raise_dimensional_mismatch_error(from_unit, to_unit, from_cats, to_cats, idx)
        if not from_cats and not to_cats and category is None:
            raise_unknown_unit_error(from_unit, "source", idx)
        raise ToolError(pair_res["error"] or f"Unable to resolve units {from_unit!r} -> {to_unit!r}.")

    disambiguation_parts: list[str] = []
    if pair_res.get("disambiguation"):
        disambiguation_parts.append(str(pair_res["disambiguation"]))
    if (
        len(pair_res["matches"]) > 1
        and frozenset(m["category_slug"] for m in pair_res["matches"])
        == frozenset({"temperature", "temperature-interval"})
    ):
        disambiguation_parts.append(
            "Interpreted as absolute temperature scale; use 'Δ°C'/'delta_C' or category='temperature-interval' for temperature differences."
        )

    match = _disambiguate_pair(pair_res["matches"], from_unit, to_unit, active_categories)
    cat = match["category"]
    cat_slug = str(cat["slug"])
    u_from = match["from_unit"]
    u_to = match["to_unit"]

    from_key = str(u_from["unit_key"])
    to_key = str(u_to["unit_key"])
    from_slug = str(u_from.get("slug") or from_key.replace("_", "-"))
    to_slug = str(u_to.get("slug") or to_key.replace("_", "-"))

    is_cat_active = active_categories is None or cat_slug in active_categories
    note: str | None = None
    if not is_cat_active:
        if inactive_pair_mode == "strict":
            raise ToolError(
                f"Category '{cat_slug}' is currently inactive; run manage_categories to enable."
            )
        note = f"Category '{cat_slug}' is currently inactive; run manage_categories to enable"

    is_pair_active = idx.is_pair_active(cat_slug, from_key, to_key)
    if not is_pair_active and inactive_pair_mode == "strict":
        raise ToolError(
            f"Conversion pair '{from_key}' -> '{to_key}' in category '{cat_slug}' is inactive (strict mode)."
        )

    if is_pair_active and from_key != to_key:
        canonical_url = f"https://www.toolbox24.org/{from_slug}-to-{to_slug}"
        is_active_route = True
    elif is_pair_active and from_key == to_key:
        canonical_url = f"https://www.toolbox24.org/{cat_slug}"
        is_active_route = True
    else:
        canonical_url = f"https://www.toolbox24.org/{cat_slug}"
        is_active_route = False

    src_type = str(u_from.get("conversion_type") or "linear")
    dst_type = str(u_to.get("conversion_type") or "linear")

    from_display = str(u_from.get("symbol") or from_key)
    to_display = str(u_to.get("symbol") or to_key)
    dim_vector = str(cat.get("isq_dimension") or "")
    si_unit = str(cat.get("coherent_si_unit") or "")

    proof: dict[str, Any] | None = None
    out_val: float | str
    out_exact: str

    if src_type == "radix" or dst_type == "radix" or cat_slug == "numbers":
        out_str, dec_repr = convert_radix(value, from_key, to_key, frac_precision=precision)
        out_val = out_str
        out_exact = out_str
        if include_proof:
            from_base = get_radix_base(from_key)
            to_base = get_radix_base(to_key)
            proof = {
                "dimension_vector": dim_vector or "Dimensionless [Positional Radix Cardinality]",
                "coherent_si_unit": si_unit or "decimal",
                "coherent_si_value": dec_repr,
                "exact_factor": "1",
                "offset": 0.0,
                "equation": (
                    f"{value} (base {from_base}) = {dec_repr} (base 10) = {out_str} (base {to_base})"
                ),
            }
    elif src_type == "color" or dst_type == "color" or cat_slug == "color":
        out_str, rgb_mid = convert_color(str(value), from_key, to_key)
        out_val = out_str
        out_exact = out_str
        if include_proof:
            proof = {
                "dimension_vector": dim_vector or "Color Space",
                "coherent_si_unit": si_unit or "rgb",
                "coherent_si_value": rgb_mid,
                "exact_factor": "1",
                "offset": 0.0,
                "equation": f"{value} ({from_key}) -> {rgb_mid} -> {out_str} ({to_key})",
            }
    else:
        val_frac = parse_number(value)

        factor_override_src: Fraction | None = None
        factor_override_dst: Fraction | None = None
        currency_meta: dict[str, Any] | None = None
        if cat_slug == "currency":
            live_rates, currency_meta = _load_cached_currency_rates_with_meta()
            if live_rates:
                r_src = live_rates.get(from_key.lower())
                r_dst = live_rates.get(to_key.lower())
                if r_src is not None and r_dst is not None:
                    factor_override_src = Fraction(1) / Fraction(r_src)
                    factor_override_dst = Fraction(1) / Fraction(r_dst)
                else:
                    currency_meta = {
                        "source": "catalog_static_snapshot",
                        "rate_date": "static_catalog_snapshot",
                        "ttl_seconds": _CURRENCY_CACHE_TTL_SECONDS,
                        "is_live_cached": False,
                    }

        if cat_slug == "sound":
            disambiguation_parts.append(
                "Logarithmic level-ratio scale (1 B = 10 dB; 1 Np = 20/ln(10) dB ≈ 8.6859 dB field-ratio convention); "
                "absolute sound levels such as dB SPL require an explicit reference quantity (e.g., 20 µPa)."
            )
        elif (src_type == "reciprocal" or dst_type == "reciprocal") and src_type != dst_type:
            disambiguation_parts.append(
                f"Mixed linear/reciprocal conversion ({from_display} <-> {to_display}): magnitude scales inversely (y = k / x)."
            )

        si_frac, out_frac, f_src, o_src = _convert_numeric_fraction(
            val_frac,
            u_from,
            u_to,
            factor_override_src=factor_override_src,
            factor_override_dst=factor_override_dst,
        )

        out_val = float(out_frac)
        out_exact = fraction_to_decimal_str(out_frac, max_sigfigs=max(15, int(precision)))

        # Physical vacuum bound check for pressure (negative gauge down to vacuum is valid; P_abs < 0 Pa is unphysical)
        if cat_slug == "pressure" and si_frac < 0:
            vacuum_warn = (
                f"Warning: absolute pressure ({float(si_frac):.4g} Pa) is below perfect vacuum (0 Pa)."
            )
            note = f"{note}; {vacuum_warn}" if note else vacuum_warn
        elif cat_slug == "temperature" and si_frac < 0:
            abs_zero_warn = (
                f"Warning: absolute temperature ({float(si_frac):.4g} K) is below absolute zero (0 K)."
            )
            note = f"{note}; {abs_zero_warn}" if note else abs_zero_warn

        if include_proof:
            si_str = fraction_to_decimal_str(si_frac, max_sigfigs=max(15, int(precision)))
            f_src_str = (
                fraction_to_decimal_str(f_src, max_sigfigs=15)
                if factor_override_src is not None
                else str(u_from["factor_to_si"])
            )
            f_dst_str = (
                fraction_to_decimal_str(factor_override_dst, max_sigfigs=15)
                if factor_override_dst is not None
                else str(u_to["factor_to_si"])
            )
            o_src_str = str(u_from.get("offset_to_si", "0"))
            o_dst_str = str(u_to.get("offset_to_si", "0"))
            o_dst = parse_number(o_dst_str)

            si_offset = o_src * f_src
            if src_type == "reciprocal":
                step1 = f"{f_src_str} / {value} ({from_display}) = {si_str} {si_unit}"
            elif o_src == 0:
                step1 = f"{value} {from_display} × {f_src_str} {si_unit}/{from_display} = {si_str} {si_unit}"
            elif f_src != 1 and si_offset.denominator == 1:
                if si_offset >= 0:
                    step1 = f"{value} {from_display} × ({f_src_str}) + {int(si_offset)} {si_unit} = {si_str} {si_unit}"
                else:
                    step1 = f"{value} {from_display} × ({f_src_str}) - {abs(int(si_offset))} {si_unit} = {si_str} {si_unit}"
            else:
                step1 = f"({value} + {o_src_str}) × ({f_src_str}) = {si_str} {si_unit}"

            if dst_type == "reciprocal":
                step2 = f"{f_dst_str} / {si_str} {si_unit} = {out_exact} {to_display}"
            elif o_dst == 0:
                step2 = f"{si_str} {si_unit} ÷ {f_dst_str} {si_unit}/{to_display} = {out_exact} {to_display}"
            else:
                step2 = f"({si_str} ÷ ({f_dst_str})) - {o_dst_str} = {out_exact} {to_display}"

            proof = {
                "dimension_vector": dim_vector,
                "coherent_si_unit": si_unit,
                "coherent_si_value": float(si_frac),
                "exact_factor": f_src_str,
                "offset": float(o_src),
                "equation": f"{step1}; {step2}",
            }

    _CAT_CITATION_DEFAULTS = {
        "currency": "ISO 4217 Currency Codes",
        "color": "W3C CSS Color Module",
        "numbers": "Positional Radix Representation",
        "typography": "W3C CSS / PostScript Point",
        "data": "IEC 80000-13 / IEEE 1541",
        "data-transfer": "IEC 80000-13 / ITU-T",
        "fuel-economy": "EPA 40 CFR Part 600 / ISO 7111",
    }
    domain_std = str(cat.get("iso_standard") or _CAT_CITATION_DEFAULTS.get(cat_slug) or "ISO 80000")
    citation: dict[str, str] = {
        "standard": domain_std,
        "canonical_url": canonical_url,
    }
    if cat_slug not in ("currency", "color", "numbers", "typography"):
        citation["nist_reference"] = "NIST SP 811"
        citation["codata_version"] = "2022"
    if cat.get("iso_standard"):
        citation["iso_standard"] = str(cat["iso_standard"])

    # Honest metrological provenance (sig-figs only from explicit string inputs)
    provenance: dict[str, Any] = {
        "precision_digits": int(precision),
        "is_exact_si_factor": (
            False
            if cat_slug == "currency"
            else ("/" in str(u_from.get("factor_to_si", "")) or len(str(u_from.get("factor_to_si", ""))) <= 12)
        ),
    }
    if cat_slug == "temperature-interval":
        provenance["conversion_semantics"] = "interval_difference"
    elif src_type == "reciprocal" or dst_type == "reciprocal":
        provenance["conversion_semantics"] = "reciprocal"
    elif src_type == "affine" or dst_type == "affine":
        provenance["conversion_semantics"] = "affine_absolute"
    if cat_slug == "currency" and currency_meta is not None:
        provenance["currency_rate_source"] = currency_meta["source"]
        provenance["currency_rate_date"] = currency_meta["rate_date"]
        if currency_meta.get("rate_timestamp_utc"):
            provenance["currency_rate_timestamp_utc"] = currency_meta["rate_timestamp_utc"]
        provenance["currency_cache_ttl_seconds"] = currency_meta["ttl_seconds"]
        citation["rate_source"] = str(currency_meta["source"])
        citation["rate_date"] = str(currency_meta["rate_date"])
        if not currency_meta.get("is_live_cached"):
            disambiguation_parts.append(
                "Using deterministic static catalog snapshot exchange rates (offline mode); supply ~/.cache/toolbox24/rates.json for dated ECB rates."
            )
    if cat_slug == "sound":
        provenance["reference_convention"] = "dimensionless_level_ratio (1 Np = 20/ln(10) dB field ratio)"
    if isinstance(value, str):
        sf = _count_string_sigfigs(value)
        if sf is not None:
            provenance["sigfigs_source"] = "string_input"
            provenance["input_sigfigs"] = sf
            if isinstance(out_val, float) and math.isfinite(out_val):
                provenance["value_rounded_sigfigs"] = fraction_to_decimal_str(
                    parse_number(out_exact), max_sigfigs=sf
                )
        else:
            provenance["sigfigs_source"] = "non_decimal_string"
    else:
        provenance["sigfigs_source"] = "json_numeric_unpreserved"

    disambiguation = " ".join(disambiguation_parts) if disambiguation_parts else None

    return {
        "value": out_val,
        "value_exact": out_exact,
        "from_unit": from_display,
        "to_unit": to_display,
        "category": cat_slug,
        "si_derivation_proof": proof,
        "citation": citation,
        "is_active_route": is_active_route,
        "provenance": provenance,
        "disambiguation": disambiguation,
        "batch_results": None,
        "note": note,
    }


def convert_units_batch(
    items: list[dict[str, Any]],
    precision: int = 8,
    include_proof: bool = True,
    index: CatalogIndex | None = None,
    active_categories: AbstractSet[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
) -> dict[str, Any]:
    """Execute a heterogeneous batch of up to 100 unit conversions in a single tool call."""
    if not items:
        raise ToolError("Batch conversion requires at least one item.")
    if len(items) > MAX_BATCH_ITEMS:
        raise ToolError(f"Batch size ({len(items)}) exceeds maximum allowed ({MAX_BATCH_ITEMS}).")

    idx = index if index is not None else _get_default_index()
    results: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        res = convert_units(
            value=item["value"],
            from_unit=item["from_unit"],
            to_unit=item["to_unit"],
            category=item.get("category"),
            precision=precision,
            include_proof=include_proof,
            index=idx,
            active_categories=active_categories,
            inactive_pair_mode=inactive_pair_mode,
        )
        res.pop("batch_results", None)
        results.append({"index": i, **res})

    first = results[0]
    return {
        "value": first["value"],
        "value_exact": first["value_exact"],
        "from_unit": first["from_unit"],
        "to_unit": first["to_unit"],
        "category": first["category"],
        "si_derivation_proof": first["si_derivation_proof"],
        "citation": first["citation"],
        "is_active_route": all(r["is_active_route"] for r in results),
        "provenance": {"batch_count": len(results), "precision_digits": int(precision)},
        "disambiguation": first.get("disambiguation"),
        "batch_results": results,
        "note": f"Batch completed: {len(results)} conversion(s).",
    }

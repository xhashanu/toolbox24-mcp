"""Deterministic pre-FTS unit token normalizer, SI case guard, and disambiguator.

Handles:
- Unicode canonicalization (Greek mu ``μ`` -> micro ``µ``, ohm ``Ω`` -> ``Ω``, minus ``−`` -> ``-``)
- Whole-token-anchored ASCII micro-prefix rewriting (``uF`` -> ``µF`` without touching ``gal us`` or ``u``)
- Bare SI symbol protection (bare ``C`` stays Coulomb, never ``°C``; SI prefix case preserved)
- Exponent & compound notation normalization (``m^3`` / ``m3`` -> ``m³``, ``m/s2`` -> ``m/s²``)
- Explicit temperature-interval (delta) tokens (``Δ°C``, ``delta_C``, ``ddegC``)
- Gauge vs. absolute pressure tokens (``psig``/``psia``, ``barg``/``bara``, ``kPag``/``kPaa``)
- Regional & customary disambiguation notices (``oz``, ``fl oz``, ``ton``, ``gal``, ``BTU``)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Whole-token-anchored ASCII micro prefix -> µ + SI unit symbol
# Anchored with ^...$ so multi-word tokens like "gal us" or "ton us" are never altered.
_ASCII_MICRO_RE = re.compile(
    r"^u(F|H|A|V|W|m|g|s|L|J|Pa|S|T|mol|ohm|N|Hz|Gy|Sv|Bq)$"
)

# Case-sensitive SI-prefixed symbol pattern (e.g., mJ vs MJ, pF vs PF, mS vs MS, mb vs MB, Gal vs gal)
_SI_CASE_SENSITIVE_RE = re.compile(
    r"^(?:da|[yzafpnµmcdhkMGTPEZY])(?:m|g|s|A|K|mol|cd|Hz|N|Pa|J|W|C|V|F|Ω|S|Wb|T|H|lm|lx|Bq|Gy|Sv|kat|L|b|B|eV|bar|cal|Wh)$"
)

# Explicit temperature-interval (delta) token patterns -> (unit_key in temperature-interval, display)
_DELTA_TEMP_MAP: dict[str, tuple[str, str]] = {
    "δ°c": ("degree_celsius", "Δ°C"),
    "δc": ("degree_celsius", "Δ°C"),
    "Δ°c": ("degree_celsius", "Δ°C"),
    "Δc": ("degree_celsius", "Δ°C"),
    "d°c": ("degree_celsius", "Δ°C"),
    "dc": ("degree_celsius", "Δ°C"),
    "ddegc": ("degree_celsius", "Δ°C"),
    "delta_c": ("degree_celsius", "Δ°C"),
    "delta-c": ("degree_celsius", "Δ°C"),
    "delta c": ("degree_celsius", "Δ°C"),
    "delta_degc": ("degree_celsius", "Δ°C"),
    "delta-degc": ("degree_celsius", "Δ°C"),
    "°c_delta": ("degree_celsius", "Δ°C"),
    "degc_delta": ("degree_celsius", "Δ°C"),
    "δ°f": ("degree_fahrenheit", "Δ°F"),
    "δf": ("degree_fahrenheit", "Δ°F"),
    "Δ°f": ("degree_fahrenheit", "Δ°F"),
    "Δf": ("degree_fahrenheit", "Δ°F"),
    "d°f": ("degree_fahrenheit", "Δ°F"),
    "df": ("degree_fahrenheit", "Δ°F"),
    "ddegf": ("degree_fahrenheit", "Δ°F"),
    "delta_f": ("degree_fahrenheit", "Δ°F"),
    "delta-f": ("degree_fahrenheit", "Δ°F"),
    "delta f": ("degree_fahrenheit", "Δ°F"),
    "delta_degf": ("degree_fahrenheit", "Δ°F"),
    "delta-degf": ("degree_fahrenheit", "Δ°F"),
    "°f_delta": ("degree_fahrenheit", "Δ°F"),
    "degf_delta": ("degree_fahrenheit", "Δ°F"),
    "δk": ("kelvin", "ΔK"),
    "Δk": ("kelvin", "ΔK"),
    "dk": ("kelvin", "ΔK"),
    "delta_k": ("kelvin", "ΔK"),
    "delta-k": ("kelvin", "ΔK"),
    "delta k": ("kelvin", "ΔK"),
    "k_delta": ("kelvin", "ΔK"),
    "δ°r": ("degree_rankine", "Δ°R"),
    "Δ°r": ("degree_rankine", "Δ°R"),
    "delta_r": ("degree_rankine", "Δ°R"),
    "delta-r": ("degree_rankine", "Δ°R"),
    "delta_degr": ("degree_rankine", "Δ°R"),
}

# Gauge & explicit absolute pressure tokens
_GAUGE_PRESSURE_KEYS: frozenset[str] = frozenset({"psig", "barg", "kpag"})
_ABS_PRESSURE_ALIASES: dict[str, tuple[str, str]] = {
    "psia": ("psi", "pressure"),
    "bara": ("bar", "pressure"),
    "kpaa": ("kilopascal", "pressure"),
}

# Explicit regional/customary defaults with mandatory disambiguation notices
_REGIONAL_DEFAULTS: dict[str, tuple[str, str, str]] = {
    "fl oz": (
        "volume",
        "fluid_ounce_us",
        "Defaulted 'fl oz' to US customary fluid ounce (fl oz US); specify 'fluid_ounce_uk' for Imperial.",
    ),
    "fl_oz": (
        "volume",
        "fluid_ounce_us",
        "Defaulted 'fl_oz' to US customary fluid ounce (fl oz US); specify 'fluid_ounce_uk' for Imperial.",
    ),
    "floz": (
        "volume",
        "fluid_ounce_us",
        "Defaulted 'floz' to US customary fluid ounce (fl oz US); specify 'fluid_ounce_uk' for Imperial.",
    ),
    "fl. oz": (
        "volume",
        "fluid_ounce_us",
        "Defaulted 'fl. oz' to US customary fluid ounce (fl oz US); specify 'fluid_ounce_uk' for Imperial.",
    ),
    "fl. oz.": (
        "volume",
        "fluid_ounce_us",
        "Defaulted 'fl. oz.' to US customary fluid ounce (fl oz US); specify 'fluid_ounce_uk' for Imperial.",
    ),
    "fl oz (uk)": ("volume", "fluid_ounce_uk", ""),
    "fl oz uk": ("volume", "fluid_ounce_uk", ""),
    "fl oz (us)": ("volume", "fluid_ounce_us", ""),
    "fl oz us": ("volume", "fluid_ounce_us", ""),
    "ton": (
        "weight",
        "short_ton",
        "Defaulted 'ton' to US short ton (2000 lb); specify 'tonne'/'ton_metric' (1000 kg) or 'long_ton' (2240 lb) if needed.",
    ),
    "ton us": ("weight", "short_ton", ""),
    "ton (us)": ("weight", "short_ton", ""),
    "ton uk": ("weight", "long_ton", ""),
    "ton (uk)": ("weight", "long_ton", ""),
    "gal": (
        "volume",
        "gallon_us",
        "Defaulted 'gal' to US liquid gallon (3.785411784 L); specify 'gallon_uk' for Imperial gallon or 'Gal' (capital G) for acceleration.",
    ),
    "gal us": ("volume", "gallon_us", ""),
    "gal (us)": ("volume", "gallon_us", ""),
    "gal uk": ("volume", "gallon_uk", ""),
    "gal (uk)": ("volume", "gallon_uk", ""),
    "btu": (
        "energy",
        "btu_it",
        "Defaulted 'BTU' to International Table BTU (1055.05585262 J); specify 'btu_th' for thermochemical BTU.",
    ),
    "oz": (
        "weight",
        "ounce",
        "Defaulted 'oz' to avoirdupois mass ounce; specify 'fl oz' for US fluid ounce or 'troy_ounce' for precious metals.",
    ),
    "mpg": (
        "fuel-economy",
        "miles_per_gallon_us",
        "Defaulted 'mpg' to US miles per gallon (mpg US); specify 'miles_per_gallon_uk' for Imperial mpg.",
    ),
}

# Exponent/superscript replacements for common ASCII unit expressions
_SUPERSCRIPT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\^3\b"), "³"),
    (re.compile(r"\^2\b"), "²"),
    (re.compile(r"\^-1\b"), "⁻¹"),
    (re.compile(r"\^-2\b"), "⁻²"),
    (re.compile(r"\^-3\b"), "⁻³"),
    (re.compile(r"(?<=[A-Za-zµΩ°])3(?=$|[/·\s])"), "³"),
    (re.compile(r"(?<=[A-Za-zµΩ°])2(?=$|[/·\s])"), "²"),
)

_UNICODE_TRANS = str.maketrans(
    {
        "\u03bc": "\u00b5",  # Greek small letter mu μ -> Micro sign µ
        "\u2126": "\u03a9",  # Ohm sign Ω -> Greek capital omega Ω
        "\u2212": "-",       # Unicode minus − -> ASCII hyphen-minus
        "\u22c5": "\u00b7",  # Dot operator ⋅ -> Middle dot ·
        "\u2219": "\u00b7",  # Bullet operator ∙ -> Middle dot ·
        "\u00ba": "\u00b0",  # Masculine ordinal º -> Degree sign °
    }
)


@dataclass(frozen=True)
class NormalizedToken:
    """Result of deterministic unit token normalization."""

    raw: str
    canonical: str
    forced_category: str | None = None
    forced_unit_key: str | None = None
    is_si_case_sensitive: bool = False
    is_gauge_pressure: bool = False
    is_delta_temperature: bool = False
    disambiguation: str | None = None


def canonicalize_unicode(token: str) -> str:
    """Canonicalize metrology Unicode characters (μ->µ, Ω->Ω, −->-, ⋅->·, º->°)."""
    cleaned = token.strip().translate(_UNICODE_TRANS)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def normalize_superscripts(token: str) -> str:
    """Convert ASCII exponent shorthand (m^3, m3, m/s2, s^-1) to Unicode superscripts."""
    # Skip tokens that are pure numbers or contain base-N patterns like base-2 / base-32
    if re.fullmatch(r"base[-_\s]?\d+", token, flags=re.IGNORECASE):
        return token
    out = token
    for pat, repl in _SUPERSCRIPT_PATTERNS:
        out = pat.sub(repl, out)
    return out


def normalize_unit_token(token: str, category_slug: str | None = None) -> NormalizedToken:
    """Deterministically normalize a unit token before SQLite lookup.

    Preserves SI prefix case distinctions (``m`` vs ``M``, ``p`` vs ``P``, ``C`` = Coulomb,
    ``Gal`` = Galileo) while normalizing Unicode, ASCII micro prefixes, superscripts,
    delta temperature scales, gauge/absolute pressure, and customary defaults.
    """
    raw = token.strip()
    if not raw:
        return NormalizedToken(raw="", canonical="")

    canon = canonicalize_unicode(raw)
    low = canon.lower()

    # 1. Explicit bare uppercase "C" is SI Coulomb (charge), NEVER Celsius
    if canon == "C" and category_slug not in ("temperature", "temperature-interval"):
        return NormalizedToken(
            raw=raw,
            canonical="C",
            forced_category="charge" if category_slug is None else category_slug,
            forced_unit_key="coulomb" if category_slug is None else None,
            is_si_case_sensitive=True,
        )

    # 2. Explicit bare uppercase "Gal" is CGS acceleration (Galileo), not gallon
    if canon == "Gal" and category_slug in (None, "acceleration"):
        return NormalizedToken(
            raw=raw,
            canonical="Gal",
            forced_category="acceleration",
            forced_unit_key="gal",
            is_si_case_sensitive=True,
        )

    # 3. Whole-token-anchored ASCII micro prefix (uF -> µF, um -> µm, us -> µs)
    m_micro = _ASCII_MICRO_RE.match(canon)
    if m_micro:
        suffix = m_micro.group(1)
        if suffix == "ohm":
            canon = "µΩ"
        else:
            canon = f"µ{suffix}"
        return NormalizedToken(
            raw=raw,
            canonical=canon,
            is_si_case_sensitive=True,
        )

    # 4. Explicit temperature-interval (delta) tokens (Δ°C, dC, delta_C, degC_delta, etc.)
    if low in _DELTA_TEMP_MAP or canon in _DELTA_TEMP_MAP:
        delta_key, _ = _DELTA_TEMP_MAP.get(canon) or _DELTA_TEMP_MAP[low]
        return NormalizedToken(
            raw=raw,
            canonical=delta_key,
            forced_category="temperature-interval",
            forced_unit_key=delta_key,
            is_delta_temperature=True,
        )

    # 5. Gauge pressure tokens (psig, barg, kPag)
    if low in _GAUGE_PRESSURE_KEYS:
        return NormalizedToken(
            raw=raw,
            canonical=low,
            forced_category="pressure",
            forced_unit_key=low,
            is_gauge_pressure=True,
        )

    # 6. Explicit absolute pressure aliases (psia, bara, kPaa)
    if low in _ABS_PRESSURE_ALIASES:
        u_key, c_slug = _ABS_PRESSURE_ALIASES[low]
        return NormalizedToken(
            raw=raw,
            canonical=u_key,
            forced_category=c_slug,
            forced_unit_key=u_key,
        )

    # 7. Regional & customary defaults (only when category is not explicitly overriding)
    if low in _REGIONAL_DEFAULTS:
        def_cat, def_key, notice = _REGIONAL_DEFAULTS[low]
        if category_slug is None or category_slug == def_cat:
            return NormalizedToken(
                raw=raw,
                canonical=def_key,
                forced_category=def_cat,
                forced_unit_key=def_key,
                disambiguation=notice or None,
            )

    # 8. Cubic / square English shorthands
    if low in ("cu m", "cum", "cbm"):
        return NormalizedToken(raw=raw, canonical="m³")
    if low in ("cu ft", "cuft", "cft"):
        return NormalizedToken(raw=raw, canonical="ft³")
    if low in ("cu in", "cuin"):
        return NormalizedToken(raw=raw, canonical="in³")
    if low in ("sq m", "sqm"):
        return NormalizedToken(raw=raw, canonical="m²")
    if low in ("sq ft", "sqft"):
        return NormalizedToken(raw=raw, canonical="ft²")
    if low in ("sq in", "sqin"):
        return NormalizedToken(raw=raw, canonical="in²")

    # 9. Superscript normalization (m^3 -> m³, m3 -> m³, m/s2 -> m/s²)
    sup = normalize_superscripts(canon)
    is_si_cs = bool(_SI_CASE_SENSITIVE_RE.match(sup))
    return NormalizedToken(
        raw=raw,
        canonical=sup,
        is_si_case_sensitive=is_si_cs,
    )


def build_gauge_disambiguation_notice(
    from_unit_key: str,
    to_unit_key: str,
    from_raw: str,
    to_raw: str,
) -> str | None:
    """Return a mandatory notice when converting between gauge and bare pressure units."""
    from_gauge = from_unit_key in _GAUGE_PRESSURE_KEYS
    to_gauge = to_unit_key in _GAUGE_PRESSURE_KEYS
    if from_gauge == to_gauge:
        return None
    bare_abs = (to_raw if from_gauge else from_raw).strip()
    if bare_abs.lower() in _ABS_PRESSURE_ALIASES:
        return (
            "Converted using standard atmosphere (101,325 Pa = 1.01325 bar = 14.695949 psi) "
            "between gauge and absolute pressure."
        )
    return (
        "Assumed 101,325 Pa standard atmosphere; bare pressure unit "
        f"'{bare_abs}' treated as absolute. Use 'barg'/'psig'/'kPag' for gauge."
    )

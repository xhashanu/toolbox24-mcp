"""Exact SI unit conversion engine backed by ToolBox24's exported unit registry."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from decimal import Decimal, getcontext
from fractions import Fraction
from importlib import resources
from typing import Any

# High-precision decimal context for exact formatting
getcontext().prec = 60

_REGISTRY: dict[str, dict[str, Any]] | None = None
_EXACT_SYMBOL_INDEX: dict[str, list[tuple[str, str]]] | None = None
_UNIT_INDEX: dict[str, list[tuple[str, str]]] | None = None


@dataclass(frozen=True)
class ConversionOutcome:
    ok: bool
    error: str | None = None
    value: float = 0.0
    value_exact: str = ""
    from_symbol: str = ""
    to_symbol: str = ""
    quantity_name: str = ""
    dimension_vector: str = ""
    si_unit: str = ""
    si_value: float = 0.0
    exact_factor: str = ""
    offset: float = 0.0
    equation: str = ""
    canonical_slug: str = ""


def load_registry() -> dict[str, dict[str, Any]]:
    """Load and cache the bundled units.json registry."""
    global _REGISTRY, _EXACT_SYMBOL_INDEX, _UNIT_INDEX
    if _REGISTRY is not None:
        return _REGISTRY

    data_file = resources.files("toolbox24_mcp.data").joinpath("units.json")
    _REGISTRY = json.loads(data_file.read_text(encoding="utf-8"))

    exact_index: dict[str, list[tuple[str, str]]] = {}
    index: dict[str, list[tuple[str, str]]] = {}
    for q_key, q_data in _REGISTRY.items():
        for u_key, u_data in q_data["units"].items():
            pair = (q_key, u_key)
            sym = u_data["symbol"].strip()
            if sym:
                sym_bucket = exact_index.setdefault(sym, [])
                if pair not in sym_bucket:
                    sym_bucket.append(pair)

            tokens = set(u_data.get("aliases", []))
            tokens.add(u_key.lower())
            tokens.add(sym.lower())
            tokens.add(u_data["name"].lower())
            for tok in tokens:
                tok_clean = tok.strip().lower()
                if not tok_clean:
                    continue
                bucket = index.setdefault(tok_clean, [])
                if pair not in bucket:
                    bucket.append(pair)
    _EXACT_SYMBOL_INDEX = exact_index
    _UNIT_INDEX = index
    return _REGISTRY


def _parse_number(raw: str) -> Fraction:
    """Parse an integer, decimal, scientific string, or rational 'a/b' into an exact Fraction."""
    raw = raw.strip()
    if "/" in raw:
        num, den = raw.split("/", 1)
        return Fraction(num.strip()) / Fraction(den.strip())
    return Fraction(Decimal(raw))


def _fraction_to_decimal_str(frac: Fraction, max_sigfigs: int = 15) -> str:
    """Convert an exact Fraction to a clean decimal or scientific notation string."""
    if frac == 0:
        return "0"
    dec = Decimal(frac.numerator) / Decimal(frac.denominator)
    abs_dec = abs(dec)

    # Use scientific notation below 1e-4 or >= 1e6 (never truncate small values to 0)
    if abs_dec < Decimal("1e-4") or abs_dec >= Decimal("1e6"):
        return f"{dec:.{max_sigfigs - 1}e}".replace("e+0", "e+").replace("e-0", "e-")

    # Otherwise strip trailing zeros cleanly
    quantized = f"{dec:.{max_sigfigs}g}"
    return quantized


def _resolve_quantity(quantity: str) -> str | None:
    reg = load_registry()
    clean = quantity.strip().lower().replace("-", "_").replace(" ", "_")
    if clean in reg:
        return clean
    for q_key, q_data in reg.items():
        if q_data.get("title", "").lower() == quantity.strip().lower():
            return q_key
    return None


def _resolve_unit_in_quantity(q_key: str, token: str) -> str | None:
    reg = load_registry()
    units = reg[q_key]["units"]
    raw = token.strip()
    # 1. Case-sensitive symbol match first (SI prefixes: mJ != MJ)
    for u_key, u_data in units.items():
        if raw == u_data["symbol"].strip():
            return u_key
    # 2. Exact key or case-insensitive fallback
    clean = raw.lower()
    if clean in units:
        return clean
    clean_underscore = clean.replace("-", "_").replace(" ", "_")
    if clean_underscore in units:
        return clean_underscore
    for u_key, u_data in units.items():
        if clean == u_data["symbol"].lower() or clean == u_data["name"].lower():
            return u_key
        if clean in (a.lower() for a in u_data.get("aliases", [])):
            return u_key
    return None


def _lookup_unit(token: str) -> list[tuple[str, str]]:
    assert _EXACT_SYMBOL_INDEX is not None and _UNIT_INDEX is not None
    raw = token.strip()
    if raw in _EXACT_SYMBOL_INDEX:
        return _EXACT_SYMBOL_INDEX[raw]
    return _UNIT_INDEX.get(raw.lower(), [])


def convert(
    value: float,
    from_unit: str,
    to_unit: str,
    quantity: str | None = None,
) -> ConversionOutcome:
    """Convert a numeric value between compatible physical units via coherent SI base units."""
    if not math.isfinite(value):
        return ConversionOutcome(ok=False, error=f"Input value must be finite, got {value!r}")

    reg = load_registry()
    assert _UNIT_INDEX is not None

    resolved_q: str | None = None
    from_key: str | None = None
    to_key: str | None = None

    if quantity is not None:
        resolved_q = _resolve_quantity(quantity)
        if resolved_q is None:
            return ConversionOutcome(
                ok=False,
                error=f"Unknown physical quantity {quantity!r}. Call list_quantities to inspect valid quantities.",
            )
        from_key = _resolve_unit_in_quantity(resolved_q, from_unit)
        to_key = _resolve_unit_in_quantity(resolved_q, to_unit)
        if from_key is None:
            return ConversionOutcome(
                ok=False,
                error=f"Unit {from_unit!r} is not in quantity {resolved_q!r}.",
            )
        if to_key is None:
            return ConversionOutcome(
                ok=False,
                error=f"Unit {to_unit!r} is not in quantity {resolved_q!r}.",
            )
    else:
        from_matches = _lookup_unit(from_unit)
        to_matches = _lookup_unit(to_unit)

        if not from_matches:
            return ConversionOutcome(ok=False, error=f"Unknown source unit {from_unit!r}.")
        if not to_matches:
            return ConversionOutcome(ok=False, error=f"Unknown target unit {to_unit!r}.")

        from_by_q = {q: u for q, u in from_matches}
        to_by_q = {q: u for q, u in to_matches}
        common_qs = sorted(set(from_by_q) & set(to_by_q))

        if not common_qs:
            from_qs = sorted(from_by_q)
            to_qs = sorted(to_by_q)
            return ConversionOutcome(
                ok=False,
                error=(
                    f"Dimensional mismatch: {from_unit!r} belongs to {from_qs}, "
                    f"while {to_unit!r} belongs to {to_qs}."
                ),
            )
        if len(common_qs) > 1:
            return ConversionOutcome(
                ok=False,
                error=(
                    f"Ambiguous unit pair ({from_unit!r} -> {to_unit!r}) matches multiple quantities: "
                    f"{common_qs}. Specify the 'quantity' parameter to disambiguate."
                ),
            )

        resolved_q = common_qs[0]
        from_key = from_by_q[resolved_q]
        to_key = to_by_q[resolved_q]

    q_data = reg[resolved_q]
    u_from = q_data["units"][from_key]
    u_to = q_data["units"][to_key]

    f_from = _parse_number(u_from["factor"])
    o_from = _parse_number(u_from.get("offset", "0"))
    f_to = _parse_number(u_to["factor"])
    o_to = _parse_number(u_to.get("offset", "0"))

    val_frac = Fraction(Decimal(str(value)))
    si_frac = (val_frac + o_from) * f_from
    out_frac = (si_frac / f_to) - o_to

    si_float = float(si_frac)
    out_float = float(out_frac)
    out_exact = _fraction_to_decimal_str(out_frac)
    si_str = _fraction_to_decimal_str(si_frac)

    si_unit = q_data["coherent_si_unit"]
    from_sym = u_from["symbol"]
    to_sym = u_to["symbol"]

    if o_from == 0 and o_to == 0:
        equation = (
            f"{value} {from_sym} × {u_from['factor']} {si_unit}/{from_sym} = {si_str} {si_unit}; "
            f"{si_str} {si_unit} ÷ {u_to['factor']} {si_unit}/{to_sym} = {out_exact} {to_sym}"
        )
    else:
        equation = (
            f"({value} + {u_from['offset']}) × ({u_from['factor']}) = {si_str} {si_unit}; "
            f"({si_str} ÷ ({u_to['factor']})) - {u_to['offset']} = {out_exact} {to_sym}"
        )

    return ConversionOutcome(
        ok=True,
        value=out_float,
        value_exact=out_exact,
        from_symbol=from_sym,
        to_symbol=to_sym,
        quantity_name=resolved_q,
        dimension_vector=q_data["dimension_vector"],
        si_unit=si_unit,
        si_value=si_float,
        exact_factor=u_from["factor"],
        offset=float(o_from),
        equation=equation,
        canonical_slug=q_data["canonical_slug"],
    )

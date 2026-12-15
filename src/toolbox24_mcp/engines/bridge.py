"""Pure-Python executor for ToolBox24 Multi-Variable Engineering Bridges.

Matches ``themes/albari/views/partials/engineering_bridge.php`` and
``app/helpers/EngineeringBridge.php`` across all 78 active category-coupled bridges.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.diagnostics import evaluate_bridge
from toolbox24_mcp.engines.units import convert_to_base_unit, parse_number

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

_SUPERSCRIPTS = str.maketrans(
    {
        "0": "⁰",
        "1": "¹",
        "2": "²",
        "3": "³",
        "4": "⁴",
        "5": "⁵",
        "6": "⁶",
        "7": "⁷",
        "8": "⁸",
        "9": "⁹",
        "-": "⁻",
        "+": "⁺",
    }
)


def _get_default_index() -> CatalogIndex:
    from toolbox24_mcp.index.search import CatalogIndex

    return CatalogIndex()


def _snap_to_exact(val: float) -> float:
    """Match PHP/JS ``snapToExact`` for clean decimal display without binary artifacts."""
    if not math.isfinite(val) or val == 0.0:
        return 0.0
    if abs(val) < 1e-4:
        return float(f"{val:.12g}")
    nearest_int = round(val)
    if abs(val - nearest_int) < 1e-8:
        return float(nearest_int)
    for decimals in range(1, 10):
        rounded = round(val, decimals)
        if abs(val - rounded) < 1e-11:
            return rounded
    return val


def format_bridge_value(val: float, precision: int = 4) -> str:
    """Format engineering bridge output matching PHP ``$format_scientific``."""
    if not math.isfinite(val) or val == 0.0:
        return "0"
    val = _snap_to_exact(val)
    if val == 0.0:
        return "0"
    abs_val = abs(val)
    if abs_val < 1e-4 or abs_val >= 1e7:
        exp = math.floor(math.log10(abs_val))
        mantissa = val / (10.0**exp)
        if abs(mantissa) >= 10.0:
            exp += 1
            mantissa /= 10.0
        elif abs(mantissa) < 1.0:
            exp -= 1
            mantissa *= 10.0
        exp_str = str(exp).translate(_SUPERSCRIPTS)
        formatted_mantissa = f"{mantissa:.{precision}f}"
        if "." in formatted_mantissa:
            formatted_mantissa = formatted_mantissa.rstrip("0").rstrip(".")
        return f"{formatted_mantissa} × 10{exp_str}"

    effective_prec = precision
    if abs_val < 1.0:
        leading_zeros = math.floor(-math.log10(abs_val))
        effective_prec = max(precision, leading_zeros + precision)

    s = f"{val:.{min(effective_prec, 8)}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def execute_bridge(
    bridge_id: str,
    params: dict[str, Any],
    index: CatalogIndex | None = None,
) -> dict[str, Any]:
    """Execute a Multi-Variable Engineering Bridge calculation.

    ``bridge_id`` accepts ``"bridge:<engine_id>"``, ``"<engine_id>"``, or a category slug.
    """
    idx = index if index is not None else _get_default_index()
    cfg = idx.get_bridge_config(bridge_id)
    if cfg is None:
        raise ToolError(f"Unknown engineering bridge: {bridge_id!r}.")

    category_slug = str(cfg["category_slug"])
    resolved_bridge_id = str(cfg.get("bridge_id") or cfg.get("engine_id") or bridge_id.removeprefix("bridge:"))

    # Extract input amount (supports value / amount / input)
    raw_value: Any = None
    for key in ("value", "amount", "input"):
        if key in params and params[key] is not None:
            raw_value = params[key]
            break
    if raw_value is None:
        raise ToolError("Missing required parameter 'value' (or 'amount' / 'input').")

    raw_num = float(parse_number(raw_value))
    if not math.isfinite(raw_num):
        raise ToolError("Input parameter 'value' must be a finite number.")
    input_unit = params.get("input_unit")
    if input_unit is not None:
        input_unit = str(input_unit).strip() or None

    # Normalize input into category.base_unit_key (matches PHP engineering_bridge.php)
    val_in_base, from_symbol = convert_to_base_unit(raw_value, input_unit, category_slug, idx)

    # Resolve preset or custom parameter
    presets = cfg.get("presets", {})
    default_preset_key = str(cfg.get("default_preset_key") or next(iter(presets), ""))
    preset_key = str(params.get("preset") or default_preset_key)

    custom_value = params.get("custom_value")
    if custom_value is not None:
        preset_val = float(parse_number(custom_value))
        if not math.isfinite(preset_val):
            raise ToolError("Input parameter 'custom_value' must be a finite number.")
        preset_key = "custom"
        preset_item = presets.get("custom", {})
        preset_label = str(preset_item.get("label") or "Custom Parameter")
    else:
        if preset_key == "custom":
            raise ToolError(
                f"Bridge '{resolved_bridge_id}' requires 'custom_value' ({cfg.get('preset_unit') or 'SI'}) when preset='custom'."
            )
        if preset_key not in presets:
            raise ToolError(
                f"Unknown preset {preset_key!r} for bridge '{resolved_bridge_id}'. "
                f"Available presets: {sorted(presets.keys())}."
            )
        preset_item = presets[preset_key]
        preset_val = float(preset_item["value"])
        preset_label = str(preset_item.get("label") or preset_key)

    direction = str(params.get("direction") or "forward").strip().lower()
    if direction not in ("forward", "reverse"):
        raise ToolError(f"Invalid direction {direction!r}; expected 'forward' or 'reverse'.")
    if direction == "reverse" and not cfg.get("allow_reverse", False):
        raise ToolError(f"Bridge '{resolved_bridge_id}' does not support reverse direction.")

    op = str(cfg.get("operation") or "divide")
    constant_value = float(cfg.get("constant_value", 1.0))
    if constant_value == 0.0:
        constant_value = 1.0

    # Young-Laplace capillary contact angle support (ΔP = 2 * γ * cos(θ) / r)
    contact_angle_deg: float | None = None
    cos_theta: float | None = None
    if resolved_bridge_id == "surface_tension_capillary_pressure":
        raw_theta = params.get("contact_angle_deg", 0.0)
        contact_angle_deg = float(parse_number(raw_theta))
        if not (0.0 <= contact_angle_deg <= 180.0):
            raise ToolError("contact_angle_deg must be in [0, 180] degrees.")
        cos_theta = math.cos(math.radians(contact_angle_deg))
        if abs(cos_theta) < 1e-15:
            cos_theta = 0.0
        constant_value = constant_value * cos_theta

    # Execute governing equation in base units (100% parity with engineering_bridge.php)
    if direction == "reverse":
        if op == "divide":
            target_si = val_in_base * preset_val * constant_value
        elif op == "multiply":
            if preset_val == 0.0:
                raise ToolError("Division by zero: preset value must be non-zero.")
            target_si = (val_in_base / preset_val) * constant_value
        elif op == "inverse_divide":
            if val_in_base == 0.0:
                raise ToolError("Division by zero: input value in base unit must be non-zero.")
            target_si = (preset_val / val_in_base) * constant_value
        else:
            target_si = val_in_base * preset_val * constant_value
    else:
        if op == "divide":
            if preset_val == 0.0:
                raise ToolError("Division by zero: preset value must be non-zero.")
            target_si = (val_in_base / preset_val) * constant_value
        elif op == "multiply":
            target_si = val_in_base * preset_val * constant_value
        elif op == "inverse_divide":
            if val_in_base == 0.0:
                raise ToolError("Division by zero: input value in base unit must be non-zero.")
            target_si = (preset_val / val_in_base) * constant_value
        else:
            if preset_val == 0.0:
                raise ToolError("Division by zero: preset value must be non-zero.")
            target_si = (val_in_base / preset_val) * constant_value

    outputs_cfg = cfg.get("outputs", {})
    outputs: dict[str, dict[str, Any]] = {}
    for out_key, out_info in outputs_cfg.items():
        raw_out = target_si * float(out_info["factor_from_si"])
        prec = int(out_info.get("precision", 4))
        outputs[out_key] = {
            "value": raw_out,
            "formatted": format_bridge_value(raw_out, prec),
            "symbol": str(out_info["symbol"]),
            "name": str(out_info["name"]),
            "badge": str(out_info.get("badge", "")),
        }

    primary_key = str(cfg.get("primary_output_key") or next(iter(outputs), ""))
    primary_card = outputs.get(primary_key) or (next(iter(outputs.values())) if outputs else None)
    primary_value = primary_card["value"] if primary_card else target_si
    primary_formatted = primary_card["formatted"] if primary_card else format_bridge_value(target_si, 4)
    primary_symbol = str(cfg.get("primary_output_symbol") or (primary_card["symbol"] if primary_card else ""))

    governing_law = str(
        cfg.get("governing_law_reverse")
        if direction == "reverse"
        else cfg.get("governing_law_forward", "")
    )
    input_base_unit = str(cfg.get("input_base_unit") or from_symbol)
    output_base_unit = str(cfg.get("output_base_unit") or primary_symbol)
    preset_unit = str(cfg.get("preset_unit") or "")

    # 4-step derivation proof matching engineering_bridge.php
    input_var = str(cfg.get("input_var") or "x")
    preset_var = str(cfg.get("preset_var") or "p")
    const_sym = cfg.get("constant_symbol")
    const_unit = str(cfg.get("constant_unit") or "")

    step1 = (
        f"1. Normalize Input: {input_var} = {format_bridge_value(raw_num, 4)} {from_symbol} "
        f"-> {format_bridge_value(val_in_base, 8)} {input_base_unit}"
    )
    step2 = (
        f"2. Apply Engineering Parameter ({preset_var}): {preset_label} "
        f"= {format_bridge_value(preset_val, 4)} {preset_unit}".strip()
    )
    if const_sym:
        op_sym = "÷" if ((op == "divide" and direction == "forward") or (op == "multiply" and direction == "reverse")) else "×"
        step3 = (
            f"3. Execute Governing Law: {governing_law} = "
            f"({format_bridge_value(val_in_base, 6)} {input_base_unit}) {op_sym} "
            f"({format_bridge_value(preset_val, 4)} {preset_unit}) × "
            f"({format_bridge_value(constant_value, 4)} {const_unit}) = "
            f"{format_bridge_value(target_si, 6)} {output_base_unit}"
        )
    elif op == "inverse_divide":
        step3 = (
            f"3. Execute Governing Law: {governing_law} = "
            f"({format_bridge_value(preset_val, 4)} {preset_unit}) ÷ "
            f"({format_bridge_value(val_in_base, 6)} {input_base_unit}) = "
            f"{format_bridge_value(target_si, 6)} {output_base_unit}"
        )
    else:
        op_sym = "÷" if ((op == "divide" and direction == "forward") or (op == "multiply" and direction == "reverse")) else "×"
        step3 = (
            f"3. Execute Governing Law: {governing_law} = "
            f"({format_bridge_value(val_in_base, 6)} {input_base_unit}) {op_sym} "
            f"({format_bridge_value(preset_val, 4)} {preset_unit}) = "
            f"{format_bridge_value(target_si, 6)} {output_base_unit}"
        )

    step4_items = [
        f"{card['symbol']}: {format_bridge_value(target_si, 6)} × "
        f"{format_bridge_value(float(outputs_cfg[k]['factor_from_si']), 4)} = "
        f"{card['formatted']} {card['symbol']}"
        for k, card in outputs.items()
    ]
    step4 = "4. Convert to Standard Engineering Units: " + "; ".join(step4_items)

    diag = evaluate_bridge(
        category_slug=category_slug,
        bridge_id=resolved_bridge_id,
        val_in_base=val_in_base,
        target_si=target_si,
        preset_val=preset_val,
    )
    if contact_angle_deg is not None and cos_theta is not None:
        if contact_angle_deg > 90.0:
            diag["status"] = "WARN" if diag["status"] == "OK" else diag["status"]
            diag["regime"] = "hydrophobic_capillary_depression"
            diag["warnings"].append(
                f"Contact angle ({contact_angle_deg:.1f}° > 90°) produces negative capillary pressure (capillary depression)."
            )
        elif contact_angle_deg == 90.0:
            diag["status"] = "WARN" if diag["status"] == "OK" else diag["status"]
            diag["regime"] = "neutral_wetting_zero_meniscus"
            diag["warnings"].append("Contact angle = 90° yields zero net capillary meniscus pressure (cos 90° = 0).")

    tool_rec = idx.get_tool_record(f"bridge:{resolved_bridge_id}")
    domain_std = str((tool_rec or {}).get("iso_standard") or cfg.get("iso_standard") or "ISO 80000")
    citation: dict[str, str] = {
        "standard": domain_std,
        "canonical_url": f"https://www.toolbox24.org/{category_slug}",
    }
    if "NIST" in domain_std:
        citation["nist_reference"] = "NIST SP 811"
    if "CODATA" in domain_std:
        citation["codata_version"] = "2022"

    out_payload: dict[str, Any] = {
        "bridge_id": resolved_bridge_id,
        "category": category_slug,
        "title": str(cfg.get("title") or resolved_bridge_id),
        "primary_value": primary_value,
        "primary_value_formatted": primary_formatted,
        "primary_symbol": primary_symbol,
        "outputs": outputs,
        "governing_law": governing_law,
        "direction": direction,
        "input_value": raw_num,
        "input_symbol": from_symbol,
        "val_in_base": val_in_base,
        "preset_key": preset_key,
        "preset_label": preset_label,
        "preset_value": preset_val,
        "preset_unit": preset_unit,
        "target_si": target_si,
        "derivation_steps": [step1, step2, step3, step4],
        "diagnostics": diag,
        "citation": citation,
        "canonical_url": f"https://www.toolbox24.org/{category_slug}",
    }
    if contact_angle_deg is not None:
        out_payload["contact_angle_deg"] = contact_angle_deg
        out_payload["cos_contact_angle"] = round(cos_theta or 0.0, 6)
    return out_payload

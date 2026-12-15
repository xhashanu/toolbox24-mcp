"""Deterministic, offline natural-language computational planner & orchestrator (`smart_solve`)."""

from __future__ import annotations

import importlib
import math
import re
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.schema_validator import validate_tool_params

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

# Matches numeric values followed by a unit expression (supports Unicode/superscripts/slashes)
_QTY_RE = re.compile(
    r"(?P<val>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
    r"(?P<unit>(?:Δ°[CF]|°[CF]|deg[CF]|[A-Za-zµμΩ°%][A-Za-z0-9µμΩ°²³⁴/*·\-]*))",
    re.UNICODE,
)

# Direct conversion request pattern (e.g. "convert 100 psi to bar" or "100 kWh in MJ")
_DIRECT_CONV_RE = re.compile(
    r"(?:convert\s+)?(?P<val>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
    r"(?P<from>[^\s,;]+)\s+(?:to|into|in|->)\s+(?P<to>[^\s,;.!?]+)",
    re.IGNORECASE,
)

_TARGET_UNIT_ALIASES: dict[str, str] = {
    "newtons": "N",
    "newton": "N",
    "n": "N",
    "kilonewtons": "kN",
    "kilonewton": "kN",
    "kn": "kN",
    "pounds-force": "lbf",
    "pound-force": "lbf",
    "lbf": "lbf",
    "pascals": "Pa",
    "pascal": "Pa",
    "pa": "Pa",
    "kilopascals": "kPa",
    "kpa": "kPa",
    "megapascals": "MPa",
    "mpa": "MPa",
    "bar": "bar",
    "bars": "bar",
    "psi": "psi",
    "joules": "J",
    "mj": "MJ",
    "kj": "kJ",
    "kwh": "kWh",
    "watts": "W",
    "kw": "kW",
    "mw": "MW",
    "horsepower": "hp",
    "hp": "hp",
    "meters": "m",
    "m": "m",
    "millimeters": "mm",
    "mm": "mm",
    "inches": "in",
    "inch": "in",
    "in": "in",
}

_ENGINEERING_KEYWORDS = frozenset(
    {
        "reynolds",
        "turbulent",
        "laminar",
        "hydraulic",
        "cylinder",
        "bore",
        "piston",
        "force",
        "torque",
        "darcy",
        "weisbach",
        "head loss",
        "pressure drop",
        "pipe",
        "lmtd",
        "heat exchanger",
        "psychrometric",
        "dew point",
        "wet bulb",
        "mach",
        "isentropic",
        "ohms",
        "voltage drop",
        "awg",
        "steam",
        "sellmeier",
        "arrhenius",
        "wavelength",
    }
)


def _extract_quantities(text: str, index: CatalogIndex) -> list[dict[str, Any]]:
    """Extract numeric quantities with recognized physical units and surrounding context."""
    found: list[dict[str, Any]] = []
    for m in _QTY_RE.finditer(text):
        raw_val = m.group("val")
        raw_unit = m.group("unit").rstrip(".,;:!?)")
        if not raw_unit or raw_unit.lower() in {"to", "in", "into", "of", "and", "or", "is", "at", "by", "on"}:
            continue
        matches = index.resolve_unit_token(raw_unit)
        if not matches:
            # Handle common spoken suffixes
            mapped = _TARGET_UNIT_ALIASES.get(raw_unit.lower())
            if mapped:
                matches = index.resolve_unit_token(mapped)
        if not matches:
            continue
        start = max(0, m.start() - 32)
        end = min(len(text), m.end() + 24)
        context_window = text[start:end].lower()
        found.append(
            {
                "value": float(raw_val),
                "raw_value": raw_val,
                "unit": raw_unit,
                "matches": matches,
                "categories": [u["category_slug"] for u in matches],
                "context": context_window,
            }
        )
    return found


def _extract_requested_targets(text: str, explicit_targets: list[str] | None, index: CatalogIndex) -> list[str]:
    targets: list[str] = []
    if explicit_targets:
        for t in explicit_targets:
            clean = str(t).strip()
            if clean and clean not in targets:
                targets.append(clean)
    # Check phrases like "in newtons, kN and pounds-force"
    m = re.search(r"\b(?:in|to|into)\s+([A-Za-z0-9°µμ/\-\s,]+?)(?:[.?!]|$)", text, re.IGNORECASE)
    if m:
        chunk = m.group(1)
        for part in re.split(r"\s*(?:,|\band\b)\s*", chunk):
            tok = part.strip().lower()
            if not tok:
                continue
            cand = _TARGET_UNIT_ALIASES.get(tok) or part.strip()
            if index.resolve_unit_token(cand) and cand not in targets:
                targets.append(cand)
    return targets


def _convert_qty(val: float, from_unit: str, to_unit: str, category: str | None, index: CatalogIndex) -> float:
    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
    res = units_mod.convert_units(
        value=val,
        from_unit=from_unit,
        to_unit=to_unit,
        category=category,
        precision=12,
        include_proof=False,
        index=index,
    )
    return float(res["value"])


def _convert_output_targets(
    val: float,
    base_unit: str,
    category: str,
    target_units: list[str],
    index: CatalogIndex,
) -> dict[str, Any]:
    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
    converted: dict[str, Any] = {}
    for tu in target_units:
        try:
            res = units_mod.convert_units(
                value=val,
                from_unit=base_unit,
                to_unit=tu,
                category=category,
                precision=8,
                include_proof=False,
                index=index,
            )
            converted[str(res["to_unit"])] = {
                "value": res["value"],
                "value_exact": res["value_exact"],
            }
        except ToolError:
            continue
    return converted


def execute_smart_solve(
    request: str,
    *,
    index: CatalogIndex,
    target_units: list[str] | None = None,
    compact: bool = False,
    active_categories: AbstractSet[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
    transport_mode: str = "stdio",
    disable_network_checkers: bool = False,
) -> dict[str, Any]:
    """Deterministically plan and execute a natural-language scientific/engineering computation."""
    clean_req = request.strip()
    if not clean_req:
        raise ToolError("Parameter 'request' must be a non-empty natural-language calculation request.")

    req_lower = clean_req.lower()
    quantities = _extract_quantities(clean_req, index)
    requested_targets = _extract_requested_targets(clean_req, target_units, index)
    has_eng_keyword = any(kw in req_lower for kw in _ENGINEERING_KEYWORDS)

    # 1. Direct unit conversion intent (when no engineering bridge/calculator cue overrides)
    if not has_eng_keyword:
        dm = _DIRECT_CONV_RE.search(clean_req)
        if dm:
            from_tok = dm.group("from").rstrip(".,;")
            to_tok = dm.group("to").rstrip(".,;")
            pair = index.resolve_unit_pair(from_tok, to_tok)
            if pair["ok"] and pair["matches"]:
                units_mod = importlib.import_module("toolbox24_mcp.engines.units")
                conv = units_mod.convert_units(
                    value=dm.group("val"),
                    from_unit=from_tok,
                    to_unit=to_tok,
                    precision=8,
                    include_proof=not compact,
                    index=index,
                    active_categories=active_categories,
                    inactive_pair_mode=inactive_pair_mode,
                )
                extra_targets = (
                    _convert_output_targets(float(conv["value"]), str(conv["to_unit"]), str(conv["category"]), requested_targets, index)
                    if requested_targets
                    else {}
                )
                return {
                    "success": True,
                    "intent": "unit_conversion",
                    "selected_tool": "convert_units",
                    "plan_steps": [
                        f"Convert {dm.group('val')} {conv['from_unit']} -> {conv['to_unit']} ({conv['category']})."
                    ],
                    "extracted_inputs": {"value": dm.group("val"), "from_unit": conv["from_unit"], "to_unit": conv["to_unit"]},
                    "outputs": {**conv, **({"target_conversions": extra_targets} if extra_targets else {})},
                    "diagnostics": {"status": "OK", "physical_bounds_ok": True, "warnings": [], "recommendations": []},
                    "recommended_next_tools": [],
                    "citation": conv.get("citation", {"canonical_url": "https://www.toolbox24.org"}),
                }

    # 2. Hydraulic cylinder force workflow (Pressure + Bore Diameter -> Area -> Force)
    if ("hydraulic" in req_lower or "cylinder" in req_lower or "piston" in req_lower) and any(
        w in req_lower for w in ("force", "bore", "pressure")
    ):
        pressure_q = next((q for q in quantities if "pressure" in q["categories"]), None)
        length_q = next((q for q in quantities if "length" in q["categories"]), None)
        area_q = next((q for q in quantities if "area" in q["categories"]), None)

        if pressure_q is not None and (length_q is not None or area_q is not None):
            bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
            steps_desc: list[str] = []
            if area_q is not None:
                area_m2 = _convert_qty(area_q["value"], area_q["unit"], "m2", "area", index)
                steps_desc.append(f"Convert piston area {area_q['value']} {area_q['unit']} -> {area_m2:.6g} m²")
            else:
                assert length_q is not None
                diam_m = _convert_qty(length_q["value"], length_q["unit"], "m", "length", index)
                area_m2 = math.pi * (diam_m * 0.5) ** 2
                steps_desc.append(f"Compute bore area A = pi*(D/2)^2 from D={diam_m:.6g} m -> {area_m2:.6g} m²")

            b_res = bridge_mod.execute_bridge(
                "bridge:pressure_hydraulic_force",
                {
                    "value": pressure_q["value"],
                    "input_unit": pressure_q["unit"],
                    "preset": "custom",
                    "custom_value": area_m2,
                },
                index=index,
            )
            steps_desc.append(f"Execute bridge:pressure_hydraulic_force (F = P * A) -> {b_res['primary_value_formatted']} N")

            force_targets = requested_targets or ["N", "kN", "lbf"]
            converted_force = _convert_output_targets(float(b_res["primary_value"]), "N", "force", force_targets, index)
            diag = b_res.get("diagnostics")
            if compact:
                b_res.pop("derivation_steps", None)
            return {
                "success": (diag or {}).get("status") != "FAIL",
                "intent": "engineering_bridge_chain",
                "selected_tool": "bridge:pressure_hydraulic_force",
                "plan_steps": steps_desc,
                "extracted_inputs": {
                    "pressure": f"{pressure_q['value']} {pressure_q['unit']}",
                    "area_m2": area_m2,
                    **({"bore_diameter": f"{length_q['value']} {length_q['unit']}"} if length_q else {}),
                },
                "outputs": {
                    **b_res,
                    "target_conversions": converted_force,
                },
                "diagnostics": diag,
                "recommended_next_tools": ["hydraulic-cylinder-force-calculator", "bridge:force_pressure"],
                "citation": b_res.get("citation", {"canonical_url": "https://www.toolbox24.org/pressure"}),
            }

    # 3. Reynolds number & pipe flow workflow
    if "reynolds" in req_lower:
        diam_q = next((q for q in quantities if "length" in q["categories"]), None)
        vel_q = next((q for q in quantities if "speed" in q["categories"]), None)
        dens_q = next((q for q in quantities if "density" in q["categories"]), None)
        visc_q = next((q for q in quantities if "viscosity-dynamic" in q["categories"]), None)

        calc_params: dict[str, Any] = {
            "density_kg_m3": _convert_qty(dens_q["value"], dens_q["unit"], "kg/m3", "density", index)
            if dens_q
            else 998.2,
            "velocity_m_s": _convert_qty(vel_q["value"], vel_q["unit"], "m/s", "speed", index) if vel_q else 1.0,
            "diameter_m": _convert_qty(diam_q["value"], diam_q["unit"], "m", "length", index) if diam_q else 0.05,
            "viscosity_pa_s": _convert_qty(visc_q["value"], visc_q["unit"], "Pa·s", "viscosity-dynamic", index)
            if visc_q
            else 0.001002,
        }
        phys_mod = importlib.import_module("toolbox24_mcp.engines.calculators.physics")
        out = phys_mod.execute("reynolds-number", calc_params)
        diag = out.pop("diagnostics", None)
        return {
            "success": (diag or {}).get("status") != "FAIL",
            "intent": "scientific_calculator",
            "selected_tool": "reynolds-number-calculator",
            "plan_steps": [
                "Normalize extracted fluid and pipe dimensions to SI (kg/m³, m/s, m, Pa·s).",
                "Execute reynolds-number-calculator (Re = rho * v * D / mu).",
            ],
            "extracted_inputs": calc_params,
            "outputs": out,
            "diagnostics": diag,
            "recommended_next_tools": ["darcy-weisbach-drop", "pipe-schedule-lookup", "fluid-properties-lookup"],
            "citation": {"standard": "ISO 80000 / Colebrook-White", "canonical_url": "https://www.toolbox24.org/calculators"},
        }

    # 4. General semantic catalog discovery & best-effort parameter binding
    search_res = index.search_tools(
        query=clean_req,
        active_categories=active_categories,
        search_mode="semantic",
        limit=5,
    )
    candidates = search_res.get("results", [])
    top_exec = next((c for c in candidates if c.get("execute_via") == "execute_tool"), None)
    if top_exec is not None:
        rec = index.get_tool_record(str(top_exec["tool_id"]))
        if rec is not None:
            if rec["tool_type"] == "bridge" and quantities:
                bridge_cfg = index.get_bridge_config(str(rec["tool_id"]))
                if bridge_cfg:
                    b_cat = str(bridge_cfg["category_slug"])
                    matching_q = next((q for q in quantities if b_cat in q["categories"]), quantities[0])
                    if b_cat in matching_q["categories"]:
                        bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
                        b_res = bridge_mod.execute_bridge(
                            str(rec["tool_id"]),
                            {"value": matching_q["value"], "input_unit": matching_q["unit"]},
                            index=index,
                        )
                        diag = b_res.get("diagnostics")
                        if compact:
                            b_res.pop("derivation_steps", None)
                        return {
                            "success": (diag or {}).get("status") != "FAIL",
                            "intent": "engineering_bridge",
                            "selected_tool": str(rec["tool_id"]),
                            "plan_steps": [f"Matched {rec['tool_id']} and executed with {matching_q['value']} {matching_q['unit']}."],
                            "extracted_inputs": {"value": matching_q["value"], "input_unit": matching_q["unit"]},
                            "outputs": b_res,
                            "diagnostics": diag,
                            "recommended_next_tools": [c["tool_id"] for c in candidates[1:4]],
                            "citation": b_res.get("citation", {"canonical_url": str(rec["canonical_url"])}),
                        }

            # Try binding extracted quantities to calculator schema fields by unit suffix
            schema = rec.get("input_schema") or {}
            props = schema.get("properties") or {}
            bound: dict[str, Any] = {}
            unit_suffix_map = {
                "_m": ("m", "length"),
                "_mm": ("mm", "length"),
                "_m2": ("m2", "area"),
                "_pa": ("Pa", "pressure"),
                "_bar": ("bar", "pressure"),
                "_k": ("K", "temperature"),
                "_c": ("degC", "temperature"),
                "_m_s": ("m/s", "speed"),
                "_kg_m3": ("kg/m3", "density"),
                "_pa_s": ("Pa·s", "viscosity-dynamic"),
                "_kg": ("kg", "weight"),
                "_w": ("W", "power"),
                "_j": ("J", "energy"),
                "_v": ("V", "electric-potential"),
                "_a": ("A", "current"),
                "_s": ("s", "time"),
            }
            used_q: set[int] = set()
            for pname in props:
                for suffix, (u_sym, u_cat) in unit_suffix_map.items():
                    if pname.endswith(suffix):
                        for qi, q in enumerate(quantities):
                            if qi not in used_q and u_cat in q["categories"]:
                                bound[pname] = _convert_qty(q["value"], q["unit"], u_sym, u_cat, index)
                                used_q.add(qi)
                                break
                        if pname in bound:
                            break

            missing_req = [
                rk
                for rk in schema.get("required", [])
                if rk not in bound and "default" not in (props.get(rk) or {})
            ]
            if not missing_req and (bound or not schema.get("required")):
                if disable_network_checkers and rec.get("requires_network"):
                    raise ToolError(f"Network tool '{rec['tool_id']}' is disabled.")
                validate_tool_params(schema, bound, str(rec["tool_id"]))
                mod = importlib.import_module(str(rec["engine_module"]))
                out = mod.execute(
                    str(rec["engine_func"]),
                    bound,
                    context={
                        "tool_id": rec["tool_id"],
                        "canonical_url": rec["canonical_url"],
                        "transport_mode": transport_mode,
                        "disable_network_checkers": disable_network_checkers,
                        "index": index,
                        "active_categories": active_categories,
                        "inactive_pair_mode": inactive_pair_mode,
                    },
                )
                out_dict = dict(out) if isinstance(out, dict) else {"result": out}
                diag = out_dict.pop("diagnostics", None)
                return {
                    "success": (diag or {}).get("status") != "FAIL" if isinstance(diag, dict) else True,
                    "intent": str(rec["tool_type"]),
                    "selected_tool": str(rec["tool_id"]),
                    "plan_steps": [f"Discovered {rec['tool_id']} and bound {len(bound)} extracted parameter(s)."],
                    "extracted_inputs": bound,
                    "outputs": out_dict,
                    "diagnostics": diag,
                    "recommended_next_tools": [c["tool_id"] for c in candidates[1:4]],
                    "citation": {"tool_id": str(rec["tool_id"]), "canonical_url": str(rec["canonical_url"])},
                }

            return {
                "success": False,
                "intent": "needs_parameters",
                "selected_tool": str(rec["tool_id"]),
                "plan_steps": [
                    f"Identified candidate tool '{rec['tool_id']}'; call get_tool_schema(tool_id={rec['tool_id']!r}) and execute_tool."
                ],
                "extracted_inputs": bound,
                "outputs": {
                    "missing_required_parameters": missing_req,
                    "candidate_tools": [c["tool_id"] for c in candidates],
                },
                "diagnostics": {
                    "status": "WARN",
                    "regime": "insufficient_inputs",
                    "physical_bounds_ok": True,
                    "warnings": [f"Could not bind all required parameters for '{rec['tool_id']}': {missing_req}."],
                    "recommendations": [f"Call get_tool_schema(tool_id={rec['tool_id']!r}) to inspect exact parameter names."],
                },
                "recommended_next_tools": [c["tool_id"] for c in candidates],
                "citation": {"tool_id": str(rec["tool_id"]), "canonical_url": str(rec["canonical_url"])},
            }

    return {
        "success": False,
        "intent": "unresolved",
        "selected_tool": None,
        "plan_steps": ["Call search_tools(query=...) or list_categories() to identify the target tool."],
        "extracted_inputs": {
            "quantities": [{"value": q["value"], "unit": q["unit"], "categories": q["categories"]} for q in quantities]
        },
        "outputs": {"candidate_tools": [c["tool_id"] for c in candidates]},
        "diagnostics": {
            "status": "WARN",
            "regime": "no_direct_match",
            "physical_bounds_ok": True,
            "warnings": ["No deterministic calculator or conversion route matched automatically."],
            "recommendations": ["Use search_tools() or convert_units() directly."],
        },
        "recommended_next_tools": [c["tool_id"] for c in candidates],
        "citation": {"canonical_url": "https://www.toolbox24.org"},
    }

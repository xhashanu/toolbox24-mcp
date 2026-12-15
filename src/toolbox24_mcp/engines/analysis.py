"""Uncertainty propagation, sensitivity analysis, and calculation report generation."""

from __future__ import annotations

import importlib
import math
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.schema_validator import validate_tool_params

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

_MAX_SWEEP_POINTS = 50


def _eval_target_tool(
    tool_id: str,
    params: dict[str, Any],
    *,
    index: CatalogIndex,
    disable_network_checkers: bool = True,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    clean_id = tool_id.strip()
    rec = index.get_tool_record(clean_id)
    if rec is None and not clean_id.startswith("bridge:"):
        rec = index.get_tool_record(f"bridge:{clean_id}")
    if rec is not None:
        validate_tool_params(rec.get("input_schema"), params, str(rec["tool_id"]))
    if (rec is not None and rec["tool_type"] == "bridge") or (
        clean_id.startswith("bridge:") and index.get_bridge_config(clean_id) is not None
    ):
        bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
        return bridge_mod.execute_bridge(clean_id, params, index=index), rec
    if rec is None:
        raise ToolError(f"Unknown tool_id {tool_id!r} for analysis.")
    if disable_network_checkers and rec.get("requires_network"):
        raise ToolError(f"Network tool '{rec['tool_id']}' is disabled for analysis.")
    mod = importlib.import_module(str(rec["engine_module"]))
    out = mod.execute(str(rec["engine_func"]), params, context={"tool_id": rec["tool_id"], "index": index})
    if not isinstance(out, dict):
        return {"result": out}, rec
    return dict(out), rec


def _pick_scalar_output(outputs: dict[str, Any], output_key: str | None) -> tuple[str, float]:
    if output_key:
        if output_key not in outputs:
            raise ToolError(f"Output key {output_key!r} not found in tool result keys {sorted(outputs.keys())}.")
        val = outputs[output_key]
        if isinstance(val, dict) and "value" in val:
            val = val["value"]
        return output_key, float(val)

    for preferred in ("primary_value", "result", "reynolds_number", "pressure_drop_pa", "lmtd_k", "heat_duty_w"):
        if preferred in outputs and isinstance(outputs[preferred], (int, float)) and not isinstance(outputs[preferred], bool):
            return preferred, float(outputs[preferred])

    for k, v in outputs.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
            return k, float(v)
    raise ToolError(f"No scalar numeric output found in {sorted(outputs.keys())}; specify output_key.")


def propagate_uncertainty(
    params: dict[str, Any],
    *,
    index: CatalogIndex,
    disable_network_checkers: bool = True,
) -> dict[str, Any]:
    """First-order RSS uncertainty propagation using central finite differences."""
    target_id = str(params.get("target_tool_id") or "").strip()
    if not target_id:
        raise ToolError("Parameter 'target_tool_id' is required.")
    base_params = dict(params.get("base_params") or {})
    tolerances = params.get("tolerances")
    if not isinstance(tolerances, dict) or not tolerances:
        raise ToolError("Parameter 'tolerances' must be a non-empty mapping of input_name -> tolerance.")
    output_key = params.get("output_key")

    base_out, rec = _eval_target_tool(
        target_id, base_params, index=index, disable_network_checkers=disable_network_checkers
    )
    out_name, y0 = _pick_scalar_output(base_out, str(output_key) if output_key else None)

    variance_sum = 0.0
    contributions: list[dict[str, Any]] = []
    for k, raw_tol in tolerances.items():
        if k not in base_params:
            raise ToolError(f"Tolerance parameter {k!r} must be present in 'base_params'.")
        x0 = float(base_params[k])
        if isinstance(raw_tol, dict):
            if "abs" in raw_tol:
                u_x = float(raw_tol["abs"])
            elif "pct" in raw_tol:
                u_x = abs(x0) * (float(raw_tol["pct"]) / 100.0)
            else:
                raise ToolError(f"Tolerance dict for {k!r} must specify 'abs' or 'pct'.")
        else:
            u_x = float(raw_tol)
        if u_x < 0 or not math.isfinite(u_x):
            raise ToolError(f"Tolerance for {k!r} must be finite and >= 0.")

        h = max(abs(x0) * 1e-5, 1e-9)
        p_plus = {**base_params, k: x0 + h}
        p_minus = {**base_params, k: x0 - h}
        out_p, _ = _eval_target_tool(target_id, p_plus, index=index, disable_network_checkers=disable_network_checkers)
        out_m, _ = _eval_target_tool(target_id, p_minus, index=index, disable_network_checkers=disable_network_checkers)
        _, y_p = _pick_scalar_output(out_p, out_name)
        _, y_m = _pick_scalar_output(out_m, out_name)
        deriv = (y_p - y_m) / (2.0 * h)
        comp_var = (deriv * u_x) ** 2
        variance_sum += comp_var
        contributions.append(
            {
                "parameter": k,
                "nominal": x0,
                "standard_uncertainty": u_x,
                "sensitivity_coeff": deriv,
                "variance_contribution": comp_var,
            }
        )

    u_c = math.sqrt(variance_sum)
    for c in contributions:
        c["contribution_pct"] = round((c["variance_contribution"] / variance_sum) * 100.0, 2) if variance_sum > 0 else 0.0

    return {
        "target_tool_id": target_id,
        "output_key": out_name,
        "nominal_value": y0,
        "combined_standard_uncertainty": u_c,
        "expanded_uncertainty_95": 1.96 * u_c,
        "interval_1sigma": [y0 - u_c, y0 + u_c],
        "interval_95": [y0 - 1.96 * u_c, y0 + 1.96 * u_c],
        "relative_uncertainty_pct": (abs(u_c / y0) * 100.0) if y0 != 0 else None,
        "contributions": contributions,
        "formula": rec.get("formula") if rec else None,
    }


def sensitivity_sweep(
    params: dict[str, Any],
    *,
    index: CatalogIndex,
    disable_network_checkers: bool = True,
) -> dict[str, Any]:
    """Evaluate output sensitivity across a sequence of values for one input parameter."""
    target_id = str(params.get("target_tool_id") or "").strip()
    if not target_id:
        raise ToolError("Parameter 'target_tool_id' is required.")
    base_params = dict(params.get("base_params") or {})
    sweep_param = str(params.get("sweep_param") or "").strip()
    values = params.get("values")
    if not sweep_param:
        raise ToolError("Parameter 'sweep_param' is required.")
    if not isinstance(values, list) or not values:
        raise ToolError("Parameter 'values' must be a non-empty list of numeric inputs.")
    if len(values) > _MAX_SWEEP_POINTS:
        raise ToolError(f"Sensitivity sweep supports at most {_MAX_SWEEP_POINTS} points.")
    output_key = params.get("output_key")

    points: list[dict[str, Any]] = []
    out_name = str(output_key) if output_key else ""
    for val in values:
        run_params = {**base_params, sweep_param: val}
        out, _ = _eval_target_tool(target_id, run_params, index=index, disable_network_checkers=disable_network_checkers)
        resolved_key, y_val = _pick_scalar_output(out, out_name or None)
        out_name = resolved_key
        points.append({"input": val, "output": y_val})

    ys = [p["output"] for p in points]
    elasticity = None
    if len(points) >= 2:
        x0, y0 = float(points[0]["input"]), points[0]["output"]
        x1, y1 = float(points[-1]["input"]), points[-1]["output"]
        if x0 != 0 and y0 != 0 and (x1 - x0) != 0:
            elasticity = ((y1 - y0) / y0) / ((x1 - x0) / x0)

    return {
        "target_tool_id": target_id,
        "sweep_param": sweep_param,
        "output_key": out_name,
        "point_count": len(points),
        "min_output": min(ys),
        "max_output": max(ys),
        "mean_output": sum(ys) / len(ys),
        "arc_elasticity": elasticity,
        "points": points,
    }


def generate_calculation_report(
    params: dict[str, Any],
    *,
    index: CatalogIndex,
    disable_network_checkers: bool = True,
) -> dict[str, Any]:
    """Execute a tool and format a reproducible engineering calculation report."""
    target_id = str(params.get("target_tool_id") or "").strip()
    if not target_id:
        raise ToolError("Parameter 'target_tool_id' is required.")
    run_params = dict(params.get("params") or {})
    title = str(params.get("title") or f"Calculation Report: {target_id}")

    out, rec = _eval_target_tool(
        target_id, run_params, index=index, disable_network_checkers=disable_network_checkers
    )
    diag = out.get("diagnostics")
    formula = (rec.get("formula") if rec else None) or out.get("governing_law") or "N/A"
    standard = (rec.get("iso_standard") if rec else None) or "ISO 80000 / NIST SP 811"
    canonical_url = (rec.get("canonical_url") if rec else None) or "https://www.toolbox24.org"

    lines = [
        f"# {title}",
        "",
        f"- **Tool ID:** `{target_id}`",
        f"- **Standard / Reference:** {standard}",
        f"- **Governing Equation:** `{formula}`",
        f"- **Canonical URL:** {canonical_url}",
        "",
        "## Inputs",
    ]
    for k, v in run_params.items():
        lines.append(f"- `{k}`: `{v}`")
    lines.extend(["", "## Computed Outputs"])
    for k, v in out.items():
        if k in ("diagnostics", "citation", "derivation_steps"):
            continue
        lines.append(f"- `{k}`: `{v}`")
    if isinstance(out.get("derivation_steps"), list):
        lines.extend(["", "## Derivation Steps"])
        lines.extend(f"- {s}" for s in out["derivation_steps"])
    if isinstance(diag, dict):
        lines.extend(
            [
                "",
                "## Engineering Diagnostics",
                f"- **Status:** {diag.get('status')}",
                f"- **Regime:** {diag.get('regime')}",
                f"- **Physical Bounds OK:** {diag.get('physical_bounds_ok')}",
            ]
        )
        for w in diag.get("warnings") or []:
            lines.append(f"- **Warning:** {w}")
        for r in diag.get("recommendations") or []:
            lines.append(f"- **Recommendation:** {r}")

    return {
        "title": title,
        "target_tool_id": target_id,
        "standard": standard,
        "formula": formula,
        "markdown_report": "\n".join(lines),
        "outputs": out,
        "diagnostics": diag,
    }

"""Multi-step engineering pipeline executor with allowlisted reference chaining and global deadline."""

from __future__ import annotations

import importlib
import os
import re
import time
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

MAX_PIPELINE_STEPS = 20
_DEFAULT_PIPELINE_TIMEOUT_S = float(os.environ.get("TOOLBOX24_TOOL_TIMEOUT_SECONDS", "5.0"))

# Strict allowlisted variable reference pattern (zero eval!)
_REF_RE = re.compile(r"^\$(?:(prev)|steps\[(\d+)\])((?:\.[A-Za-z_][A-Za-z0-9_]*)*)$")


def _resolve_ref_string(token: str, completed: list[dict[str, Any]]) -> Any:
    """Resolve ``$prev`` or ``$steps[i].field.subfield`` safely without eval."""
    m = _REF_RE.match(token.strip())
    if not m:
        return token
    is_prev, idx_str, path_str = m.group(1), m.group(2), m.group(3)
    if is_prev:
        if not completed:
            raise ToolError("Pipeline reference '$prev' used before any step completed.")
        target: Any = completed[-1]
    else:
        step_idx = int(idx_str)
        if step_idx < 0 or step_idx >= len(completed):
            raise ToolError(
                f"Pipeline reference '$steps[{step_idx}]' out of range (completed steps: {len(completed)})."
            )
        target = completed[step_idx]

    if not path_str:
        # Default shorthand: return primary scalar value if present
        if isinstance(target, dict):
            if "value" in target:
                return target["value"]
            if "outputs" in target and isinstance(target["outputs"], dict):
                out = target["outputs"]
                if "primary_value" in out:
                    return out["primary_value"]
                if "result" in out:
                    return out["result"]
        return target

    for attr in path_str.lstrip(".").split("."):
        if isinstance(target, dict) and attr in target:
            target = target[attr]
        elif isinstance(target, dict) and isinstance(target.get("outputs"), dict) and attr in target["outputs"]:
            target = target["outputs"][attr]
        else:
            raise ToolError(f"Pipeline reference {token!r}: field {attr!r} not found.")
    return target


def _resolve_params(obj: Any, completed: list[dict[str, Any]]) -> Any:
    if isinstance(obj, str) and obj.startswith("$"):
        return _resolve_ref_string(obj, completed)
    if isinstance(obj, dict):
        return {k: _resolve_params(v, completed) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_params(v, completed) for v in obj]
    return obj


def execute_pipeline(
    params: dict[str, Any],
    index: CatalogIndex,
    active_categories: AbstractSet[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
    transport_mode: str = "stdio",
    disable_network_checkers: bool = False,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    """Execute up to 20 sequential convert_units / execute_tool steps under one wall-clock deadline."""
    steps = params.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ToolError("Pipeline requires a non-empty 'steps' list.")
    if len(steps) > MAX_PIPELINE_STEPS:
        raise ToolError(f"Pipeline supports at most {MAX_PIPELINE_STEPS} steps (got {len(steps)}).")

    deadline = time.monotonic() + (
        float(timeout_seconds) if timeout_seconds is not None else _DEFAULT_PIPELINE_TIMEOUT_S
    )
    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
    bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")

    completed: list[dict[str, Any]] = []
    for step_idx, raw_step in enumerate(steps):
        if time.monotonic() > deadline:
            return {
                "tool_id": "pipeline",
                "tool_type": "pipeline",
                "outputs": {"completed_steps": len(completed), "total_steps": len(steps), "status": "timeout"},
                "diagnostics": {
                    "status": "FAIL",
                    "regime": "deadline_exceeded",
                    "physical_bounds_ok": False,
                    "warnings": [f"Pipeline exceeded wall-clock deadline at step {step_idx}."],
                    "recommendations": ["Reduce step count or simplify inputs."],
                },
                "citation": {"standard": "ISO 80000 / NIST SP 811", "canonical_url": "https://www.toolbox24.org"},
                "pipeline_results": completed,
                "failed_step_index": step_idx,
                "note": f"Pipeline timed out before step {step_idx}; returning {len(completed)} partial result(s).",
            }

        try:
            if not isinstance(raw_step, dict):
                raise ToolError(f"Step {step_idx} must be an object.")
            step = _resolve_params(raw_step, completed)
            op = str(step.get("op") or "").strip().lower()

            if op == "convert_units":
                res = units_mod.convert_units(
                    value=step["value"],
                    from_unit=step["from_unit"],
                    to_unit=step["to_unit"],
                    category=step.get("category"),
                    precision=int(step.get("precision", 8)),
                    include_proof=bool(step.get("include_proof", False)),
                    index=index,
                    active_categories=active_categories,
                    inactive_pair_mode=inactive_pair_mode,
                )
                completed.append({"step": step_idx, "op": "convert_units", **res})
            elif op == "execute_tool":
                tid = str(step.get("tool_id") or "").strip()
                t_params = step.get("params") or {}
                if not tid or tid == "pipeline":
                    raise ToolError("Nested pipelines or empty tool_id are not allowed.")
                rec = index.get_tool_record(tid)
                if rec is None and not tid.startswith("bridge:"):
                    rec = index.get_tool_record(f"bridge:{tid}")
                if (rec is not None and rec["tool_type"] == "bridge") or (
                    tid.startswith("bridge:") and index.get_bridge_config(tid) is not None
                ):
                    b_res = bridge_mod.execute_bridge(tid, t_params, index=index)
                    completed.append({"step": step_idx, "op": "execute_tool", "tool_id": tid, "outputs": b_res})
                elif rec is not None:
                    if disable_network_checkers and rec.get("requires_network"):
                        raise ToolError(f"Network tool '{rec['tool_id']}' is disabled.")
                    mod = importlib.import_module(str(rec["engine_module"]))
                    out = mod.execute(
                        str(rec["engine_func"]),
                        t_params,
                        context={
                            "tool_id": rec["tool_id"],
                            "canonical_url": rec["canonical_url"],
                            "transport_mode": transport_mode,
                            "disable_network_checkers": disable_network_checkers,
                        },
                    )
                    completed.append(
                        {
                            "step": step_idx,
                            "op": "execute_tool",
                            "tool_id": rec["tool_id"],
                            "outputs": out if isinstance(out, dict) else {"result": out},
                        }
                    )
                else:
                    raise ToolError(f"Unknown tool_id {tid!r} in pipeline step {step_idx}.")
            else:
                raise ToolError(f"Unsupported pipeline op {op!r}; expected 'convert_units' or 'execute_tool'.")
        except (ToolError, KeyError, TypeError, ValueError, ZeroDivisionError, ImportError) as exc:
            return {
                "tool_id": "pipeline",
                "tool_type": "pipeline",
                "outputs": {"completed_steps": len(completed), "total_steps": len(steps), "error": str(exc)},
                "diagnostics": {
                    "status": "FAIL",
                    "regime": "step_error",
                    "physical_bounds_ok": False,
                    "warnings": [f"Step {step_idx} failed: {exc}"],
                    "recommendations": ["Inspect failed_step_index and partial pipeline_results to self-correct."],
                },
                "citation": {"standard": "ISO 80000 / NIST SP 811", "canonical_url": "https://www.toolbox24.org"},
                "pipeline_results": completed,
                "failed_step_index": step_idx,
                "note": f"Step {step_idx} failed: {exc}",
            }

    last = completed[-1]
    return {
        "tool_id": "pipeline",
        "tool_type": "pipeline",
        "outputs": {"completed_steps": len(completed), "total_steps": len(steps), "final": last},
        "diagnostics": {
            "status": "OK",
            "regime": "pipeline_complete",
            "physical_bounds_ok": True,
            "warnings": [],
            "recommendations": [],
        },
        "citation": {"standard": "ISO 80000 / NIST SP 811", "canonical_url": "https://www.toolbox24.org"},
        "pipeline_results": completed,
        "failed_step_index": None,
        "note": None,
    }

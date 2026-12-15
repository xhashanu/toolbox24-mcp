"""Multi-step engineering pipeline executor with named vars, conditionals, assertions, and deadline."""

from __future__ import annotations

import importlib
import os
import re
import time
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.engines.schema_validator import validate_tool_params

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex

MAX_PIPELINE_STEPS = 20
_DEFAULT_PIPELINE_TIMEOUT_S = float(os.environ.get("TOOLBOX24_TOOL_TIMEOUT_SECONDS", "5.0"))

# Strict allowlisted variable reference pattern (zero eval!)
_REF_RE = re.compile(
    r"^\$(?:(prev)|steps\[(\d+)\]|vars\.([A-Za-z_][A-Za-z0-9_]*))((?:\.[A-Za-z_][A-Za-z0-9_]*)*)$"
)
_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _extract_default_scalar(target: Any) -> Any:
    if isinstance(target, dict):
        if "value" in target:
            return target["value"]
        if isinstance(target.get("outputs"), dict):
            out = target["outputs"]
            if "primary_value" in out:
                return out["primary_value"]
            if "result" in out:
                return out["result"]
    return target


def _resolve_ref_string(
    token: str,
    completed: list[dict[str, Any]],
    variables: dict[str, Any],
) -> Any:
    """Resolve ``$prev``, ``$steps[i].field``, or ``$vars.name.field`` safely without eval."""
    m = _REF_RE.match(token.strip())
    if not m:
        return token
    is_prev, idx_str, var_name, path_str = m.group(1), m.group(2), m.group(3), m.group(4)
    if is_prev:
        if not completed:
            raise ToolError("Pipeline reference '$prev' used before any step completed.")
        target: Any = completed[-1]
    elif var_name is not None:
        if var_name not in variables:
            raise ToolError(f"Pipeline variable '$vars.{var_name}' is not defined.")
        target = variables[var_name]
    else:
        step_idx = int(idx_str)
        if step_idx < 0 or step_idx >= len(completed):
            raise ToolError(
                f"Pipeline reference '$steps[{step_idx}]' out of range (completed steps: {len(completed)})."
            )
        target = completed[step_idx]

    if not path_str:
        return _extract_default_scalar(target)

    for attr in path_str.lstrip(".").split("."):
        if isinstance(target, dict) and attr in target:
            target = target[attr]
        elif isinstance(target, dict) and isinstance(target.get("outputs"), dict) and attr in target["outputs"]:
            target = target["outputs"][attr]
        else:
            raise ToolError(f"Pipeline reference {token!r}: field {attr!r} not found.")
    return target


def _resolve_params(
    obj: Any,
    completed: list[dict[str, Any]],
    variables: dict[str, Any],
) -> Any:
    if isinstance(obj, str) and obj.startswith("$"):
        return _resolve_ref_string(obj, completed, variables)
    if isinstance(obj, dict):
        return {k: _resolve_params(v, completed, variables) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_params(v, completed, variables) for v in obj]
    return obj


def _eval_predicate(
    pred: dict[str, Any],
    completed: list[dict[str, Any]],
    variables: dict[str, Any],
) -> tuple[bool, str]:
    """Evaluate a single allowlisted condition/assertion dict without eval()."""
    raw_ref = pred.get("ref")
    lhs = _resolve_params(raw_ref, completed, variables) if raw_ref is not None else pred.get("left")

    op = pred.get("op")
    rhs = pred.get("value")
    if op is None:
        for short_op in ("eq", "ne", "lt", "le", "gt", "ge", "in", "not_in"):
            if short_op in pred:
                op = short_op
                rhs = pred[short_op]
                break
    if op is None:
        return bool(lhs), f"truthy({raw_ref!r})"

    rhs_resolved = _resolve_params(rhs, completed, variables)
    norm_op = {
        "==": "eq",
        "!=": "ne",
        "<": "lt",
        "<=": "le",
        ">": "gt",
        ">=": "ge",
    }.get(str(op).strip().lower(), str(op).strip().lower())

    try:
        if norm_op == "eq":
            ok = lhs == rhs_resolved
        elif norm_op == "ne":
            ok = lhs != rhs_resolved
        elif norm_op == "lt":
            ok = float(lhs) < float(rhs_resolved)
        elif norm_op == "le":
            ok = float(lhs) <= float(rhs_resolved)
        elif norm_op == "gt":
            ok = float(lhs) > float(rhs_resolved)
        elif norm_op == "ge":
            ok = float(lhs) >= float(rhs_resolved)
        elif norm_op == "in":
            ok = lhs in rhs_resolved
        elif norm_op == "not_in":
            ok = lhs not in rhs_resolved
        else:
            raise ToolError(f"Unsupported pipeline comparison operator {op!r}.")
    except (TypeError, ValueError) as exc:
        raise ToolError(f"Pipeline predicate comparison failed ({lhs!r} {op} {rhs_resolved!r}): {exc}") from exc

    return ok, f"{lhs!r} {norm_op} {rhs_resolved!r}"


def _eval_predicates(
    clause: Any,
    completed: list[dict[str, Any]],
    variables: dict[str, Any],
) -> tuple[bool, str]:
    if isinstance(clause, dict):
        return _eval_predicate(clause, completed, variables)
    if isinstance(clause, list):
        for item in clause:
            if not isinstance(item, dict):
                raise ToolError("Pipeline condition list items must be objects.")
            ok, desc = _eval_predicate(item, completed, variables)
            if not ok:
                return False, item.get("message") or desc
        return True, "all conditions passed"
    raise ToolError("Pipeline 'when' / 'assert_checks' must be an object or list of objects.")


def _compact_step_entry(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    out.pop("si_derivation_proof", None)
    out.pop("citation", None)
    if isinstance(out.get("outputs"), dict):
        inner = dict(out["outputs"])
        inner.pop("derivation_steps", None)
        inner.pop("citation", None)
        out["outputs"] = inner
    return out


def execute_pipeline(
    params: dict[str, Any],
    index: CatalogIndex,
    active_categories: AbstractSet[str] | None = None,
    inactive_pair_mode: str = "hub_fallback",
    transport_mode: str = "stdio",
    disable_network_checkers: bool = False,
    timeout_seconds: float | None = None,
    compact: bool = False,
) -> dict[str, Any]:
    """Execute up to 20 convert_units / execute_tool steps under one wall-clock deadline."""
    steps = params.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ToolError("Pipeline requires a non-empty 'steps' list.")
    if len(steps) > MAX_PIPELINE_STEPS:
        raise ToolError(f"Pipeline supports at most {MAX_PIPELINE_STEPS} steps (got {len(steps)}).")

    is_compact = bool(compact or params.get("compact", False))
    deadline = time.monotonic() + (
        float(timeout_seconds) if timeout_seconds is not None else _DEFAULT_PIPELINE_TIMEOUT_S
    )
    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
    bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")

    completed: list[dict[str, Any]] = []
    variables: dict[str, Any] = {}
    if isinstance(params.get("variables"), dict):
        for k, v in params["variables"].items():
            if isinstance(k, str) and _VAR_NAME_RE.match(k):
                variables[k] = v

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

            # Conditional execution guard
            if "when" in raw_step and raw_step["when"] is not None:
                cond_ok, cond_desc = _eval_predicates(raw_step["when"], completed, variables)
                if not cond_ok:
                    skipped_entry: dict[str, Any] = {
                        "step": step_idx,
                        "op": str(raw_step.get("op") or "skipped"),
                        "skipped": True,
                        "explanation": f"Skipped because condition failed ({cond_desc}).",
                    }
                    completed.append(skipped_entry)
                    continue

            assign_name = raw_step.get("assign")
            if assign_name is not None:
                assign_name = str(assign_name).strip()
                if not _VAR_NAME_RE.match(assign_name):
                    raise ToolError(f"Invalid pipeline variable name {assign_name!r} at step {step_idx}.")

            step = _resolve_params(
                {k: v for k, v in raw_step.items() if k not in ("when", "assert_checks", "assert")},
                completed,
                variables,
            )
            op = str(step.get("op") or "").strip().lower()

            if op == "convert_units":
                expected_unit = step.get("expected_unit")
                res = units_mod.convert_units(
                    value=step["value"],
                    from_unit=step["from_unit"],
                    to_unit=step["to_unit"],
                    category=step.get("category"),
                    precision=int(step.get("precision", 8)),
                    include_proof=False if is_compact else bool(step.get("include_proof", False)),
                    index=index,
                    active_categories=active_categories,
                    inactive_pair_mode=inactive_pair_mode,
                )
                if expected_unit and str(res.get("to_unit", "")).lower() != str(expected_unit).strip().lower():
                    raise ToolError(
                        f"Unit assertion failed at step {step_idx}: expected {expected_unit!r}, got {res.get('to_unit')!r}."
                    )
                entry = {
                    "step": step_idx,
                    "op": "convert_units",
                    "explanation": f"Converted {step['value']} {res['from_unit']} -> {res['value_exact']} {res['to_unit']} ({res['category']}).",
                    **res,
                }
            elif op == "execute_tool":
                tid = str(step.get("tool_id") or "").strip()
                t_params = step.get("params") or {}
                if not tid or tid == "pipeline":
                    raise ToolError("Nested pipelines or empty tool_id are not allowed.")
                rec = index.get_tool_record(tid)
                if rec is None and not tid.startswith("bridge:"):
                    rec = index.get_tool_record(f"bridge:{tid}")
                if rec is not None:
                    validate_tool_params(rec.get("input_schema"), t_params, str(rec["tool_id"]))

                if (rec is not None and rec["tool_type"] == "bridge") or (
                    tid.startswith("bridge:") and index.get_bridge_config(tid) is not None
                ):
                    b_res = bridge_mod.execute_bridge(tid, t_params, index=index)
                    entry = {
                        "step": step_idx,
                        "op": "execute_tool",
                        "tool_id": tid,
                        "explanation": f"Evaluated bridge {tid}: {b_res.get('primary_value_formatted')} {b_res.get('primary_symbol')} ({b_res.get('governing_law')}).",
                        "outputs": b_res,
                    }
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
                            "index": index,
                            "active_categories": active_categories,
                            "inactive_pair_mode": inactive_pair_mode,
                        },
                    )
                    out_dict = out if isinstance(out, dict) else {"result": out}
                    entry = {
                        "step": step_idx,
                        "op": "execute_tool",
                        "tool_id": rec["tool_id"],
                        "explanation": f"Executed {rec['tool_id']} ({rec['tool_type']}).",
                        "outputs": out_dict,
                    }
                else:
                    raise ToolError(f"Unknown tool_id {tid!r} in pipeline step {step_idx}.")
            else:
                raise ToolError(f"Unsupported pipeline op {op!r}; expected 'convert_units' or 'execute_tool'.")

            if is_compact:
                entry = _compact_step_entry(entry)

            completed.append(entry)
            if assign_name is not None:
                variables[assign_name] = entry

            # Post-step assertions
            assert_clause = raw_step.get("assert_checks") or raw_step.get("assert")
            if assert_clause is not None:
                ok_assert, assert_desc = _eval_predicates(assert_clause, completed, variables)
                if not ok_assert:
                    raise ToolError(f"Pipeline assertion failed at step {step_idx}: {assert_desc}")

        except (ToolError, KeyError, TypeError, ValueError, ZeroDivisionError, ImportError) as exc:
            return {
                "tool_id": "pipeline",
                "tool_type": "pipeline",
                "outputs": {
                    "completed_steps": len(completed),
                    "total_steps": len(steps),
                    "variables": list(variables.keys()),
                    "error": str(exc),
                },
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

    last = next((s for s in reversed(completed) if not s.get("skipped")), completed[-1])
    return {
        "tool_id": "pipeline",
        "tool_type": "pipeline",
        "outputs": {
            "completed_steps": len(completed),
            "executed_steps": sum(1 for s in completed if not s.get("skipped")),
            "total_steps": len(steps),
            "variables": list(variables.keys()),
            "final": last,
        },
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

"""Lightweight zero-dependency JSON Schema validator for catalog tools and bridges."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError


def enrich_tool_input_schema(
    tool_id: str,
    tool_type: str,
    category_slug: str,
    requires_network: bool,
    schema: dict[str, Any],
) -> dict[str, Any]:
    """Enrich catalog JSON Schemas with if/then conditionals, oneOf, bounds, and examples."""
    if not isinstance(schema, dict):
        return {}
    out = dict(schema)
    props = {k: dict(v) if isinstance(v, dict) else v for k, v in (out.get("properties") or {}).items()}

    if tool_type == "bridge":
        preset_prop = props.get("preset")
        if isinstance(preset_prop, dict):
            enum_vals = preset_prop.get("enum") or []
            if "description" not in preset_prop:
                preset_prop["description"] = (
                    "Engineering preset key (choose 'custom' and provide custom_value to override)."
                )
            if "custom" in enum_vals:
                out["if"] = {"properties": {"preset": {"const": "custom"}}}
                out["then"] = {"required": ["custom_value"]}
        custom_prop = props.get("custom_value")
        if isinstance(custom_prop, dict):
            custom_prop.setdefault("exclusiveMinimum", 0)
            custom_prop.setdefault("examples", [1.0, 0.05])
        val_prop = props.get("value")
        if isinstance(val_prop, dict):
            val_prop.setdefault("examples", [10, 100])
        out["properties"] = props
        return out

    if category_slug == "image" or tool_id in (
        "exif-reader",
        "image-optimizer",
        "image-to-base64",
        "base64-to-image",
    ):
        props.setdefault("base64", {"type": "string", "description": "Alias for data_base64 (max 10 MiB decoded)."})
        if "data_base64" in props and isinstance(props["data_base64"], dict):
            props["data_base64"]["description"] = "Base64-encoded image bytes (max 10 MiB decoded)."
        out["properties"] = props
        out["oneOf"] = [{"required": ["data_base64"]}, {"required": ["base64"]}, {"required": ["path"]}]
        return out

    if category_slug == "checker" and requires_network:
        props.setdefault("host", {"type": "string", "description": "Public hostname or IPv4/IPv6 address to inspect."})
        props.setdefault("domain", {"type": "string", "description": "Public domain name to inspect."})
        props.setdefault("ip", {"type": "string", "description": "Public IP address to inspect."})
        out["properties"] = props
        out.pop("required", None)
        out["oneOf"] = [{"required": ["url"]}, {"required": ["host"]}, {"required": ["domain"]}, {"required": ["ip"]}]
        return out

    out["properties"] = props
    return out


def _matches_const_or_enum(val: Any, rule: dict[str, Any]) -> bool:
    if "const" in rule and val != rule["const"]:
        return False
    return not ("enum" in rule and val not in rule["enum"])


def _check_if_condition(if_schema: dict[str, Any], params: dict[str, Any]) -> bool:
    props = if_schema.get("properties")
    if isinstance(props, dict):
        for k, cond in props.items():
            if k not in params:
                return False
            if isinstance(cond, dict) and not _matches_const_or_enum(params[k], cond):
                return False
    req = if_schema.get("required")
    if isinstance(req, list) and any(k not in params or params[k] is None for k in req):
        return False
    return bool(props or req)


def _check_type(val: Any, expected_type: str | list[str]) -> bool:
    allowed = [expected_type] if isinstance(expected_type, str) else list(expected_type)
    for t in allowed:
        if t == "string" and isinstance(val, str):
            return True
        if t == "boolean" and isinstance(val, bool):
            return True
        if t == "integer" and isinstance(val, int) and not isinstance(val, bool):
            return True
        if t == "number" and not isinstance(val, bool):
            if isinstance(val, (int, float)) and math.isfinite(float(val)):
                return True
            if isinstance(val, str):
                try:
                    float(val.strip())
                    return True
                except ValueError:
                    pass
        if t == "object" and isinstance(val, dict):
            return True
        if t == "array" and isinstance(val, list):
            return True
        if t == "null" and val is None:
            return True
    return False


def validate_tool_params(
    schema: dict[str, Any] | None,
    params: dict[str, Any],
    tool_id: str,
) -> None:
    """Validate ``params`` against a catalog tool's JSON Schema, raising ``ToolError`` on mismatch."""
    if not isinstance(schema, dict) or not schema:
        return

    props = schema.get("properties") or {}
    # 1. Required fields (only enforce if the property has no default or params were explicitly omitted)
    for req_key in schema.get("required", []):
        if req_key not in params or params[req_key] is None:
            # Allow alias 'amount'/'input' for bridges whose primary field is 'value'
            if req_key == "value" and any(params.get(a) is not None for a in ("amount", "input")):
                continue
            prop_def = props.get(req_key, {})
            if isinstance(prop_def, dict) and "default" in prop_def:
                continue
            raise ToolError(
                f"Tool '{tool_id}' missing required parameter {req_key!r}. "
                f"Call get_tool_schema(tool_id={tool_id!r}) to inspect required parameters."
            )

    # 2. Conditional if/then/else (e.g., preset == 'custom' -> requires 'custom_value')
    if_block = schema.get("if")
    if isinstance(if_block, dict):
        matched = _check_if_condition(if_block, params)
        branch = schema.get("then") if matched else schema.get("else")
        if isinstance(branch, dict):
            for cond_req in branch.get("required", []):
                if cond_req not in params or params[cond_req] is None:
                    raise ToolError(
                        f"Tool '{tool_id}' requires parameter {cond_req!r} under the selected option. "
                        f"Call get_tool_schema(tool_id={tool_id!r}) for schema details."
                    )

    # 3. oneOf (e.g., data_base64 vs path)
    one_of = schema.get("oneOf")
    if isinstance(one_of, list) and one_of:
        satisfied = 0
        for opt in one_of:
            if not isinstance(opt, dict):
                continue
            opt_req = opt.get("required") or []
            if opt_req and all(params.get(k) is not None for k in opt_req):
                satisfied += 1
        if satisfied == 0:
            choices = ["+".join(o.get("required", [])) for o in one_of if isinstance(o, dict) and o.get("required")]
            raise ToolError(
                f"Tool '{tool_id}' requires one of: {', '.join(choices)}."
            )
        if satisfied > 1:
            choices = ["+".join(o.get("required", [])) for o in one_of if isinstance(o, dict) and o.get("required")]
            raise ToolError(
                f"Tool '{tool_id}' accepts only one of ({', '.join(choices)}), not multiple simultaneously."
            )

    # 4. Per-property type, enum, and numeric bounds
    for key, val in params.items():
        if val is None or key not in props or not isinstance(props[key], dict):
            continue
        pdef = props[key]
        ptype = pdef.get("type")
        if ptype is not None and not _check_type(val, ptype):
            raise ToolError(
                f"Invalid type for parameter {key!r} on '{tool_id}': expected {ptype}, got {type(val).__name__}."
            )
        if "enum" in pdef and val not in pdef["enum"]:
            raise ToolError(
                f"Invalid value {val!r} for parameter {key!r} on '{tool_id}'. Allowed values: {pdef['enum']}."
            )
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            fval = float(val)
            if not math.isfinite(fval):
                raise ToolError(f"Parameter {key!r} on '{tool_id}' must be finite.")
            if "minimum" in pdef and fval < float(pdef["minimum"]):
                raise ToolError(f"Parameter {key!r} on '{tool_id}' must be >= {pdef['minimum']} (got {val}).")
            if "exclusiveMinimum" in pdef and fval <= float(pdef["exclusiveMinimum"]):
                raise ToolError(f"Parameter {key!r} on '{tool_id}' must be > {pdef['exclusiveMinimum']} (got {val}).")
            if "maximum" in pdef and fval > float(pdef["maximum"]):
                raise ToolError(f"Parameter {key!r} on '{tool_id}' must be <= {pdef['maximum']} (got {val}).")

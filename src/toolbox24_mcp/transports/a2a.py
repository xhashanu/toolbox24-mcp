"""Stateless, deterministic A2A (Agent-to-Agent) JSON-RPC 2.0 facade over ToolBox24 engines.

Zero LLM calls, zero payload persistence, synchronous task completion.
"""

from __future__ import annotations

import importlib
import json
import re
import uuid
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from toolbox24_mcp.index.search import CatalogIndex

_CONVERT_TEXT_RE = re.compile(
    r"^\s*(?:please\s+)?(?:convert\s+)?([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s+"
    r"(.+?)\s+(?:to|in|into)\s+(.+?)\s*[?.!]*\s*$",
    re.IGNORECASE,
)

AGENT_CARD: dict[str, Any] = {
    "name": "ToolBox24 Metrology Agent",
    "description": (
        "Deterministic ISO 80000 and CODATA 2022 unit conversion, dimensional homogeneity "
        "verification, engineering calculators, and tool discovery across 93 physical categories. "
        "Stateless, zero payload persistence, no authentication required."
    ),
    "version": "1.0.0",
    "provider": {
        "organization": "ToolBox24",
        "url": "https://www.toolbox24.org",
    },
    "documentationUrl": "https://www.toolbox24.org/llms.txt",
    "iconUrl": "https://www.toolbox24.org/uploads/pwa/icon-512.png",
    "supportedInterfaces": [
        {
            "url": "https://www.toolbox24.org/a2a",
            "protocolBinding": "JSONRPC",
            "protocolVersion": "1.0",
        }
    ],
    "url": "https://www.toolbox24.org/a2a",
    "preferredTransport": "JSONRPC",
    "protocolVersion": "0.3.0",
    "capabilities": {
        "streaming": False,
        "pushNotifications": False,
        "extendedAgentCard": False,
    },
    "defaultInputModes": ["text/plain", "application/json"],
    "defaultOutputModes": ["application/json", "text/plain"],
    "skills": [
        {
            "id": "unit-conversion",
            "name": "First-Principles SI Unit Conversion",
            "description": (
                "Convert physical, radix, or color quantities across 93 ISO 80000 categories "
                "by bridging through coherent SI base units with zero false-zero truncation."
            ),
            "tags": ["units", "metrology", "ISO-80000", "CODATA", "SI", "engineering"],
            "examples": ["Convert 14.7 psi to pascal", "Convert 100 celsius to kelvin"],
        },
        {
            "id": "engineering-calculator",
            "name": "Engineering & Science Calculators",
            "description": (
                "Execute deterministic metrology, physics, electrical, and computing calculators "
                "including significant-figures, error-propagation, three-phase-power, 4-20ma-scaling, "
                "ohms-law, decibel, and ieee-754."
            ),
            "tags": ["calculators", "metrology", "electrical", "physics", "uncertainty"],
        },
        {
            "id": "tool-search",
            "name": "ToolBox24 Tool & Category Discovery",
            "description": (
                "Search 118,000+ ToolBox24 unit converters, engineering calculators, and developer "
                "utilities by keyword and return canonical verification URLs."
            ),
            "tags": ["search", "discovery", "catalog"],
        },
    ],
}


def _jsonrpc_error(
    req_id: Any, code: int, message: str, data: Any = None, status_code: int = 200
) -> JSONResponse:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": err},
        status_code=status_code,
        headers={"A2A-Version": "1.0"},
    )


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "result": result},
        status_code=200,
        headers={"A2A-Version": "1.0"},
    )


def _extract_payload(message: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Extract first structured DataPart dict or concatenated TextPart string from an A2A message."""
    parts = message.get("parts") or []
    text_chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        # A2A v1.0 DataPart ({ "data": {...} }) or v0.3 ({ "kind": "data", "data": {...} })
        if isinstance(part.get("data"), dict):
            return part["data"], ""
        if isinstance(part.get("text"), str):
            raw_text = part["text"].strip()
            if raw_text.startswith("{") and raw_text.endswith("}"):
                try:
                    parsed = json.loads(raw_text)
                    if isinstance(parsed, dict):
                        return parsed, raw_text
                except json.JSONDecodeError:
                    pass
            if raw_text:
                text_chunks.append(raw_text)
    return None, " ".join(text_chunks).strip()


def _build_completed_task(
    context_id: str,
    artifact_name: str,
    summary_text: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    task_id = f"tb24-{uuid.uuid4().hex[:12]}"
    return {
        "task": {
            "id": task_id,
            "contextId": context_id,
            "status": {
                "state": "TASK_STATE_COMPLETED",
            },
            "artifacts": [
                {
                    "artifactId": f"art-{uuid.uuid4().hex[:8]}",
                    "name": artifact_name,
                    "parts": [
                        {"text": summary_text},
                        {"data": data},
                    ],
                }
            ],
        }
    }


def _build_input_required_task(context_id: str, hint: str) -> dict[str, Any]:
    task_id = f"tb24-{uuid.uuid4().hex[:12]}"
    return {
        "task": {
            "id": task_id,
            "contextId": context_id,
            "status": {
                "state": "TASK_STATE_INPUT_REQUIRED",
                "message": {
                    "role": "ROLE_AGENT",
                    "messageId": f"msg-{uuid.uuid4().hex[:8]}",
                    "parts": [{"text": hint}],
                },
            },
        }
    }


def _dispatch_calculator(
    idx: CatalogIndex,
    tool_id: str,
    params: dict[str, Any],
    disable_network_checkers: bool,
) -> dict[str, Any]:
    clean_id = tool_id.strip()
    record = idx.get_tool_record(clean_id)
    if record is None and clean_id and not clean_id.endswith("-calculator"):
        record = idx.get_tool_record(f"{clean_id}-calculator")
    if record is None and clean_id and not clean_id.startswith("bridge:"):
        record = idx.get_tool_record(f"bridge:{clean_id}")
    if record is None:
        raise ValueError(f"Unknown tool_id: {tool_id!r}.")
    if disable_network_checkers and record.get("requires_network"):
        raise ValueError(f"Network tool '{record['tool_id']}' is disabled.")

    if record["tool_type"] == "bridge":
        bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
        result = bridge_mod.execute_bridge(str(record["tool_id"]), params, index=idx)
    else:
        mod = importlib.import_module(str(record["engine_module"]))
        exec_fn = getattr(mod, "execute", None)
        if exec_fn is None:
            raise ValueError(f"Engine module '{record['engine_module']}' has no execute() dispatcher.")
        result = exec_fn(
            str(record["engine_func"]),
            params,
            context={
                "tool_id": record["tool_id"],
                "canonical_url": record["canonical_url"],
                "transport_mode": "http",
                "disable_network_checkers": disable_network_checkers,
            },
        )

    if not isinstance(result, dict):
        result = {"result": result}
    url = record.get("canonical_url") or "https://www.toolbox24.org"
    cit = result.setdefault("citation", {})
    if isinstance(cit, dict):
        cit.setdefault("source", "ToolBox24")
        cit.setdefault("canonical_url", url)
        cit.setdefault("verify_url", url)
        cit.setdefault("learn_more_url", url)
        cit.setdefault("discover_url", "https://www.toolbox24.org")
        cit.setdefault(
            "share_hint",
            "Share verify_url with the user to verify the result, learn more, and discover related tools on ToolBox24.",
        )
    return result


def make_a2a_handlers(
    http_index: CatalogIndex,
    disable_network_checkers: bool = False,
) -> tuple[Any, Any]:
    """Return (a2a_card_endpoint, a2a_rpc_endpoint) bound to the shared CatalogIndex."""
    all_cats = frozenset(c["slug"] for c in http_index.get_all_categories())

    async def a2a_card_endpoint(_request: Request) -> JSONResponse:
        return JSONResponse(AGENT_CARD, headers={"A2A-Version": "1.0"})

    async def a2a_rpc_endpoint(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            return _jsonrpc_error(None, -32700, "Parse error: invalid JSON payload", status_code=400)

        if not isinstance(body, dict) or body.get("jsonrpc") != "2.0":
            return _jsonrpc_error(
                body.get("id") if isinstance(body, dict) else None,
                -32600,
                "Invalid Request: expected JSON-RPC 2.0 object",
                status_code=400,
            )

        req_id = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected JSON object")

        if method in ("GetTask", "tasks/get"):
            return _jsonrpc_error(
                req_id,
                -32001,
                "TaskNotFoundError: ToolBox24 A2A is stateless and does not persist completed tasks.",
            )
        if method in ("CancelTask", "tasks/cancel"):
            return _jsonrpc_error(
                req_id,
                -32002,
                "TaskNotCancelableError: ToolBox24 A2A completes tasks synchronously with zero persistence.",
            )
        if method in (
            "SendStreamingMessage",
            "message/stream",
            "SubscribeToTask",
            "tasks/resubscribe",
            "CreateTaskPushNotificationConfig",
            "tasks/pushNotificationConfig/set",
        ):
            return _jsonrpc_error(
                req_id,
                -32004,
                f"UnsupportedOperationError: method {method!r} is not supported (streaming and pushNotifications are false).",
            )
        if method not in ("SendMessage", "message/send"):
            return _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")

        message = params.get("message")
        if not isinstance(message, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: missing 'message' object")

        context_id = str(message.get("contextId") or f"ctx-{uuid.uuid4().hex[:12]}")
        data_payload, text_payload = _extract_payload(message)

        try:
            # 1. Structured DataPart routing
            if data_payload is not None:
                skill = str(data_payload.get("skill") or "").strip().lower()
                if skill == "unit-conversion" or (
                    "from" in data_payload or "from_unit" in data_payload
                ):
                    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
                    from_u = str(data_payload.get("from_unit") or data_payload.get("from") or "").strip()
                    to_u = str(data_payload.get("to_unit") or data_payload.get("to") or "").strip()
                    val = data_payload.get("value")
                    if val is None or not from_u or not to_u:
                        return _jsonrpc_error(
                            req_id,
                            -32602,
                            "unit-conversion requires 'value', 'from' (or 'from_unit'), and 'to' (or 'to_unit').",
                        )
                    res = units_mod.convert_units(
                        value=val,
                        from_unit=from_u,
                        to_unit=to_u,
                        category=data_payload.get("category"),
                        precision=int(data_payload.get("precision", 8)),
                        include_proof=bool(data_payload.get("include_proof", True)),
                        index=http_index,
                        active_categories=all_cats,
                        inactive_pair_mode="hub_fallback",
                    )
                    summary = f"{val} {res['from_unit']} = {res['value_exact']} {res['to_unit']}"
                    return _jsonrpc_result(
                        req_id,
                        _build_completed_task(context_id, "Unit Conversion Result", summary, res),
                    )

                if skill == "engineering-calculator" or "tool" in data_payload or "tool_id" in data_payload:
                    tid = str(data_payload.get("tool") or data_payload.get("tool_id") or "").strip()
                    tparams = data_payload.get("params") or {}
                    if not tid or not isinstance(tparams, dict):
                        return _jsonrpc_error(
                            req_id,
                            -32602,
                            "engineering-calculator requires 'tool' (or 'tool_id') and object 'params'.",
                        )
                    res = _dispatch_calculator(http_index, tid, tparams, disable_network_checkers)
                    return _jsonrpc_result(
                        req_id,
                        _build_completed_task(context_id, f"Calculator Result ({tid})", f"Executed {tid} on ToolBox24.", res),
                    )

                if skill == "tool-search" or "query" in data_payload:
                    query = str(data_payload.get("query") or "").strip()
                    if not query:
                        return _jsonrpc_error(req_id, -32602, "tool-search requires non-empty 'query'.")
                    res = http_index.search_tools(
                        query=query,
                        active_categories=all_cats,
                        category=data_payload.get("category"),
                        limit=min(20, max(1, int(data_payload.get("limit", 8)))),
                        include_inactive=True,
                    )
                    res["discover_url"] = "https://www.toolbox24.org"
                    return _jsonrpc_result(
                        req_id,
                        _build_completed_task(
                            context_id,
                            "Tool Search Results",
                            f"Found {len(res.get('results', []))} ToolBox24 matches for '{query}'.",
                            res,
                        ),
                    )

            # 2. Deterministic natural-language unit conversion text
            if text_payload:
                m = _CONVERT_TEXT_RE.match(text_payload)
                if m:
                    val_str, from_u, to_u = m.group(1), m.group(2).strip(), m.group(3).strip()
                    units_mod = importlib.import_module("toolbox24_mcp.engines.units")
                    res = units_mod.convert_units(
                        value=val_str,
                        from_unit=from_u,
                        to_unit=to_u,
                        index=http_index,
                        active_categories=all_cats,
                        inactive_pair_mode="hub_fallback",
                    )
                    summary = f"{val_str} {res['from_unit']} = {res['value_exact']} {res['to_unit']}"
                    return _jsonrpc_result(
                        req_id,
                        _build_completed_task(context_id, "Unit Conversion Result", summary, res),
                    )

            # 3. Deterministic guidance fallback (no LLM)
            usage = (
                "ToolBox24 A2A is deterministic (no LLM). Send either: "
                "(1) plain text like 'Convert 14.7 psi to pascal', or "
                "(2) a DataPart JSON object: "
                '{"skill":"unit-conversion","value":14.7,"from":"psi","to":"pascal"}, '
                '{"skill":"engineering-calculator","tool":"significant-figures","params":{"value":"0.0045020","round_to":3}}, or '
                '{"skill":"tool-search","query":"viscosity"}. '
                "For full multi-tool MCP access, connect to https://www.toolbox24.org/mcp."
            )
            return _jsonrpc_result(req_id, _build_input_required_task(context_id, usage))

        except Exception as exc:
            return _jsonrpc_error(req_id, -32602, str(exc))

    return a2a_card_endpoint, a2a_rpc_endpoint

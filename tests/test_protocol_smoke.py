"""End-to-end MCP stdio & Streamable HTTP protocol, resource, pipeline, and security smoke tests."""

from __future__ import annotations

import json
import subprocess
import sys

from starlette.testclient import TestClient

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.transports.http import create_http_app


def _parse_mcp_http(resp):
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    return json.loads(payload)
        raise AssertionError(f"No JSON-RPC data line in SSE: {resp.text!r}")
    return resp.json()


def test_stdio_end_to_end_protocol_resources_batch_pipeline_and_self_correcting_errors():
    """Spawn python -m toolbox24_mcp over stdio and verify clean JSON-RPC framing & v0.4.0 features."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "toolbox24_mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    assert proc.stdin is not None and proc.stdout is not None

    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "smoke-test", "version": "0.4.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "resources/list", "params": {}},
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "toolbox24://catalog/meta"}},
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "get_tool_schema",
                "arguments": {"tool_id": "converter:pressure"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "execute_tool",
                "arguments": {
                    "tool_id": "batch-unit-converter",
                    "params": {
                        "items": [
                            {"value": 1, "from_unit": "kWh", "to_unit": "MJ"},
                            {"value": 100, "from_unit": "uF", "to_unit": "F"},
                        ]
                    },
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "execute_tool",
                "arguments": {
                    "tool_id": "pipeline",
                    "params": {
                        "steps": [
                            {"op": "convert_units", "value": 100, "from_unit": "psi", "to_unit": "Pa"},
                            {
                                "op": "execute_tool",
                                "tool_id": "bridge:pressure_hydraulic_force",
                                "params": {"value": "$steps[0].value", "input_unit": "Pa"},
                            },
                        ]
                    },
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "convert_units",
                "arguments": {"value": 10, "from_unit": "kWh", "to_unit": "kW"},
            },
        },
    ]

    expected_ids = {1, 2, 3, 4, 5, 6, 7, 8}
    try:
        for req in requests:
            proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()

        responses: dict[int, dict] = {}
        for line in proc.stdout:
            stripped = line.strip()
            if not stripped:
                continue
            # Guarantee 100% pure JSON-RPC on stdout
            msg = json.loads(stripped)
            if "id" in msg:
                responses[msg["id"]] = msg
                if len(responses) >= 8:
                    break
                if expected_ids <= set(responses.keys()):
                    break
    finally:
        proc.stdin.close()
        proc.terminate()
        proc.wait(timeout=5)

    # 1. Initialize exposes catalog_sha256
    assert "catalog_sha256=" in responses[1]["result"]["instructions"]

    # 2. All 7 tools have strict outputSchema
    tools = responses[2]["result"]["tools"]
    assert len(tools) == 7
    assert all(t["outputSchema"]["additionalProperties"] is False for t in tools)

    # 3. Resources list & read catalog/meta
    uris = [r["uri"] for r in responses[3]["result"]["resources"]]
    assert "toolbox24://catalog/meta" in uris
    from toolbox24_mcp import __version__
    meta_doc = json.loads(responses[4]["result"]["contents"][0]["text"])
    assert meta_doc["schema_version"] == __version__
    assert len(meta_doc["catalog_sha256"]) == 64

    # 4. get_tool_schema("converter:pressure") works cleanly
    conv_schema = responses[5]["result"]["structuredContent"]
    assert conv_schema["category_slug"] == "pressure"
    assert conv_schema["details"]["unit_count"] >= 50

    # 5. Heterogeneous batch conversion via batch-unit-converter
    batch_sc = responses[6]["result"]["structuredContent"]
    assert len(batch_sc["outputs"]["batch_results"]) == 2
    assert batch_sc["outputs"]["batch_results"][1]["category"] == "electrostatic-capacitance"

    # 6. Multi-step pipeline with $steps[0].value chaining
    pipe_sc = responses[7]["result"]["structuredContent"]
    assert pipe_sc["tool_id"] == "pipeline"
    assert pipe_sc["failed_step_index"] is None
    assert len(pipe_sc["pipeline_results"]) == 2

    # 7. Self-correcting isError response suggests Engineering Bridge for kWh -> kW
    err_res = responses[8]["result"]
    assert err_res["isError"] is True
    err_text = err_res["content"][0]["text"]
    assert "bridge:energy_power_duration" in err_text


def test_http_security_origin_guard_body_cap_and_healthz():
    with CatalogIndex(mode="http") as idx:
        app = create_http_app(index=idx, max_body_bytes=4096)
        with TestClient(app) as client:
            from toolbox24_mcp import __version__
            # 1. /healthz exposes catalog_sha256 & metrics
            hz = client.get("/healthz")
            assert hz.status_code == 200
            hdata = hz.json()
            assert hdata["status"] == "ok"
            assert hdata["schema_version"] == __version__
            assert len(hdata["catalog_sha256"]) == 64
            assert "metrics" in hdata

            # 2. Public discovery server cards allow any browser Origin with CORS * & Cache-Control
            for card_path in ("/.well-known/mcp.json", "/.well-known/mcp/server-card.json"):
                card_resp = client.get(card_path, headers={"Origin": "https://inspector.example"})
                assert card_resp.status_code == 200
                assert card_resp.headers.get("access-control-allow-origin") == "*"
                assert "max-age=300" in (card_resp.headers.get("cache-control") or "")
                card = card_resp.json()
                assert card["serverInfo"]["version"] == __version__
                assert card["endpoint"] == "https://www.toolbox24.org/mcp"
                assert len(card["tools"]) == 7
                assert any(t["name"] == "resolve_unit_symbol" for t in card["tools"])

            # 3. Unauthorized browser Origin rejected with 403 on /mcp
            evil = client.post(
                "/mcp",
                headers={
                    "Origin": "https://evil.example",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            assert evil.status_code == 403

            # 3. Allowed localhost Origin echoed + Access-Control-Expose-Headers includes Mcp-Session-Id
            good = client.post(
                "/mcp",
                headers={
                    "Origin": "http://localhost:3000",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert good.status_code == 200
            assert good.headers.get("access-control-allow-origin") == "http://localhost:3000"
            assert "Mcp-Session-Id" in (good.headers.get("access-control-expose-headers") or "")
            parsed = _parse_mcp_http(good)
            assert len(parsed["result"]["tools"]) == 7

            # 4. Oversized body (> 4096 bytes) rejected with 413
            big_payload = {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {"pad": "x" * 5000}}
            too_big = client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json=big_payload,
            )
            assert too_big.status_code == 413


def test_server_json_registry_constraints():
    from pathlib import Path

    from toolbox24_mcp import __version__

    root = Path(__file__).resolve().parent.parent
    srv = json.loads((root / "server.json").read_text(encoding="utf-8"))
    assert 1 <= len(srv["description"]) <= 100
    assert srv["version"] == __version__
    assert all(p["version"] == __version__ for p in srv["packages"])
    assert srv["remotes"][0]["url"] == "https://www.toolbox24.org/mcp"

"""End-to-end transport, lazy-import, FTS5 latency, and stdio zero-leakage tests."""

from __future__ import annotations

import json
import subprocess
import sys
import time

from starlette.testclient import TestClient

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.transports.http import create_http_app


def test_zero_top_level_engine_imports_on_boot():
    code = (
        "import sys, toolbox24_mcp.cli, toolbox24_mcp.server; "
        "loaded = [m for m in sys.modules if m.startswith('toolbox24_mcp.engines')]; "
        "assert not loaded, f'Unexpected top-level engine imports: {loaded}'; "
        "print('OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "OK"


def test_fts5_search_latency_under_5ms():
    with CatalogIndex(mode="stdio") as idx:
        all_slugs = frozenset(str(c["slug"]) for c in idx.get_all_categories())
        # Warm query
        idx.search_tools("volt", active_categories=all_slugs, include_inactive=True)
        timings_ms: list[float] = []
        for q in ("kilowatt", "ohms law", "base64", "torque", "mpg to l/100km", "subnet"):
            t0 = time.perf_counter()
            hits = idx.search_tools(q, active_categories=all_slugs, include_inactive=True)
            timings_ms.append((time.perf_counter() - t0) * 1000.0)
            assert hits
        assert max(timings_ms) < 25.0
        assert (sum(timings_ms) / len(timings_ms)) < 5.0


def test_stdio_subprocess_zero_stdout_leakage_and_list_changed():
    proc = subprocess.Popen(
        [sys.executable, "-m", "toolbox24_mcp.cli", "--transport", "stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        reqs = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        assert proc.stdin is not None and proc.stdout is not None
        for r in reqs:
            proc.stdin.write(json.dumps(r) + "\n")
        proc.stdin.flush()

        line1 = proc.stdout.readline()
        line2 = proc.stdout.readline()
        msg1 = json.loads(line1)
        msg2 = json.loads(line2)
        assert msg1["id"] == 1
        assert msg1["result"]["capabilities"]["tools"]["listChanged"] is True
        assert msg2["id"] == 2
        names = sorted(t["name"] for t in msg2["result"]["tools"])
        assert names == [
            "convert_units",
            "execute_tool",
            "get_tool_schema",
            "list_categories",
            "manage_categories",
            "resolve_unit_symbol",
            "search_tools",
            "smart_solve",
        ]
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_http_app_health_and_mcp_endpoint():
    app = create_http_app()
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["transport"] == "streamable-http"
        assert body["categories"] == 93


def test_public_http_cors_preflight_and_well_known_server_card(monkeypatch):
    from toolbox24_mcp import __version__

    monkeypatch.setenv("TOOLBOX24_PUBLIC_HTTP", "1")
    monkeypatch.delenv("TOOLBOX24_ALLOWED_ORIGINS", raising=False)
    app = create_http_app()
    with TestClient(app) as client:
        preflight = client.options(
            "/mcp",
            headers={
                "Origin": "https://claude.ai",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,mcp-session-id,x-toolbox24-categories",
            },
        )
        assert preflight.status_code == 204
        assert preflight.headers.get("access-control-allow-origin") == "https://claude.ai"
        assert "X-Toolbox24-Categories" in (preflight.headers.get("access-control-allow-headers") or "")

        card = client.get("/.well-known/mcp.json", headers={"Origin": "https://claude.ai"})
        assert card.status_code == 200
        payload = card.json()
        assert payload["serverInfo"]["version"] == __version__
        assert len(payload["tools"]) == 8

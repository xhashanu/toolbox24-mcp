"""Milestone 2 tests: calculators, utilities, SSRF guard, and lazy dispatch."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server


@pytest.mark.asyncio
async def test_execute_calculators_across_all_7_domains():
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", all_categories=True, index=idx)

        samples = [
            ("basic-calculator", {"expression": "(10 + 5) * 2"}),
            ("ohms-law-calculator", {"voltage": 12, "resistance": 4}),
            ("three-phase-power-calculator", {"voltage_v": 400, "current_a": 10, "power_factor": 0.85}),
            ("ip-subnet-calculator", {"cidr": "192.168.1.0/24"}),
            ("quadratic-equation-calculator", {"a": 1, "b": -3, "c": 2}),
            ("concrete-calculator", {"length_m": 5, "width_m": 4, "depth_m": 0.15}),
            ("compound-interest-calculator", {"principal": 1000, "annual_rate_pct": 10, "years": 2, "compounds_per_year": 1}),
        ]
        for tool_id, params in samples:
            res = await srv.call_tool("execute_tool", {"tool_id": tool_id, "params": params})
            data = res.structured_content
            assert data["citation"]["tool_id"] == tool_id
            assert data["citation"]["canonical_url"].startswith("https://www.toolbox24.org/")


@pytest.mark.asyncio
async def test_execute_utilities_and_ssrf_guard():
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", all_categories=True, index=idx)

        enc = await srv.call_tool("execute_tool", {"tool_id": "base64-encoder", "params": {"text": "hello"}})
        assert enc.structured_content["outputs"]["result"] == "aGVsbG8="

        dec = await srv.call_tool("execute_tool", {"tool_id": "base64-decoder", "params": {"text": "aGVsbG8="}})
        assert dec.structured_content["outputs"]["result"] == "hello"

        case = await srv.call_tool("execute_tool", {"tool_id": "case-converter", "params": {"text": "Hello World", "mode": "snake"}})
        assert case.structured_content["outputs"]["result"] == "hello_world"

        sha = await srv.call_tool("execute_tool", {"tool_id": "sha256-generator", "params": {"text": "abc"}})
        assert sha.structured_content["outputs"]["hexdigest"].startswith("ba7816bf8f01")

        # SSRF guard blocks loopback and cloud metadata IPs
        with pytest.raises(ToolError, match="SSRF blocked"):
            await srv.call_tool("execute_tool", {"tool_id": "dns-lookup", "params": {"host": "127.0.0.1"}})

        with pytest.raises(ToolError, match="SSRF blocked"):
            await srv.call_tool("execute_tool", {"tool_id": "http-headers-lookup", "params": {"url": "http://169.254.169.254/latest/meta-data/"}})


@pytest.mark.asyncio
async def test_media_rejects_local_path_in_http_mode():
    with CatalogIndex(mode="http") as idx:
        srv = create_server(transport_mode="http", all_categories=True, index=idx)
        with pytest.raises(ToolError, match="Local file paths are not allowed"):
            await srv.call_tool("execute_tool", {"tool_id": "image-to-base64", "params": {"path": "/etc/passwd"}})

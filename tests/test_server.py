"""MCP protocol, stdio live-reload, and stateless HTTP concurrency tests for v0.2.0."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from toolbox24_mcp.config import get_global_config_path
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server
from toolbox24_mcp.transports.http import create_http_app


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)


def _parse_mcp_http_response(resp: Any) -> dict[str, Any]:
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    return json.loads(payload)
        raise AssertionError(f"No JSON-RPC data line in SSE response: {resp.text!r}")
    return resp.json()


def _mcp_post(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    req_id: int = 1,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    resp = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        },
    )
    assert resp.status_code == 200, f"{method} failed: {resp.status_code} {resp.text}"
    return _parse_mcp_http_response(resp)


@pytest.mark.asyncio
async def test_seven_tools_registered_with_annotations_and_compact_schema(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)
        tools = await srv.list_tools()
        by_name = {t.name: t for t in tools}

        expected_names = {
            "convert_units",
            "resolve_unit_symbol",
            "list_categories",
            "search_tools",
            "get_tool_schema",
            "execute_tool",
            "manage_categories",
            "smart_solve",
        }
        assert set(by_name.keys()) == expected_names

        for read_name in (
            "convert_units",
            "resolve_unit_symbol",
            "list_categories",
            "search_tools",
            "get_tool_schema",
            "execute_tool",
            "smart_solve",
        ):
            ann = by_name[read_name].annotations
            assert ann is not None
            assert ann.read_only_hint is True
            assert ann.idempotent_hint is True
            assert ann.destructive_hint is False

        manage_ann = by_name["manage_categories"].annotations
        assert manage_ann is not None
        assert manage_ann.read_only_hint is False
        assert manage_ann.idempotent_hint is True
        assert manage_ann.destructive_hint is False

        conv_schema = by_name["convert_units"].output_schema
        assert conv_schema is not None
        props = conv_schema.get("properties", {})
        assert {
            "value",
            "value_exact",
            "from_unit",
            "to_unit",
            "category",
            "citation",
            "is_active_route",
        } <= set(props.keys())


@pytest.mark.asyncio
async def test_convert_units_and_error_handling(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        result = await srv.call_tool(
            "convert_units",
            {"value": 1.0, "from_unit": "kWh", "to_unit": "MJ"},
        )
        assert len(result.content) >= 1
        parsed = json.loads(result.content[0].text)
        assert parsed["value"] == pytest.approx(3.6, rel=1e-12)
        assert parsed["value_exact"] == "3.6"
        assert parsed["category"] == "energy"
        assert parsed["is_active_route"] is True
        assert "ISO 80000" in parsed["citation"]["standard"]
        assert parsed["citation"]["nist_reference"] == "NIST SP 811"
        assert parsed["citation"]["codata_version"] == "2022"
        assert parsed["citation"]["canonical_url"].startswith("https://www.toolbox24.org/")
        assert result.structured_content["value"] == pytest.approx(3.6, rel=1e-12)

        with pytest.raises(ToolError, match="Dimensional mismatch"):
            await srv.call_tool(
                "convert_units",
                {"value": 5.0, "from_unit": "kilogram", "to_unit": "second"},
            )


@pytest.mark.asyncio
async def test_list_categories_and_search_tools_scoping(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)
    with CatalogIndex(mode="stdio") as idx:
        # Default scope exposes all 93 categories and 140,000+ catalog tools
        srv_default = create_server(transport_mode="stdio", index=idx)
        default_res = (await srv_default.call_tool("list_categories", {})).structured_content
        assert default_res["active_count"] == 93
        assert default_res["total_categories"] == 93
        assert default_res["total_catalog_tools"] >= 140_000
        assert len(default_res["categories"]) == 93
        assert len(default_res["available_packs"]) == 7

        # Explicit narrowed scope via cli_categories hides inactive categories unless include_inactive=True
        srv = create_server(transport_mode="stdio", cli_categories=["everyday_starter"], index=idx)
        active_res = (await srv.call_tool("list_categories", {"include_inactive": False})).structured_content
        assert active_res["active_count"] == 12
        assert len(active_res["categories"]) == 12

        all_res = (
            await srv.call_tool("list_categories", {"include_inactive": True, "group": "Mech"})
        ).structured_content
        assert all_res["group_filter"] == "mechanics_metrology"
        assert len(all_res["categories"]) == 17

        # Searching inactive category (e.g. luminance) hidden unless include_inactive=True
        scoped_search = (
            await srv.call_tool("search_tools", {"query": "luminance"})
        ).structured_content
        assert all(r["is_active"] for r in scoped_search["results"])
        assert not any(r["category_slug"] == "luminance" for r in scoped_search["results"])
        assert scoped_search["inactive_matches"] >= 1

        unscoped_search = (
            await srv.call_tool(
                "search_tools",
                {"query": "luminance", "include_inactive": True},
            )
        ).structured_content
        assert any(r["category_slug"] == "luminance" for r in unscoped_search["results"])


@pytest.mark.asyncio
async def test_get_tool_schema_and_execute_tool_bridge_vs_m2(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        bridge_schema = (
            await srv.call_tool("get_tool_schema", {"tool_id": "bridge:energy_power_duration"})
        ).structured_content
        assert bridge_schema["tool_type"] == "bridge"
        assert bridge_schema["category_slug"] == "energy"
        assert "input_schema" in bridge_schema

        bridge_out = (
            await srv.call_tool(
                "execute_tool",
                {
                    "tool_id": "bridge:energy_power_duration",
                    "params": {"value": 10.0, "input_unit": "kilowatt_hour"},
                },
            )
        ).structured_content
        assert bridge_out["tool_type"] == "bridge"
        assert bridge_out["outputs"]["bridge_id"] == "energy_power_duration"
        assert bridge_out["outputs"]["category"] == "energy"
        assert len(bridge_out["outputs"]["derivation_steps"]) == 4
        assert bridge_out["diagnostics"]["status"] == "OK"

        calc_schema = (
            await srv.call_tool("get_tool_schema", {"tool_id": "basic-calculator"})
        ).structured_content
        assert calc_schema["tool_type"] == "calculator"

        calc_out = (
            await srv.call_tool(
                "execute_tool",
                {"tool_id": "basic-calculator", "params": {"expression": "1+1"}},
            )
        ).structured_content
        assert calc_out["outputs"]["result"] == 2.0


@pytest.mark.asyncio
async def test_stdio_manage_categories_live_reload_and_persistence(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)
    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", cli_categories=["everyday_starter"], index=idx)

        res = (
            await srv.call_tool(
                "manage_categories",
                {"action": "enable", "categories_csv": "luminance,typography"},
            )
        ).structured_content
        assert res["transport_mode"] == "stdio"
        assert res["persisted"] is True
        assert res["active_count"] == 14
        assert "luminance" in res["active_categories"]
        assert "typography" in res["active_categories"]

        cfg_path = get_global_config_path()
        assert cfg_path.is_file()
        assert cfg_path.parent.parent == tmp_path / "appdata" or cfg_path.parent.parent == tmp_path / "xdg"
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert "luminance" in saved["active_categories"]

        # Verify notify_tools_changed() and session.send_tool_list_changed() are invoked when ctx is bound
        mock_ctx = MagicMock()
        mock_ctx.headers = {}
        mock_ctx.notify_tools_changed = AsyncMock()
        mock_ctx.session = MagicMock()
        mock_ctx.session.send_tool_list_changed = AsyncMock()

        manage_fn = srv._tool_manager.get_tool("manage_categories").fn
        disable_res = (await manage_fn(action="disable", categories_csv="typography", ctx=mock_ctx)).model_dump()
        assert "typography" not in disable_res["active_categories"]
        mock_ctx.notify_tools_changed.assert_awaited_once()
        mock_ctx.session.send_tool_list_changed.assert_awaited_once()

        pack_res = (await manage_fn(action="enable_pack", categories_csv="design_media", ctx=mock_ctx)).model_dump()
        assert "color" in pack_res["active_categories"]

        reset_res = (await manage_fn(action="reset", ctx=mock_ctx)).model_dump()
        assert reset_res["active_count"] == 93
        assert reset_res["all_categories"] is True


def test_http_stateless_header_scoping_and_immutable_tool_manager(tmp_path, monkeypatch):
    _isolate_env(tmp_path, monkeypatch)

    created_servers: list[Any] = []
    import toolbox24_mcp.transports.http as http_mod

    orig_create = http_mod.create_server

    def _spy_create_server(*args: Any, **kwargs: Any) -> Any:
        srv = orig_create(*args, **kwargs)
        created_servers.append(srv)
        return srv

    monkeypatch.setattr(http_mod, "create_server", _spy_create_server)

    with CatalogIndex(mode="http") as idx:
        app = create_http_app(index=idx)
        assert len(created_servers) == 1
        http_srv = created_servers[0]
        initial_conv_desc = http_srv._tool_manager.get_tool("convert_units").description
        initial_search_desc = http_srv._tool_manager.get_tool("search_tools").description
        assert "X-Toolbox24-Categories" in initial_conv_desc
        assert "X-Toolbox24-Categories" in initial_search_desc

        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            h_json = health.json()
            assert h_json["status"] == "ok"
            assert h_json["stateless"] is True
            assert h_json["categories"] == 93

            init_msg = _mcp_post(
                client,
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
                req_id=1,
            )
            assert init_msg["result"]["serverInfo"]["name"] == "toolbox24"

            list_msg = _mcp_post(client, "tools/list", {}, req_id=2)
            assert len(list_msg["result"]["tools"]) == 8

            # Caller A scoped to temperature
            call_a = _mcp_post(
                client,
                "tools/call",
                {"name": "list_categories", "arguments": {"include_inactive": False}},
                req_id=3,
                extra_headers={"X-Toolbox24-Categories": "temperature"},
            )
            sc_a = call_a["result"]["structuredContent"]
            assert [c["slug"] for c in sc_a["categories"]] == ["temperature"]
            assert sc_a["scope_source"] == "header:X-Toolbox24-Categories"

            # Caller B scoped to electric-potential
            call_b = _mcp_post(
                client,
                "tools/call",
                {"name": "list_categories", "arguments": {"include_inactive": False}},
                req_id=4,
                extra_headers={"X-Toolbox24-Categories": "electric-potential"},
            )
            sc_b = call_b["result"]["structuredContent"]
            assert [c["slug"] for c in sc_b["categories"]] == ["electric-potential"]

            # manage_categories over HTTP MUST NOT mutate _tool_manager or write config.json
            manage_http = _mcp_post(
                client,
                "tools/call",
                {
                    "name": "manage_categories",
                    "arguments": {"action": "enable", "categories_csv": "luminance"},
                },
                req_id=5,
                extra_headers={"X-Toolbox24-Categories": "temperature"},
            )
            m_sc = manage_http["result"]["structuredContent"]
            assert m_sc["transport_mode"] == "http"
            assert m_sc["persisted"] is False
            assert m_sc["active_categories"] == ["temperature"]
            assert "luminance" in m_sc["requested_categories"]
            assert not get_global_config_path().exists()

            # Concurrent interleaved callers with distinct X-Toolbox24-Categories headers
            def _worker(args: tuple[int, str, list[str]]) -> tuple[list[str], str]:
                rid, header_val, _expected = args
                msg = _mcp_post(
                    client,
                    "tools/call",
                    {"name": "list_categories", "arguments": {"include_inactive": False}},
                    req_id=rid,
                    extra_headers={"X-Toolbox24-Categories": header_val},
                )
                sc = msg["result"]["structuredContent"]
                return [c["slug"] for c in sc["categories"]], sc["scope_source"]

            jobs = [
                (100 + i, "temperature" if i % 2 == 0 else "luminance,typography", [])
                for i in range(12)
            ]
            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes = list(pool.map(_worker, jobs))

            for i, (slugs, src) in enumerate(outcomes):
                expected = ["temperature"] if i % 2 == 0 else ["luminance", "typography"]
                assert sorted(slugs) == sorted(expected)
                assert src == "header:X-Toolbox24-Categories"

            # Verify _tool_manager descriptions remained 100% immutable across all HTTP calls
            assert http_srv._tool_manager.get_tool("convert_units").description == initial_conv_desc
            assert http_srv._tool_manager.get_tool("search_tools").description == initial_search_desc
            list_after = _mcp_post(client, "tools/list", {}, req_id=999)
            assert list_after["result"]["tools"] == list_msg["result"]["tools"]

            # Out-of-scope convert_units with X-Toolbox24-Categories must fail with isError=True
            scoped_err = _mcp_post(
                client,
                "tools/call",
                {
                    "name": "convert_units",
                    "arguments": {"value": 10, "from_unit": "bar", "to_unit": "psi"},
                },
                req_id=1000,
                extra_headers={"X-Toolbox24-Categories": "length"},
            )
            assert scoped_err["result"]["isError"] is True
            assert "inactive" in scoped_err["result"]["content"][0]["text"].lower()

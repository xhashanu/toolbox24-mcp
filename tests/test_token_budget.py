"""Token budget acceptance tests for the v0.2.0 6-tool MCP surface."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest
from mcp.types import ListToolsResult

from toolbox24_mcp.config import format_active_scope_hint
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server

MAX_TOOLS_LIST_TOKENS = 1_500
TARGET_TOOLS_LIST_TOKENS = 1_400


async def _measure_tools_list_payload(server: Any) -> tuple[str, int, int, dict[str, Any]]:
    tools = await server.list_tools()
    result_obj = ListToolsResult(tools=tools)
    payload = json.dumps(
        result_obj.model_dump(by_alias=True, exclude_none=True),
        separators=(",", ":"),
    )
    chars = len(payload)
    tokens = math.ceil(chars / 3.8)
    by_name = {t.name: t for t in tools}
    return payload, chars, tokens, by_name


@pytest.mark.asyncio
async def test_token_budget_stdio_10_active_categories(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        cats_10 = [
            "length",
            "weight",
            "temperature",
            "area",
            "volume",
            "speed",
            "time",
            "pressure",
            "energy",
            "power",
        ]
        srv = create_server(transport_mode="stdio", cli_categories=cats_10, index=idx)
        _, chars, tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_10_categories: chars={chars}, tokens={tokens}")

        assert len(by_name) == 6
        for name, tool in by_name.items():
            assert tool.input_schema is not None, f"{name} missing inputSchema"
        assert by_name["convert_units"].output_schema is not None
        assert tokens < TARGET_TOOLS_LIST_TOKENS
        assert tokens < MAX_TOOLS_LIST_TOKENS


@pytest.mark.asyncio
async def test_token_budget_stdio_all_93_active_categories(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", all_categories=True, index=idx)
        _, chars, tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_all_93_categories: chars={chars}, tokens={tokens}")

        assert len(by_name) == 6
        assert tokens < TARGET_TOOLS_LIST_TOKENS
        assert tokens < MAX_TOOLS_LIST_TOKENS


@pytest.mark.asyncio
async def test_token_budget_stdio_20_longest_category_slugs(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        all_cats = idx.get_all_categories()
        longest_20 = [
            c["slug"]
            for c in sorted(all_cats, key=lambda c: (-len(c["slug"]), c["slug"]))[:20]
        ]
        hint = format_active_scope_hint(set(longest_20), all_cats)
        assert len(hint) <= 320

        srv = create_server(transport_mode="stdio", cli_categories=longest_20, index=idx)
        _, chars, tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_20_longest_slugs: chars={chars}, tokens={tokens}")

        assert len(by_name) == 6
        assert tokens < TARGET_TOOLS_LIST_TOKENS
        assert tokens < MAX_TOOLS_LIST_TOKENS


@pytest.mark.asyncio
async def test_token_budget_http_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="http") as idx:
        srv = create_server(transport_mode="http", index=idx)
        _, chars, tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] http_mode: chars={chars}, tokens={tokens}")

        assert len(by_name) == 6
        for name, tool in by_name.items():
            assert tool.input_schema is not None, f"{name} missing inputSchema"
        assert by_name["convert_units"].output_schema is not None
        assert "X-Toolbox24-Categories" in (by_name["convert_units"].description or "")
        assert "X-Toolbox24-Categories" in (by_name["search_tools"].description or "")
        assert tokens < TARGET_TOOLS_LIST_TOKENS
        assert tokens < MAX_TOOLS_LIST_TOKENS


def test_scope_hint_strict_320_char_ceiling():
    with CatalogIndex(mode="stdio") as idx:
        all_cats = idx.get_all_categories()
        all_slugs = {c["slug"] for c in all_cats}
        longest_20 = {
            c["slug"]
            for c in sorted(all_cats, key=lambda c: (-len(c["slug"]), c["slug"]))[:20]
        }
        for sample in (set(), {"length"}, longest_20, all_slugs):
            hint = format_active_scope_hint(sample, all_cats)
            assert len(hint) <= 320

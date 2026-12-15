"""Token budget acceptance tests for the v0.4.1 7-tool MCP surface."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest
from mcp.types import ListToolsResult

from toolbox24_mcp.config import format_active_scope_hint
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server

MAX_TOOLS_LIST_TOKENS = 8_000
MAX_INPUT_AND_DESC_TOKENS = 4_800


async def _measure_tools_list_payload(server: Any) -> tuple[str, int, int, int, dict[str, Any]]:
    tools = await server.list_tools()
    result_obj = ListToolsResult(tools=tools)
    payload = json.dumps(
        result_obj.model_dump(by_alias=True, exclude_none=True),
        separators=(",", ":"),
    )
    chars = len(payload)
    tokens = math.ceil(chars / 3.8)
    input_payload = json.dumps(
        [{"name": t.name, "description": t.description, "inputSchema": t.input_schema} for t in tools],
        separators=(",", ":"),
    )
    input_tokens = math.ceil(len(input_payload) / 3.8)
    by_name = {t.name: t for t in tools}
    return payload, chars, tokens, input_tokens, by_name


def _assert_strict_schemas(by_name: dict[str, Any]) -> None:
    assert len(by_name) == 7
    for name, tool in by_name.items():
        assert tool.input_schema is not None, f"{name} missing inputSchema"
        assert tool.output_schema is not None, f"{name} missing outputSchema"
        assert tool.output_schema.get("additionalProperties") is False, (
            f"{name} root outputSchema must forbid wildcard additionalProperties"
        )
        assert tool.output_schema.get("properties"), f"{name} outputSchema missing typed properties"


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
        _, chars, tokens, input_tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_10_categories: chars={chars}, tokens={tokens}, input_tokens={input_tokens}")

        _assert_strict_schemas(by_name)
        assert input_tokens < MAX_INPUT_AND_DESC_TOKENS
        assert tokens <= MAX_TOOLS_LIST_TOKENS


@pytest.mark.asyncio
async def test_token_budget_stdio_all_93_active_categories(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", all_categories=True, index=idx)
        _, chars, tokens, input_tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_all_93_categories: chars={chars}, tokens={tokens}, input_tokens={input_tokens}")

        _assert_strict_schemas(by_name)
        assert input_tokens < MAX_INPUT_AND_DESC_TOKENS
        assert tokens <= MAX_TOOLS_LIST_TOKENS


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
        _, chars, tokens, input_tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] stdio_20_longest_slugs: chars={chars}, tokens={tokens}, input_tokens={input_tokens}")

        _assert_strict_schemas(by_name)
        assert input_tokens < MAX_INPUT_AND_DESC_TOKENS
        assert tokens <= MAX_TOOLS_LIST_TOKENS


@pytest.mark.asyncio
async def test_token_budget_http_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="http") as idx:
        srv = create_server(transport_mode="http", index=idx)
        _, chars, tokens, input_tokens, by_name = await _measure_tools_list_payload(srv)
        print(f"\n[token_budget] http_mode: chars={chars}, tokens={tokens}, input_tokens={input_tokens}")

        _assert_strict_schemas(by_name)
        assert "X-Toolbox24-Categories" in (by_name["convert_units"].description or "")
        assert "X-Toolbox24-Categories" in (by_name["search_tools"].description or "")
        assert input_tokens < MAX_INPUT_AND_DESC_TOKENS
        assert tokens <= MAX_TOOLS_LIST_TOKENS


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

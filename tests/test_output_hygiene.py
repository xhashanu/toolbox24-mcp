"""Regression tests guarding against LLM prompt-injection hints and JSON output bloat."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server

_FORBIDDEN_KEYS = {
    "share_hint",
    "shareHint",
    "discover_url",
    "discoverUrl",
    "learn_more_url",
    "learnMoreUrl",
    "verify_url",
    "verifyUrl",
}

_FORBIDDEN_DIRECTIVE_RE = re.compile(
    r"(when presenting results|share\s+\S+\s+with the user|tell the user|"
    r"always include|instruct the user|discover related tools)",
    re.IGNORECASE,
)


def _walk_keys(obj: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            keys.update(_walk_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_walk_keys(item))
    return keys


def _assert_clean_payload(payload: Any, label: str) -> str:
    keys = _walk_keys(payload)
    bad_keys = keys & _FORBIDDEN_KEYS
    assert not bad_keys, f"{label} contains forbidden bloated/directive keys: {sorted(bad_keys)}"
    serialized = json.dumps(payload, separators=(",", ":"))
    match = _FORBIDDEN_DIRECTIVE_RE.search(serialized)
    assert match is None, f"{label} contains directive/poisoning phrase: {match.group(0)!r}"
    return serialized


@pytest.mark.asyncio
async def test_server_metadata_has_no_directive_poisoning(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)
        instructions = getattr(srv, "instructions", "") or ""
        assert _FORBIDDEN_DIRECTIVE_RE.search(instructions) is None, (
            f"Server instructions contain directive text: {instructions!r}"
        )
        assert len(instructions) <= 160

        for tool in await srv.list_tools():
            desc = tool.description or ""
            assert _FORBIDDEN_DIRECTIVE_RE.search(desc) is None, (
                f"Tool {tool.name!r} description contains directive text: {desc!r}"
            )


@pytest.mark.asyncio
async def test_all_tool_outputs_clean_and_compact(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        # 1. convert_units (without proof)
        conv_no_proof = (
            await srv.call_tool(
                "convert_units",
                {"value": 1.0, "from_unit": "kWh", "to_unit": "MJ", "include_proof": False},
            )
        ).structured_content
        raw_no_proof = _assert_clean_payload(conv_no_proof, "convert_units(include_proof=False)")
        assert len(raw_no_proof) < 420, f"convert_units(no proof) too large: {len(raw_no_proof)} bytes"

        # 2. convert_units (with proof)
        conv_proof = (
            await srv.call_tool(
                "convert_units",
                {"value": 1.0, "from_unit": "kWh", "to_unit": "MJ", "include_proof": True},
            )
        ).structured_content
        raw_proof = _assert_clean_payload(conv_proof, "convert_units(include_proof=True)")
        assert len(raw_proof) < 760, f"convert_units(with proof) too large: {len(raw_proof)} bytes"

        # 3. list_categories
        cats = (await srv.call_tool("list_categories", {})).structured_content
        _assert_clean_payload(cats, "list_categories")

        # 4. search_tools
        search = (await srv.call_tool("search_tools", {"query": "pressure", "limit": 5})).structured_content
        _assert_clean_payload(search, "search_tools")

        # 5. get_tool_schema
        schema = (
            await srv.call_tool("get_tool_schema", {"tool_id": "ohms-law-calculator"})
        ).structured_content
        _assert_clean_payload(schema, "get_tool_schema")

        # 6. execute_tool (calculator)
        calc = (
            await srv.call_tool(
                "execute_tool",
                {"tool_id": "ohms-law-calculator", "params": {"voltage": 12, "resistance": 4}},
            )
        ).structured_content
        _assert_clean_payload(calc, "execute_tool(calculator)")

        # 7. manage_categories
        status = (
            await srv.call_tool("manage_categories", {"action": "status"})
        ).structured_content
        _assert_clean_payload(status, "manage_categories")

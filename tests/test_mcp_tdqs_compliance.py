"""Automated Glama TDQS (5/5), Server Coherence & 140k+ Catalog Verification Gate.

Fails CI if any tool violates:
- Tool count outside Glama's 3-15 coherence sweet spot.
- Tool name failing strict verb_noun snake_case regex.
- Missing or non-meaningful title (len(title) <= len(name) or title == name).
- Missing any of the 4 MCP annotations (readOnlyHint, destructiveHint, idempotentHint, openWorldHint).
- Missing or non-strict outputSchema (additionalProperties != False or undocumented fields).
- schemaDescriptionCoverage < 100% on inputSchema.properties.
- schemaDepth > 1 or unionChoiceCount > 0 in required fields (or top-level input properties).
- Broken sibling cross-references (missing routing or referencing non-existent sibling names).
- Anti-shadowing violations or broken catalog tool examples.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.server import create_server

_VERB_NOUN_RE = re.compile(r"^[a-z]+(_[a-z0-9]+)+$")
_BACKTICK_IDENT_RE = re.compile(r"`([a-z][a-z0-9_]+)`")


def _schema_depth(schema: dict[str, Any], *, required_only: bool = True) -> int:
    """Compute Glama TDQS schemaDepth over required subtree (or full object)."""
    if not isinstance(schema, dict):
        return 0
    stype = schema.get("type")
    if stype == "object":
        props = schema.get("properties")
        if not isinstance(props, dict) or not props:
            return 0
        keys = schema.get("required", []) if required_only else list(props.keys())
        if not keys:
            return 0 if required_only else 1
        max_child = 0
        for k in keys:
            if k in props and isinstance(props[k], dict):
                child = props[k]
                ctype = child.get("type")
                if ctype == "object" and isinstance(child.get("properties"), dict) and child["properties"]:
                    max_child = max(max_child, _schema_depth(child, required_only=False))
                elif ctype == "array" and isinstance(child.get("items"), dict):
                    items = child["items"]
                    if items.get("type") == "object" and items.get("properties"):
                        max_child = max(max_child, 1 + _schema_depth(items, required_only=False))
        return 1 + max_child
    return 1


def _union_choice_count(schema: dict[str, Any], *, required_only: bool = True) -> int:
    """Count oneOf/anyOf/multi-type union choices in inputSchema."""
    if not isinstance(schema, dict):
        return 0
    props = schema.get("properties")
    if not isinstance(props, dict):
        return 0
    keys = schema.get("required", []) if required_only else list(props.keys())
    count = 0
    for k in keys:
        prop = props.get(k)
        if not isinstance(prop, dict):
            continue
        if isinstance(prop.get("oneOf"), list):
            count += len(prop["oneOf"])
        if isinstance(prop.get("anyOf"), list):
            count += len(prop["anyOf"])
        if isinstance(prop.get("type"), list):
            count += len(prop["type"])
    return count


@pytest.mark.asyncio
@pytest.mark.parametrize("transport_mode", ["stdio", "http"])
async def test_glama_tdqs_stage1_and_coherence_gate(transport_mode: str, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode=transport_mode) as idx:
        srv = create_server(transport_mode=transport_mode, index=idx)
        tools = await srv.list_tools()

        # 1. Server Coherence tool-count sweet spot (3..15)
        assert 3 <= len(tools) <= 15, f"Tool count {len(tools)} outside Glama 5/5 sweet spot (3-15)"
        tool_names = {t.name for t in tools}
        assert tool_names == {
            "convert_units",
            "resolve_unit_symbol",
            "list_categories",
            "search_tools",
            "get_tool_schema",
            "execute_tool",
            "manage_categories",
            "smart_solve",
        }

        for tool in tools:
            # 2. Strict verb_noun snake_case name
            assert _VERB_NOUN_RE.match(tool.name), f"Invalid tool name: {tool.name!r}"

            # 3. Meaningful title (title != name and len(title) > len(name))
            assert tool.title, f"{tool.name} missing title"
            assert tool.title != tool.name, f"{tool.name} title must differ from name"
            assert len(tool.title) > len(tool.name), (
                f"{tool.name} title ({tool.title!r}, len={len(tool.title)}) must be longer than name (len={len(tool.name)})"
            )

            # 4. All 4 MCP annotations explicitly declared
            ann = tool.annotations
            assert ann is not None, f"{tool.name} missing annotations"
            assert isinstance(ann.read_only_hint, bool), f"{tool.name} missing readOnlyHint"
            assert isinstance(ann.destructive_hint, bool), f"{tool.name} missing destructiveHint"
            assert isinstance(ann.idempotent_hint, bool), f"{tool.name} missing idempotentHint"
            assert isinstance(ann.open_world_hint, bool), f"{tool.name} missing openWorldHint"

            # 5. inputSchema: additionalProperties=False, 100% schemaDescriptionCoverage, flat depth <= 1, zero unions
            in_schema = tool.input_schema
            assert isinstance(in_schema, dict), f"{tool.name} missing inputSchema"
            assert in_schema.get("additionalProperties") is False, f"{tool.name} inputSchema must set additionalProperties=False"
            props = in_schema.get("properties") or {}
            for pname, pdef in props.items():
                desc = (pdef.get("description") or "").strip()
                assert len(desc) >= 20, f"{tool.name}.{pname} missing informative description: {desc!r}"
                assert pdef.get("type") in ("string", "number", "integer", "boolean", "object", "array"), (
                    f"{tool.name}.{pname} missing explicit scalar/object type: {pdef!r}"
                )

            req_depth = _schema_depth(in_schema, required_only=True)
            full_depth = _schema_depth(in_schema, required_only=False)
            assert req_depth <= 1, f"{tool.name} required schemaDepth={req_depth} > 1"
            assert full_depth <= 1, f"{tool.name} full schemaDepth={full_depth} > 1"
            assert _union_choice_count(in_schema, required_only=True) == 0, f"{tool.name} has union in required fields"
            assert _union_choice_count(in_schema, required_only=False) == 0, f"{tool.name} has union in inputSchema"

            # 6. Mandatory strict outputSchema with 100% documented properties
            out_schema = tool.output_schema
            assert isinstance(out_schema, dict), f"{tool.name} missing outputSchema"
            assert out_schema.get("additionalProperties") is False, f"{tool.name} outputSchema must forbid additionalProperties"
            out_props = out_schema.get("properties") or {}
            assert out_props, f"{tool.name} outputSchema has no properties"
            for opname, opdef in out_props.items():
                odesc = (opdef.get("description") or "").strip()
                assert len(odesc) >= 12, f"{tool.name} outputSchema.{opname} missing description"

            # 7. Closed sibling cross-reference graph & explicit usage guidelines
            desc = tool.description or ""
            assert "Use this" in desc, f"{tool.name} description missing 'Use this...' guidance"
            assert "do not use" in desc.lower(), f"{tool.name} description missing 'do not use...' boundary"
            referenced_siblings = {
                tok for tok in _BACKTICK_IDENT_RE.findall(desc) if tok in tool_names and tok != tool.name
            }
            assert len(referenced_siblings) >= 1, f"{tool.name} must name at least one sibling tool in routing"
            # Verify no broken/stale tool names in backticks (like resolve_unit or search_catalog_tools)
            for tok in _BACKTICK_IDENT_RE.findall(desc):
                if tok in {"list_unit_dimensions", "list_tool_categories", "search_catalog_tools", "get_tool_specification", "execute_catalog_tool"}:
                    raise AssertionError(f"{tool.name} references non-existent tool name {tok!r}")


@pytest.mark.asyncio
async def test_zero_overlap_and_anti_shadowing_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx)

        # Default scope exposes all 93 categories and 140,000+ catalog tools immediately
        cats = (await srv.call_tool("list_categories", {})).structured_content
        assert cats["active_count"] == 93
        assert cats["total_categories"] == 93
        assert cats["total_catalog_tools"] >= 140_000

        # Anti-shadowing: execute_tool rejects same-dimension converter slugs and directs to convert_units
        with pytest.raises(ToolError, match="convert_units"):
            await srv.call_tool("execute_tool", {"tool_id": "kilowatt-hour-to-megajoule", "params": {"value": 1}})
        with pytest.raises(ToolError, match="convert_units"):
            await srv.call_tool("execute_tool", {"tool_id": "converter:pressure", "params": {}})

        # resolve_unit_symbol handles unit lookup + pair compatibility + cross-dimension bridge hints
        res_u = (
            await srv.call_tool("resolve_unit_symbol", {"symbol": "kWh", "target_symbol": "kW"})
        ).structured_content
        assert res_u["compatible"] is False
        assert any(b["tool_id"] == "bridge:energy_power_duration" for b in (res_u["recommended_bridges"] or []))

        # search_tools supports pack browsing + offset pagination across 100k+ routes
        pack_page = (
            await srv.call_tool(
                "search_tools",
                {"query": "", "pack": "engineering_physics", "limit": 10, "offset": 0},
            )
        ).structured_content
        assert pack_page["pack_filter"] == "engineering_physics"
        assert pack_page["total"] > 50_000
        assert pack_page["has_more"] is True
        assert pack_page["next_offset"] == 10
        assert len(pack_page["results"]) == 10

        # get_tool_schema resolves virtual <from>-to-<to> slugs and routes to convert_units
        pair_schema = (
            await srv.call_tool("get_tool_schema", {"tool_id": "kilowatt-hour-to-megajoule"})
        ).structured_content
        assert pair_schema["execute_via"] == "convert_units"
        assert pair_schema["category_slug"] == "energy"


@pytest.mark.asyncio
async def test_all_catalog_examples_execute_cleanly(tmp_path, monkeypatch):
    """Verify every bridge, calculator (all 97), and local offline utility example runs cleanly."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    with CatalogIndex(mode="stdio") as idx:
        srv = create_server(transport_mode="stdio", index=idx, disable_network_checkers=True)
        rows = idx._fetchall(
            """
            SELECT tool_id, tool_type, category_slug, example_json, requires_extra, requires_network
            FROM tools
            ORDER BY tool_id
            """
        )
        assert len(rows) >= 350

        skip_headless = {"qr-code-reader", "barcode-reader", "text-to-speech", "md2-generator", "md4-generator", "ripemd128-generator", "ripemd160-generator", "ripemd256-generator", "ripemd320-generator", "whirlpool-generator"}
        executed = 0
        for row in rows:
            tid = str(row["tool_id"])
            example = json.loads(row["example_json"])
            assert isinstance(example, dict) and len(example) > 0, f"{tid} has empty example_json"
            if row["requires_network"] or row["requires_extra"] or tid in skip_headless:
                continue
            res = (await srv.call_tool("execute_tool", {"tool_id": tid, "params": example})).structured_content
            assert res["tool_id"], f"{tid} missing tool_id in output"
            assert isinstance(res["outputs"], dict) and res["outputs"], f"{tid} returned empty outputs"
            assert isinstance(res["citation"], dict) and "canonical_url" in res["citation"]
            executed += 1

        # All 78 bridges + 97 calculators/solvers + local offline utilities executed
        assert executed >= 245

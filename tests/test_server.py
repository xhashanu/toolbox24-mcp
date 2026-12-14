"""MCP protocol tests verifying tool registration, annotations, outputSchema, and isError."""

from __future__ import annotations

import json

import pytest

from toolbox24_mcp.server import mcp


@pytest.mark.asyncio
async def test_tools_registered_with_annotations_and_output_schema():
    tools = await mcp.list_tools()
    by_name = {t.name: t for t in tools}
    assert "convert_unit" in by_name
    assert "list_quantities" in by_name

    conv = by_name["convert_unit"]
    assert conv.annotations is not None
    assert conv.annotations.read_only_hint is True
    assert conv.annotations.idempotent_hint is True
    assert conv.annotations.destructive_hint is False
    assert conv.output_schema is not None


@pytest.mark.asyncio
async def test_convert_unit_returns_structured_and_text_content():
    result = await mcp.call_tool(
        "convert_unit",
        {"value": 1.0, "from_unit": "kWh", "to_unit": "MJ"},
    )
    assert len(result.content) >= 1
    parsed = json.loads(result.content[0].text)
    assert parsed["value"] == pytest.approx(3.6, rel=1e-12)
    assert parsed["citation"]["standard"] == "ISO 80000"
    assert parsed["citation"]["nist_reference"] == "NIST SP 811"
    assert parsed["citation"]["codata_version"] == "2022"
    assert parsed["citation"]["canonical_url"].startswith("https://www.toolbox24.org/")
    assert result.structured_content["value"] == pytest.approx(3.6, rel=1e-12)


@pytest.mark.asyncio
async def test_convert_unit_domain_error_raises_tool_error():
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="Dimensional mismatch"):
        await mcp.call_tool(
            "convert_unit",
            {"value": 5.0, "from_unit": "kilogram", "to_unit": "second"},
        )


@pytest.mark.asyncio
async def test_list_quantities_summary_and_detail():
    summary_res = await mcp.call_tool("list_quantities", {})
    summary = summary_res.structured_content
    assert summary["total_quantities"] >= 70
    assert len(summary["quantities"]) == summary["total_quantities"]

    detail_res = await mcp.call_tool("list_quantities", {"quantity": "energy"})
    detail = detail_res.structured_content
    assert detail["quantity_detail"]["quantity"] == "energy"
    assert len(detail["units"]) > 10

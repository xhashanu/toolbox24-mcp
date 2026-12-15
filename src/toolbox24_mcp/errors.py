"""Self-correcting domain ToolError helpers with FTS5 suggestions and sibling routing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mcp.server.mcpserver.exceptions import ToolError

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex


def raise_unknown_unit_error(
    token: str,
    role: str,
    index: CatalogIndex,
    category_slug: str | None = None,
) -> None:
    """Raise a self-correcting ToolError for an unknown unit with top FTS5 suggestions."""
    search_res = index.search_tools(
        query=token,
        category=category_slug,
        tool_type="converter",
        limit=5,
        include_inactive=True,
    )
    suggestions: list[str] = []
    for item in search_res.get("results", []):
        if item.get("result_type") == "unit":
            sym = item.get("symbol") or item.get("unit_key")
            suggestions.append(f"{item['unit_key']} ({sym}) [{item['category_slug']}]")
        elif item.get("result_type") == "category":
            suggestions.append(f"category:{item['category_slug']}")

    base = (
        f"Unknown {role} unit {token!r} in category {category_slug!r}."
        if category_slug
        else f"Unknown {role} unit {token!r}."
    )
    if suggestions:
        raise ToolError(
            f"{base} Did you mean: {', '.join(suggestions[:5])}? "
            f"Call resolve_unit_symbol(symbol={token!r}) to inspect canonical unit codes."
        )
    raise ToolError(
        f"{base} Call resolve_unit_symbol(symbol={token!r}) or "
        f"search_tools(query={token!r}, tool_type='converter') to find valid unit codes."
    )


def raise_dimensional_mismatch_error(
    from_token: str,
    to_token: str,
    from_categories: list[str],
    to_categories: list[str],
    index: CatalogIndex,
) -> None:
    """Raise a self-correcting ToolError for dimensional mismatch, suggesting bridges if available."""
    base = (
        f"Dimensional mismatch: {from_token!r} belongs to {from_categories}, "
        f"while {to_token!r} belongs to {to_categories}."
    )
    bridges = index.find_bridges_between(from_categories, to_categories)
    if bridges:
        hints = "; ".join(
            f"execute_tool(tool_id={b['tool_id']!r}, params={{'value': ..., 'input_unit': {from_token!r}, 'direction': {b['direction']!r}}}) [{b['governing_law']}]"
            for b in bridges[:2]
        )
        raise ToolError(f"{base} Cross-dimension Engineering Bridge available: {hints}.")
    raise ToolError(
        f"{base} Call resolve_unit_symbol(symbol={from_token!r}, target_symbol={to_token!r}) or "
        "search_tools(tool_type='bridge') to find coupled engineering formulas."
    )


def raise_unknown_tool_error(tool_id: str, index: CatalogIndex) -> None:
    """Raise a self-correcting ToolError for an unknown tool_id with FTS5 suggestions."""
    clean = tool_id.removeprefix("bridge:").replace("_", " ").replace("-", " ")
    search_res = index.search_tools(query=clean, limit=5, include_inactive=True)
    suggestions = [
        str(r["tool_id"])
        for r in search_res.get("results", [])
        if r.get("tool_id") and r.get("execute_via") == "execute_tool"
    ]
    if suggestions:
        raise ToolError(
            f"Unknown tool_id: {tool_id!r}. Closest matches: {', '.join(suggestions[:5])}. "
            "Call search_tools() to browse valid tool_id identifiers."
        )
    raise ToolError(
        f"Unknown tool_id: {tool_id!r}. Call search_tools(query=...) to find valid bridge, "
        "calculator, or utility identifiers, or call convert_units for unit conversions."
    )

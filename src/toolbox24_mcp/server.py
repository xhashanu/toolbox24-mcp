"""ToolBox24 MCP Server — 7-tool 5/5 TDQS surface, 140k+ catalog, MCP Resources & dual transports."""

from __future__ import annotations

import argparse
import importlib
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from toolbox24_mcp import __version__
from toolbox24_mcp.config import (
    GROUP_ORDER,
    GROUP_SHORT_LABELS,
    PACKS,
    ActiveConfig,
    reset_global_config,
    resolve_config,
    save_global_config,
)
from toolbox24_mcp.errors import raise_unknown_tool_error
from toolbox24_mcp.index.search import CatalogIndex
from toolbox24_mcp.models import (
    ConvertResult,
    ExecuteToolResult,
    ListCategoriesResult,
    ManageCategoriesResult,
    ResolveUnitResult,
    SearchToolsResult,
    ToolSchemaResult,
    strip_schema_titles,
)
from toolbox24_mcp.resources import register_resources

OFFLINE_READ_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

MANAGE_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

_CONVERT_DESC = (
    "Convert a numeric magnitude between two compatible physical, affine temperature, reciprocal, radix, "
    "color, or currency units using exact ISO 80000 and NIST SP 811 factors. "
    "Use this when both unit symbols are known and you need a verified single conversion; do not use to "
    "disambiguate unknown unit symbols or check cross-dimension compatibility (use `resolve_unit_symbol` instead), "
    "browse supported dimensions (use `list_categories` instead), or run multi-item batches, Engineering Bridges, "
    "calculators, or utilities (use `search_tools` and `execute_tool` instead). "
    "Both `from_unit` and `to_unit` must share a physical dimension (obtain canonical codes from `resolve_unit_symbol`, "
    "e.g., `'kWh'`, `'MJ'`, `'psig'`, `'Δ°C'`); pass `value_exact_str` when trailing significant digits matter, and "
    "omit `precision` to default to 8 significant digits. "
    "Executes locally with zero network calls, no authentication, no rate limits, and deterministic Decimal/Fraction "
    "arithmetic; unrecognized codes or dimensional mismatches return a structured `isError` response with closest "
    "unit suggestions or cross-dimension `execute_tool` bridge hints."
)

_RESOLVE_UNIT_DESC = (
    "Resolve ambiguous unit aliases, Unicode/SI micro prefixes (such as `'uF'` vs `'UF'`, `'μm'`, `'Δ°C'`, `'psig'`), "
    "or colloquial names into exact canonical unit codes, and optionally verify dimensional compatibility between two symbols. "
    "Use this before calling `convert_units` whenever a unit symbol is uncertain or when checking whether two quantities "
    "require a physical Engineering Bridge; do not use to compute a numeric conversion (use `convert_units` instead), "
    "list all 93 categories (use `list_categories` instead), or inspect calculator/bridge schemas (use `get_tool_schema` instead). "
    "Provide `symbol` to inspect every matching category and SI factor; supply optional `target_symbol` to test pair "
    "compatibility and receive exact `bridge:<id>` recommendations for `execute_tool` when dimensions differ, or filter "
    "by `category` obtained from `list_categories`. "
    "Executes locally against the embedded SQLite catalog in under 2 ms with zero network calls and no authentication, "
    "returning normalized disambiguation guidance even when no unit matches."
)

_LIST_CATEGORIES_DESC = (
    "List the 93 ToolBox24 metrology dimensions, calculator/utility categories, 9 scientific discipline groups, and "
    "7 domain packs with unit counts, active route counts, and total addressable catalog size (140,000+ tools). "
    "Use this as the sole directory to discover valid `category`, `group`, and `pack` slugs or inspect which categories "
    "are currently active; do not use to change active category scope (use `manage_categories` instead), search or paginate "
    "individual tools (use `search_tools` instead), or look up individual unit symbols (use `resolve_unit_symbol` instead). "
    "All parameters are optional: filter by `group` (e.g., `'mechanics_metrology'` or `'Mech'`), `pack` (e.g., "
    "`'engineering_physics'`, `'lab_scientific'`), or `kind` (`'converter'`, `'calculator'`, `'utility'`), and set "
    "`include_inactive=false` to restrict output to active categories only. "
    "Executes locally in under 2 ms with zero network calls and no authentication; invalid group or pack slugs return a "
    "structured `isError` listing every valid option."
)

_SEARCH_TOOLS_DESC = (
    "Search or paginate across the 140,000+ ToolBox24 catalog—including 139,800+ unit-conversion routes, 78 Multi-Variable "
    "Engineering Bridges, 97 scientific/engineering/math calculators and reference solvers, and 175 developer/text/encoding/media utilities. "
    "Use this to find exact `tool_id` identifiers or browse all tools within a specific `category`, `pack`, `sub_category`, or `tool_type`; "
    "do not use to inspect a tool's full parameter schema (use `get_tool_schema` instead), execute a tool (use `execute_tool` instead), "
    "run a known unit conversion (use `convert_units` instead), or list high-level category metadata (use `list_categories` instead). "
    "Pass a keyword or unit-pair `query` (e.g., `'reynolds'`, `'steam table'`, `'mpg to l/100km'`) or leave `query` empty to browse "
    "deterministically with `pack`, `category`, `sub_category`, or `tool_type` filters (obtain valid slugs from `list_categories`); "
    "paginate large result sets with `limit` (default 10, max 25) and `offset` (default 0). "
    "Executes locally via SQLite FTS5 and O(1) virtual route indexing in under 5 ms with zero network calls; invalid pack or "
    "category filters return a structured `isError` with valid slugs."
)

_GET_SCHEMA_DESC = (
    "Retrieve the exact input JSON Schema, parameter constraints, governing formula, ISO standard, and a verified runnable "
    "example for one catalog `tool_id` before calling `execute_tool`. "
    "Use this for any `bridge:<id>`, calculator, scientific reference solver, utility, `converter:<category>`, `<from>-to-<to>` "
    "converter route slug, or `'pipeline'`; do not use to search or discover tools (use `search_tools` instead), resolve "
    "ambiguous unit symbols or check pair compatibility (use `resolve_unit_symbol` instead), or run computations (use "
    "`execute_tool` or `convert_units` instead). "
    "Obtain valid `tool_id` values from `search_tools` (e.g., `'reynolds-number-calculator'`, `'bridge:pressure_hydraulic_force'`, "
    "`'darcy-weisbach-drop'`, `'batch-unit-converter'`, `'pipeline'`); check the returned `execute_via` field to confirm whether "
    "to invoke `execute_tool` or `convert_units`. "
    "Executes locally against the embedded SQLite catalog with zero network calls or authentication; unknown IDs return a "
    "structured `isError` listing the top 5 closest matching `tool_id` values."
)

_EXECUTE_TOOL_DESC = (
    "Execute one non-unit-conversion tool from the ToolBox24 catalog—including 78 Multi-Variable Engineering Bridges, "
    "97 scientific/engineering/math calculators and reference solvers (ASME pipes, IAPWS-IF97 steam, ASTM B258 AWG, "
    "Sellmeier optics, CODATA 2022/IAEA), 175 utilities, `'batch-unit-converter'`, or multi-step `'pipeline'` chains. "
    "Use this after retrieving the tool's parameter specification from `get_tool_schema`; do not use for single same-dimension "
    "unit conversions (use `convert_units` instead), discovering `tool_id`s (use `search_tools` instead), or inspecting schemas "
    "(use `get_tool_schema` instead). "
    "Pass an exact `tool_id` obtained from `search_tools` and a `params` object conforming to `get_tool_schema` (omitting `params` "
    "defaults to `{}` for tools with default presets). "
    "All bridges, calculators, datasets, and local utilities execute offline with deterministic arithmetic, engineering diagnostics, "
    "and a 5-second pipeline deadline (SSRF-guarded network checkers query public hosts unless disabled); passing a same-dimension "
    "converter slug or invalid parameters returns a structured `isError` routing to `convert_units` or listing closest valid tools/presets."
)

_MANAGE_CATEGORIES_DESC = (
    "Mutate or reset which of the 93 ToolBox24 categories and 7 domain packs are active in the current session "
    "(persisting to `config.json` in stdio mode, or returning a ready-to-use `X-Toolbox24-Categories` header in stateless HTTP mode). "
    "Use this only when narrowing or restoring active category scope via `action` (`'enable'`, `'disable'`, `'enable_pack'`, or `'reset'`); "
    "do not use to inspect active categories, discipline groups, or pack lists (use `list_categories` instead) or to search tools "
    "(use `search_tools` instead). "
    "Supply `categories_csv` as a comma-separated list of category slugs or pack names obtained from `list_categories` "
    "(e.g., `'pressure,torque'` or `'engineering_physics'`; omit `categories_csv` when `action='reset'` to restore all 93 categories). "
    "Executes locally with zero network calls and emits `notifications/tools/list_changed` in stdio mode; unknown category or "
    "pack names return a structured `isError` without modifying persisted configuration."
)

_HTTP_SCOPE_NOTE = " In stateless HTTP mode, pass the `X-Toolbox24-Categories` header per request to narrow scope."


def _get_header_categories(ctx: Context | None) -> str | None:
    """Safely extract the ``X-Toolbox24-Categories`` header from an HTTP Context."""
    if ctx is None:
        return None
    try:
        headers = ctx.headers
    except (ValueError, AttributeError):
        return None
    if not headers:
        return None
    for key, val in headers.items():
        if str(key).lower() == "x-toolbox24-categories":
            cleaned = str(val).strip()
            return cleaned or None
    return None


def _normalize_slug(token: str) -> str:
    return token.strip().lower().replace("_", "-").replace(" ", "-")


def _resolve_group_filter(group: str | None) -> str | None:
    if group is None or not group.strip():
        return None
    raw = group.strip()
    norm = raw.lower().replace("-", "_").replace(" ", "_")
    if norm in GROUP_ORDER:
        return norm
    for g_key, short_lbl in GROUP_SHORT_LABELS.items():
        if norm == short_lbl.lower():
            return g_key
    raise ToolError(f"Unknown discipline group {group!r}. Valid groups: {list(GROUP_ORDER)}.")


def _resolve_pack_filter(pack: str | None) -> str | None:
    if pack is None or not pack.strip():
        return None
    pack_key = pack.strip().lower().removeprefix("pack:").replace("-", "_")
    if pack_key not in PACKS:
        raise ToolError(
            f"Unknown pack {pack!r}. Available packs: {sorted(PACKS.keys())}. "
            "Call list_categories() to inspect every pack and its categories."
        )
    return pack_key


def _parse_csv_tokens(raw_csv: str) -> list[str]:
    return [part.strip() for part in str(raw_csv).split(",") if part.strip()]


def _expand_validated_categories(
    raw_csv: str,
    known_slugs: frozenset[str],
    action: str,
) -> set[str]:
    tokens = _parse_csv_tokens(raw_csv)
    if not tokens:
        raise ToolError(
            f"Parameter 'categories_csv' is required for action={action!r}. "
            "Obtain valid slugs from list_categories()."
        )
    selected: set[str] = set()
    for cleaned in tokens:
        low = cleaned.lower()
        if low in ("*", "all"):
            selected.update(known_slugs)
            continue
        pack_key = low.removeprefix("pack:").replace("-", "_")
        if pack_key in PACKS:
            selected.update(p for p in PACKS[pack_key] if p in known_slugs)
            continue
        slug = _normalize_slug(cleaned)
        if slug not in known_slugs:
            raise ToolError(
                f"Unknown category {cleaned!r}. Call list_categories() to see all 93 valid category slugs."
            )
        selected.add(slug)
    if not selected:
        raise ToolError(f"No valid categories provided for action={action!r}.")
    return selected


def _expand_validated_packs(
    raw_csv: str,
    known_slugs: frozenset[str],
) -> set[str]:
    tokens = _parse_csv_tokens(raw_csv)
    if not tokens:
        raise ToolError(
            f"Parameter 'categories_csv' (pack name) is required for action='enable_pack'. "
            f"Available packs: {sorted(PACKS.keys())}."
        )
    selected: set[str] = set()
    for cleaned in tokens:
        pack_key = cleaned.lower().removeprefix("pack:").replace("-", "_")
        if pack_key not in PACKS:
            raise ToolError(
                f"Unknown pack {cleaned!r}. Available packs: {sorted(PACKS.keys())}."
            )
        selected.update(p for p in PACKS[pack_key] if p in known_slugs)
    if not selected:
        raise ToolError("No valid pack names provided for action='enable_pack'.")
    return selected


def _compact_registered_tool_schemas(server: MCPServer) -> None:
    """Normalize registered tool input/output schemas for 100% TDQS & JSON Schema compliance."""
    for tool in server._tool_manager.list_tools():
        if isinstance(tool.parameters, dict):
            tool.parameters = strip_schema_titles(
                tool.parameters,
                unwrap_optional_nulls=True,
                is_root=True,
            )
        if isinstance(tool.output_schema, dict):
            tool.output_schema = strip_schema_titles(
                tool.output_schema,
                drop_defaults=True,
                unwrap_optional_nulls=False,
                is_root=True,
            )


def create_server(
    transport_mode: Literal["stdio", "http"] = "stdio",
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    index: CatalogIndex | None = None,
    disable_network_checkers: bool = False,
) -> MCPServer:
    """Create and configure the 7-tool 5/5 TDQS ToolBox24 MCPServer instance."""
    idx = index if index is not None else CatalogIndex(mode=transport_mode)
    all_cats_meta = idx.get_all_categories()
    known_slugs = frozenset(str(c["slug"]) for c in all_cats_meta)
    integrity = idx.get_catalog_integrity()
    catalog_sha = integrity.get("catalog_sha256", "")
    total_catalog_tools = idx.get_total_catalog_tools()

    session_cli_cats: list[str] | None = list(cli_categories) if cli_categories is not None else None
    session_all_cats: bool = bool(all_categories)

    def _resolve_request_config(ctx: Context | None) -> ActiveConfig:
        return resolve_config(
            cli_categories=session_cli_cats,
            all_categories=session_all_cats,
            header_categories=_get_header_categories(ctx),
            all_known_categories=known_slugs,
        )

    convert_desc = _CONVERT_DESC + (_HTTP_SCOPE_NOTE if transport_mode == "http" else "")
    search_desc = _SEARCH_TOOLS_DESC + (_HTTP_SCOPE_NOTE if transport_mode == "http" else "")
    execute_annotations = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=not disable_network_checkers,
    )

    instructions = (
        "ISO 80000 and NIST SP 811 scientific unit converter, engineering verifier, "
        "and 140,000+ tool catalog server across 93 categories, 78 Engineering Bridges, "
        "97 scientific/engineering calculators, and 175 utilities. "
        "Static manifests available via toolbox24:// resources."
    )
    if catalog_sha:
        instructions = f"{instructions} catalog_sha256={catalog_sha}"

    server = MCPServer(
        "toolbox24",
        version=__version__,
        instructions=instructions,
    )

    @server.tool(
        name="convert_units",
        title="Convert Physical Units (ISO 80000 / NIST SP 811)",
        description=convert_desc,
        annotations=OFFLINE_READ_ANNOTATIONS,
    )
    async def convert_units(
        value: Annotated[
            float,
            Field(
                description="Finite numeric magnitude to convert (must not be NaN or Infinity; negative values allowed where physically valid such as °C, °F, or gauge pressure down to vacuum).",
                examples=[1.0, 100.0, -40.0],
            ),
        ],
        from_unit: Annotated[
            str,
            Field(
                min_length=1,
                description="Canonical source unit symbol, key, or alias (e.g., 'kWh', 'psi', 'psig', 'degC', 'Δ°C', 'uF'). Must share a physical dimension with to_unit; call resolve_unit_symbol if unsure.",
                examples=["kWh", "psi", "degC", "uF"],
            ),
        ],
        to_unit: Annotated[
            str,
            Field(
                min_length=1,
                description="Canonical target unit symbol, key, or alias (e.g., 'MJ', 'Pa', 'bar', 'K', 'F'). Must share the physical dimension of from_unit.",
                examples=["MJ", "Pa", "K", "F"],
            ),
        ],
        category: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional category slug from list_categories (e.g., 'temperature-interval', 'volume', 'pressure') to disambiguate overloaded unit symbols.",
                examples=["pressure", "temperature-interval", "energy"],
            ),
        ] = None,
        precision: Annotated[
            int,
            Field(
                default=8,
                ge=0,
                le=15,
                description="Number of significant/decimal digits for rounding the returned numeric value (0-15, default 8). Does not affect value_exact.",
                examples=[6, 8, 12],
            ),
        ] = 8,
        include_proof: Annotated[
            bool,
            Field(
                default=True,
                description="When true (default), includes step-by-step coherent SI bridge derivation proof in si_derivation_proof.",
            ),
        ] = True,
        value_exact_str: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional exact decimal/radix/color string literal (e.g., '1.200', 'FF', '#2563eb') overriding numeric value to preserve trailing significant figures or non-decimal literals.",
                examples=["1.200", "FF", "#2563eb"],
            ),
        ] = None,
        ctx: Context | None = None,
    ) -> ConvertResult:
        """Convert a single quantity between compatible units with exact SI proof and citation."""
        cfg = _resolve_request_config(ctx)
        effective_pair_mode = (
            "strict" if cfg.source == "header:X-Toolbox24-Categories" else cfg.inactive_pair_mode
        )
        units_mod = importlib.import_module("toolbox24_mcp.engines.units")
        raw_val: float | str = value_exact_str if value_exact_str is not None and value_exact_str.strip() else value
        res = units_mod.convert_units(
            value=raw_val,
            from_unit=from_unit,
            to_unit=to_unit,
            category=category,
            precision=precision,
            include_proof=include_proof,
            index=idx,
            active_categories=cfg.active_categories,
            inactive_pair_mode=effective_pair_mode,
        )
        return ConvertResult(**res)

    @server.tool(
        name="resolve_unit_symbol",
        title="Resolve Unit Symbols, Aliases & Pair Compatibility",
        description=_RESOLVE_UNIT_DESC,
        annotations=OFFLINE_READ_ANNOTATIONS,
    )
    async def resolve_unit_symbol(
        symbol: Annotated[
            str,
            Field(
                min_length=1,
                description="Unit symbol, alias, Unicode glyph, or colloquial name to canonicalize (e.g., 'uF', 'μm', 'psig', 'Δ°C', 'BTU', 'fl oz', 'ton').",
                examples=["uF", "psig", "Δ°C", "BTU"],
            ),
        ],
        target_symbol: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional second unit symbol to test dimensional compatibility and discover cross-dimension Engineering Bridge tool_ids when dimensions differ.",
                examples=["F", "Pa", "kW"],
            ),
        ] = None,
        category: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional category slug from list_categories to restrict symbol resolution to one physical dimension.",
                examples=["pressure", "energy", "electrostatic-capacitance"],
            ),
        ] = None,
        ctx: Context | None = None,
    ) -> ResolveUnitResult:
        """Resolve unit symbols/aliases to canonical codes and check optional pair compatibility."""
        _ = ctx
        cat_filter = category.strip() if category and category.strip() else None
        if cat_filter is not None and idx.get_category(cat_filter) is None:
            raise ToolError(
                f"Unknown category {cat_filter!r}. Call list_categories() to see all 93 valid categories."
            )

        lookup = idx.reverse_lookup_unit(symbol)
        matches = lookup["matches"]
        if cat_filter is not None:
            cat_rec = idx.get_category(cat_filter)
            target_slug = cat_rec["slug"] if cat_rec else cat_filter
            matches = [m for m in matches if m["category_slug"] == target_slug]

        compatible: bool | None = None
        matching_categories: list[str] | None = None
        recommended_bridges: list[dict[str, str]] | None = None
        disambiguation: str | None = lookup.get("disambiguation")

        if target_symbol is not None and target_symbol.strip():
            pair_res = idx.resolve_unit_pair(symbol, target_symbol.strip(), category_slug=cat_filter)
            compatible = bool(pair_res["ok"])
            matching_categories = [m["category_slug"] for m in pair_res["matches"]]
            if pair_res.get("disambiguation"):
                disambiguation = pair_res["disambiguation"]
            if not compatible:
                recommended_bridges = idx.find_bridges_between(
                    pair_res["from_categories"],
                    pair_res["to_categories"],
                )

        return ResolveUnitResult(
            symbol=symbol,
            normalized=lookup["normalized"],
            total=len(matches),
            matches=matches,
            target_symbol=target_symbol.strip() if target_symbol and target_symbol.strip() else None,
            compatible=compatible,
            matching_categories=matching_categories,
            recommended_bridges=recommended_bridges,
            disambiguation=disambiguation,
        )

    @server.tool(
        name="list_categories",
        title="List Metrology Dimensions, Tool Categories & Domain Packs",
        description=_LIST_CATEGORIES_DESC,
        annotations=OFFLINE_READ_ANNOTATIONS,
    )
    async def list_categories(
        group: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional discipline group slug or short label (e.g., 'mechanics_metrology', 'Mech', 'thermodynamics_heat', 'Thermo', 'electromagnetism_circuits', 'EM').",
                examples=["mechanics_metrology", "Mech", "thermodynamics_heat"],
            ),
        ] = None,
        pack: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional domain pack slug (e.g., 'engineering_physics', 'lab_scientific', 'developer_infra', 'everyday_starter') to list only categories in that pack.",
                examples=["engineering_physics", "lab_scientific", "developer_infra"],
            ),
        ] = None,
        kind: Annotated[
            Literal["converter", "calculator", "utility"] | None,
            Field(
                default=None,
                description="Optional category kind filter: 'converter' (85 physical/unit dimensions), 'calculator' (scientific/engineering/math calculators), or 'utility' (7 developer/text/encoding/media categories).",
                examples=["converter", "calculator", "utility"],
            ),
        ] = None,
        include_inactive: Annotated[
            bool,
            Field(
                default=True,
                description="When true (default), lists all matching categories regardless of active scope; set false to list only currently active categories.",
            ),
        ] = True,
        ctx: Context | None = None,
    ) -> ListCategoriesResult:
        """List categories, discipline groups, and domain packs."""
        cfg = _resolve_request_config(ctx)
        target_group = _resolve_group_filter(group)
        target_pack = _resolve_pack_filter(pack)
        pack_set = frozenset(PACKS[target_pack]) if target_pack is not None else None

        filtered: list[dict[str, Any]] = []
        for cat in all_cats_meta:
            if target_group is not None and cat["discipline_group"] != target_group:
                continue
            if pack_set is not None and cat["slug"] not in pack_set:
                continue
            if kind is not None and cat["kind"] != kind:
                continue
            if not include_inactive and cat["slug"] not in cfg.active_categories:
                continue
            entry: dict[str, Any] = {
                "slug": cat["slug"],
                "name": cat["name"],
                "discipline_group": cat["discipline_group"],
                "kind": cat["kind"],
                "coherent_si_unit": cat["coherent_si_unit"],
                "unit_count": cat["unit_count"],
                "active_pair_count": cat["active_pair_count"],
                "tool_count": cat["tool_count"],
                "is_active": cat["slug"] in cfg.active_categories,
            }
            if cat["bridge_id"] is not None:
                entry["bridge_id"] = cat["bridge_id"]
            filtered.append(entry)

        return ListCategoriesResult(
            active_count=len(cfg.active_categories),
            total_categories=len(all_cats_meta),
            total_catalog_tools=total_catalog_tools,
            all_categories=cfg.all_categories,
            scope_source=cfg.source,
            group_filter=target_group,
            pack_filter=target_pack,
            kind_filter=kind,
            include_inactive=include_inactive,
            available_packs=sorted(PACKS.keys()),
            groups=[
                {
                    "group": g,
                    "short_label": GROUP_SHORT_LABELS.get(g, g),
                    "total": sum(1 for c in all_cats_meta if c["discipline_group"] == g),
                    "active": sum(
                        1
                        for c in all_cats_meta
                        if c["discipline_group"] == g and c["slug"] in cfg.active_categories
                    ),
                }
                for g in GROUP_ORDER
            ],
            categories=filtered,
        )

    @server.tool(
        name="search_tools",
        title="Search & Browse 100k+ Engineering Bridges, Calculators & Tools",
        description=search_desc,
        annotations=OFFLINE_READ_ANNOTATIONS,
    )
    async def search_tools(
        query: Annotated[
            str,
            Field(
                default="",
                description="Keyword, formula term, or unit-pair query (e.g., 'reynolds', 'darcy weisbach', 'steam', 'mpg to l/100km'). Leave empty ('') to browse tools deterministically by category, pack, sub_category, or tool_type.",
                examples=["reynolds", "steam table", "mpg to l/100km", ""],
            ),
        ] = "",
        category: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional category slug from list_categories (e.g., 'calculators', 'pressure', 'developer', 'energy') to restrict results to one category.",
                examples=["calculators", "pressure", "energy"],
            ),
        ] = None,
        pack: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional domain pack slug from list_categories (e.g., 'engineering_physics', 'lab_scientific', 'developer_infra') to search or list tools within that pack.",
                examples=["engineering_physics", "lab_scientific", "developer_infra"],
            ),
        ] = None,
        sub_category: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional calculator sub-category filter (e.g., 'physics_engineering', 'industrial_electrical', 'math_stats', 'cs_networking', 'core_math', 'construction', 'finance_business').",
                examples=["physics_engineering", "industrial_electrical", "math_stats"],
            ),
        ] = None,
        tool_type: Annotated[
            Literal["converter", "bridge", "calculator", "utility"] | None,
            Field(
                default=None,
                description="Optional tool type filter: 'converter' (unit pairs & dimensions), 'bridge' (78 Engineering Bridges), 'calculator' (97 calculators & scientific solvers), or 'utility' (175 utilities).",
                examples=["bridge", "calculator", "converter", "utility"],
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                default=10,
                ge=1,
                le=25,
                description="Maximum number of tool summaries returned per page (1-25, default 10).",
                examples=[10, 25],
            ),
        ] = 10,
        offset: Annotated[
            int,
            Field(
                default=0,
                ge=0,
                description="Zero-based pagination offset for browsing large categories, packs, or the 139,800+ unit-pair routes (use next_offset from the previous response).",
                examples=[0, 10, 25],
            ),
        ] = 0,
        include_inactive: Annotated[
            bool,
            Field(
                default=False,
                description="When true, includes matches from categories currently disabled via manage_categories or X-Toolbox24-Categories.",
            ),
        ] = False,
        ctx: Context | None = None,
    ) -> SearchToolsResult:
        """Search or browse the 140k+ catalog with category, pack, sub_category, tool_type, and pagination."""
        cfg = _resolve_request_config(ctx)
        if pack is not None and pack.strip():
            _resolve_pack_filter(pack)
        if category is not None and category.strip() and idx.get_category(category) is None:
            raise ToolError(
                f"Unknown category {category!r}. Call list_categories() to see all 93 valid category slugs."
            )
        res = idx.search_tools(
            query=query,
            active_categories=cfg.active_categories,
            category=category,
            pack=pack,
            sub_category=sub_category,
            tool_type=tool_type,
            limit=limit,
            offset=offset,
            include_inactive=include_inactive,
        )
        res["scope_source"] = cfg.source
        return SearchToolsResult(**res)

    @server.tool(
        name="get_tool_schema",
        title="Get Catalog Tool Input Specification & Worked Example",
        description=_GET_SCHEMA_DESC,
        annotations=OFFLINE_READ_ANNOTATIONS,
    )
    async def get_tool_schema(
        tool_id: Annotated[
            str,
            Field(
                min_length=1,
                description="Exact tool_id from search_tools: a bridge ('bridge:pressure_hydraulic_force'), calculator ('reynolds-number-calculator'), solver ('fluid-properties-lookup'), utility ('json-validator-beautifier'), converter category ('converter:pressure'), combinatorial route ('kilowatt-hour-to-megajoule'), or 'pipeline'.",
                examples=[
                    "bridge:pressure_hydraulic_force",
                    "reynolds-number-calculator",
                    "fluid-properties-lookup",
                    "kilowatt-hour-to-megajoule",
                    "pipeline",
                ],
            ),
        ],
        ctx: Context | None = None,
    ) -> ToolSchemaResult:
        """Return exact JSON Schema & worked example for a catalog tool, bridge, converter route, or pipeline."""
        cfg = _resolve_request_config(ctx)
        clean_id = tool_id.strip()

        # Redirect legacy unit:/compat: prefixes cleanly to resolve_unit_symbol
        if clean_id.startswith(("unit:", "compat:")):
            raise ToolError(
                f"Unit symbol resolution and pair compatibility checks moved to `resolve_unit_symbol`. "
                f"Call resolve_unit_symbol(symbol=...) instead of get_tool_schema({clean_id!r})."
            )

        # 1. Pipeline meta-schema
        if clean_id == "pipeline":
            return ToolSchemaResult(
                tool_id="pipeline",
                slug="pipeline",
                name="Multi-Step Engineering Pipeline",
                category_slug="calculators",
                tool_type="pipeline",
                execute_via="execute_tool",
                short_desc="Execute up to 20 sequential convert_units and execute_tool steps with $prev / $steps[i].field chaining.",
                canonical_url="https://www.toolbox24.org",
                input_schema={
                    "type": "object",
                    "properties": {
                        "steps": {
                            "type": "array",
                            "maxItems": 20,
                            "description": "Ordered list of 1-20 pipeline steps using op='convert_units' or op='execute_tool'.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "op": {"type": "string", "enum": ["convert_units", "execute_tool"]},
                                    "tool_id": {"type": "string"},
                                    "params": {"type": "object"},
                                    "value": {"type": ["number", "string"]},
                                    "from_unit": {"type": "string"},
                                    "to_unit": {"type": "string"},
                                    "category": {"type": "string"},
                                },
                                "required": ["op"],
                            },
                        }
                    },
                    "required": ["steps"],
                },
                example={
                    "steps": [
                        {"op": "convert_units", "value": 100, "from_unit": "psi", "to_unit": "Pa"},
                        {"op": "execute_tool", "tool_id": "bridge:pressure_hydraulic_force", "params": {"value": "$steps[0].value", "input_unit": "Pa"}},
                    ]
                },
            )

        # 2. Converter category introspection: converter:<category_slug>
        if clean_id.startswith("converter:"):
            cat_slug = clean_id.removeprefix("converter:").strip()
            cat = idx.get_category(cat_slug)
            if cat is None:
                raise ToolError(
                    f"Unknown converter category {cat_slug!r}. Call list_categories(kind='converter') to see all 85 converter categories."
                )
            units = idx.get_units_for_category(cat["slug"])
            sample_from = units[0]["symbol"] or units[0]["unit_key"] if units else ""
            sample_to = units[1]["symbol"] or units[1]["unit_key"] if len(units) > 1 else sample_from
            return ToolSchemaResult(
                tool_id=f"converter:{cat['slug']}",
                slug=cat["slug"],
                name=f"{cat['name']} Converter",
                category_slug=cat["slug"],
                tool_type="converter",
                execute_via="convert_units",
                short_desc=cat.get("description") or f"{cat['name']} unit converter ({len(units)} units).",
                canonical_url=f"https://www.toolbox24.org/{cat['slug']}",
                is_active=cat["slug"] in cfg.active_categories,
                input_schema={
                    "type": "object",
                    "properties": {
                        "value": {"type": "number", "description": "Finite numeric value to convert."},
                        "from_unit": {"type": "string", "description": f"Source unit in {cat['slug']}."},
                        "to_unit": {"type": "string", "description": f"Target unit in {cat['slug']}."},
                        "category": {"type": "string", "const": cat["slug"], "description": "Fixed category slug."},
                    },
                    "required": ["value", "from_unit", "to_unit"],
                },
                example={"value": 1, "from_unit": sample_from, "to_unit": sample_to, "category": cat["slug"]},
                details={
                    "iso_standard": cat.get("iso_standard"),
                    "coherent_si_unit": cat.get("coherent_si_unit"),
                    "isq_dimension": cat.get("isq_dimension"),
                    "bridge_id": cat.get("bridge_id"),
                    "unit_count": len(units),
                    "active_pair_count": cat.get("active_pair_count"),
                    "units": [
                        {"unit_key": u["unit_key"], "symbol": u["symbol"], "name": u["name"], "conversion_type": u["conversion_type"]}
                        for u in units
                    ],
                },
            )

        # 3. Standard catalog tool / bridge lookup
        record = idx.get_tool_record(clean_id)
        if record is None and clean_id and not clean_id.startswith("bridge:"):
            record = idx.get_tool_record(f"bridge:{clean_id}")

        if record is not None:
            opt_details = {
                k: record[k]
                for k in ("sub_category", "formula", "iso_standard", "requires_extra")
                if record.get(k) is not None
            }
            return ToolSchemaResult(
                tool_id=record["tool_id"],
                slug=record["slug"],
                name=record["name"],
                category_slug=record["category_slug"],
                tool_type=record["tool_type"],
                execute_via="execute_tool",
                short_desc=record["short_desc"],
                canonical_url=record["canonical_url"],
                requires_network=record["requires_network"],
                is_active=record["category_slug"] in cfg.active_categories,
                input_schema=record["input_schema"],
                example=record["example"],
                details=opt_details or None,
            )

        # 4. Virtual combinatorial converter pair slug (<from-slug>-to-<to-slug>)
        comb = idx.resolve_combinatorial_pair_slug(clean_id)
        if comb is not None:
            u_from = comb["from_unit"]
            u_to = comb["to_unit"]
            from_sym = u_from["symbol"] or u_from["unit_key"]
            to_sym = u_to["symbol"] or u_to["unit_key"]
            return ToolSchemaResult(
                tool_id=comb["tool_id"],
                slug=comb["slug"],
                name=f"{u_from['name']} to {u_to['name']}",
                category_slug=comb["category_slug"],
                tool_type="converter",
                execute_via="convert_units",
                short_desc=f"Convert {u_from['name']} ({from_sym}) to {u_to['name']} ({to_sym}) via convert_units.",
                canonical_url=comb["canonical_url"],
                is_active=comb["category_slug"] in cfg.active_categories,
                input_schema={
                    "type": "object",
                    "properties": {
                        "value": {"type": "number", "description": "Finite numeric value to convert."},
                        "from_unit": {"type": "string", "const": from_sym, "description": "Source unit symbol."},
                        "to_unit": {"type": "string", "const": to_sym, "description": "Target unit symbol."},
                        "category": {"type": "string", "const": comb["category_slug"], "description": "Category slug."},
                    },
                    "required": ["value", "from_unit", "to_unit"],
                },
                example={"value": 1, "from_unit": from_sym, "to_unit": to_sym, "category": comb["category_slug"]},
                details={
                    "is_active_route": comb["is_active_route"],
                    "from_unit_key": u_from["unit_key"],
                    "to_unit_key": u_to["unit_key"],
                },
            )

        raise_unknown_tool_error(tool_id, idx)

    @server.tool(
        name="execute_tool",
        title="Execute Engineering Bridge, Scientific Calculator or Utility",
        description=_EXECUTE_TOOL_DESC,
        annotations=execute_annotations,
    )
    async def execute_tool(
        tool_id: Annotated[
            str,
            Field(
                min_length=1,
                description="Exact non-unit-conversion tool_id from search_tools (e.g., 'bridge:pressure_hydraulic_force', 'reynolds-number-calculator', 'darcy-weisbach-drop', 'fluid-properties-lookup', 'batch-unit-converter', or 'pipeline'). Do not pass same-dimension unit converters here; use convert_units instead.",
                examples=[
                    "bridge:pressure_hydraulic_force",
                    "reynolds-number-calculator",
                    "fluid-properties-lookup",
                    "batch-unit-converter",
                    "pipeline",
                ],
            ),
        ],
        params: Annotated[
            dict[str, Any] | None,
            Field(
                default=None,
                description="Tool-specific parameter object matching the input_schema from get_tool_schema (defaults to {} for tools with default presets).",
            ),
        ] = None,
        ctx: Context | None = None,
    ) -> ExecuteToolResult:
        """Execute an engineering bridge, scientific/math calculator, dataset solver, utility, or pipeline."""
        cfg = _resolve_request_config(ctx)
        clean_id = tool_id.strip()
        call_params: dict[str, Any] = dict(params) if isinstance(params, dict) else {}

        # Anti-shadowing guard: route single same-dimension unit conversions strictly to convert_units
        if clean_id == "convert_units" or clean_id.startswith("converter:"):
            raise ToolError(
                "Single unit conversions are handled by `convert_units`, not `execute_tool`. "
                "Call convert_units(value=..., from_unit=..., to_unit=...) directly, or use "
                "execute_tool(tool_id='batch-unit-converter', params={'items': [...]}) for multi-item batches."
            )

        # 1. Multi-step pipeline execution
        if clean_id == "pipeline":
            pipe_mod = importlib.import_module("toolbox24_mcp.engines.pipeline")
            pipe_res = pipe_mod.execute_pipeline(
                params=call_params,
                index=idx,
                active_categories=cfg.active_categories,
                inactive_pair_mode=cfg.inactive_pair_mode,
                transport_mode=transport_mode,
                disable_network_checkers=disable_network_checkers,
            )
            return ExecuteToolResult(**pipe_res)

        record = idx.get_tool_record(clean_id)
        if record is None and clean_id and not clean_id.startswith("bridge:"):
            record = idx.get_tool_record(f"bridge:{clean_id}")

        # If not a registered bridge/calculator/utility, check if it's a virtual <from>-to-<to> unit pair slug
        if record is None:
            comb = idx.resolve_combinatorial_pair_slug(clean_id)
            if comb is not None:
                from_sym = comb["from_unit"]["symbol"] or comb["from_unit"]["unit_key"]
                to_sym = comb["to_unit"]["symbol"] or comb["to_unit"]["unit_key"]
                raise ToolError(
                    f"'{comb['tool_id']}' is a same-dimension unit converter in category '{comb['category_slug']}'. "
                    f"Call convert_units(value=..., from_unit={from_sym!r}, to_unit={to_sym!r}, category={comb['category_slug']!r}) instead."
                )

        is_bridge = False
        bridge_lookup = clean_id
        if record is not None:
            if record["tool_type"] == "bridge":
                is_bridge = True
                bridge_lookup = str(record["tool_id"])
        elif clean_id.startswith("bridge:") and idx.get_bridge_config(clean_id) is not None:
            is_bridge = True

        # 2. Engineering Bridge execution
        if is_bridge or (clean_id.startswith("bridge:") and record is not None):
            bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
            result = bridge_mod.execute_bridge(bridge_lookup, call_params, index=idx)
            bridge_url = (
                (result.get("citation") or {}).get("canonical_url")
                or result.get("canonical_url")
                or (record.get("canonical_url") if record else None)
                or "https://www.toolbox24.org"
            )
            citation = dict(result.get("citation") or {})
            citation.setdefault("standard", "ISO 80000")
            citation.setdefault("nist_reference", "NIST SP 811")
            citation.setdefault("codata_version", "2022")
            citation.setdefault("canonical_url", str(bridge_url))

            diagnostics = result.pop("diagnostics", None)
            result.pop("citation", None)

            note: str | None = None
            cat_slug = result.get("category")
            if isinstance(cat_slug, str) and cat_slug not in cfg.active_categories:
                if cfg.inactive_pair_mode == "strict":
                    raise ToolError(
                        f"Category '{cat_slug}' is currently inactive; call manage_categories(action='enable', categories_csv={cat_slug!r})."
                    )
                note = f"Category '{cat_slug}' is currently inactive; call manage_categories to enable."

            return ExecuteToolResult(
                tool_id=bridge_lookup if bridge_lookup.startswith("bridge:") else f"bridge:{result['bridge_id']}",
                tool_type="bridge",
                outputs=result,
                diagnostics=diagnostics,
                citation={k: str(v) for k, v in citation.items()},
                note=note,
            )

        if record is None:
            raise_unknown_tool_error(tool_id, idx)

        assert record is not None
        if disable_network_checkers and record.get("requires_network"):
            raise ToolError(
                f"Network tool '{record['tool_id']}' is disabled (--disable-network-checkers)."
            )

        engine_module = str(record["engine_module"])
        engine_func = str(record["engine_func"])
        try:
            mod = importlib.import_module(engine_module)
        except ImportError as exc:
            raise ToolError(f"Engine module '{engine_module}' could not be loaded: {exc}") from exc

        exec_fn = getattr(mod, "execute", None)
        if exec_fn is None:
            raise ToolError(f"Engine module '{engine_module}' has no execute() dispatcher.")

        result = exec_fn(
            engine_func,
            call_params,
            context={
                "tool_id": record["tool_id"],
                "canonical_url": record["canonical_url"],
                "transport_mode": transport_mode,
                "disable_network_checkers": disable_network_checkers,
                "index": idx,
                "active_categories": cfg.active_categories,
                "inactive_pair_mode": cfg.inactive_pair_mode,
            },
        )
        if not isinstance(result, dict):
            result = {"result": result}
        else:
            result = dict(result)

        diagnostics = result.pop("diagnostics", None)
        raw_citation = result.pop("citation", None)
        citation = dict(raw_citation) if isinstance(raw_citation, dict) else {}
        citation.setdefault("tool_id", str(record["tool_id"]))
        citation.setdefault("canonical_url", str(record["canonical_url"]))
        if record.get("iso_standard"):
            citation.setdefault("standard", str(record["iso_standard"]))

        note = None
        cat_slug = record.get("category_slug")
        if isinstance(cat_slug, str) and cat_slug not in cfg.active_categories:
            if cfg.inactive_pair_mode == "strict":
                raise ToolError(
                    f"Category '{cat_slug}' is currently inactive; call manage_categories(action='enable', categories_csv={cat_slug!r})."
                )
            note = f"Category '{cat_slug}' is currently inactive; call manage_categories to enable."

        return ExecuteToolResult(
            tool_id=str(record["tool_id"]),
            tool_type=str(record["tool_type"]),
            outputs=result,
            diagnostics=diagnostics,
            citation={k: str(v) for k, v in citation.items()},
            note=note,
        )

    @server.tool(
        name="manage_categories",
        title="Configure Active Category & Domain Pack Scope",
        description=_MANAGE_CATEGORIES_DESC,
        annotations=MANAGE_ANNOTATIONS,
    )
    async def manage_categories(
        action: Annotated[
            Literal["enable", "disable", "enable_pack", "reset"],
            Field(
                description="Scope mutation action: 'enable' adds categories, 'disable' removes categories, 'enable_pack' enables all categories in one or more domain packs, and 'reset' restores all 93 categories. Use list_categories to inspect active scope.",
                examples=["enable", "disable", "enable_pack", "reset"],
            ),
        ],
        categories_csv: Annotated[
            str,
            Field(
                default="",
                description="Comma-separated category slugs or pack names obtained from list_categories (e.g., 'pressure,torque' or 'engineering_physics'). Optional when action='reset'.",
                examples=["pressure,torque", "engineering_physics", ""],
            ),
        ] = "",
        ctx: Context | None = None,
    ) -> ManageCategoriesResult:
        """Enable, disable, or reset active tool categories and domain packs."""
        nonlocal session_cli_cats, session_all_cats
        cfg = _resolve_request_config(ctx)

        if transport_mode == "http":
            if action == "reset":
                target = set(known_slugs)
            elif action == "enable":
                selected = _expand_validated_categories(categories_csv, known_slugs, action)
                target = set(cfg.active_categories) | selected
            elif action == "disable":
                selected = _expand_validated_categories(categories_csv, known_slugs, action)
                target = set(cfg.active_categories) - selected
            elif action == "enable_pack":
                selected = _expand_validated_packs(categories_csv, known_slugs)
                target = set(cfg.active_categories) | selected
            else:
                raise ToolError(f"Unsupported action {action!r}.")

            suggested_header = "*" if target >= known_slugs else ",".join(sorted(target))
            return ManageCategoriesResult(
                transport_mode="http",
                action=action,
                persisted=False,
                suggested_header_value=suggested_header,
                active_categories=sorted(cfg.active_categories),
                active_count=len(cfg.active_categories),
                total_categories=len(known_slugs),
                all_categories=cfg.all_categories,
                requested_categories=sorted(target),
                meta={
                    "stateless_http": True,
                    "header_name": "X-Toolbox24-Categories",
                },
                note=(
                    "Stateless HTTP mode does not mutate global server state. "
                    "Pass X-Toolbox24-Categories on subsequent HTTP requests to apply this scope."
                ),
            )

        # stdio mode: persist updated scope to global config.json and emit list_changed
        if action == "reset":
            new_active = set(known_slugs)
            new_all = True
            config_path = reset_global_config(known_slugs, inactive_pair_mode=cfg.inactive_pair_mode)
        else:
            if action == "enable":
                selected = _expand_validated_categories(categories_csv, known_slugs, action)
                new_active = set(cfg.active_categories) | selected
            elif action == "disable":
                selected = _expand_validated_categories(categories_csv, known_slugs, action)
                new_active = set(cfg.active_categories) - selected
            elif action == "enable_pack":
                selected = _expand_validated_packs(categories_csv, known_slugs)
                new_active = set(cfg.active_categories) | selected
            else:
                raise ToolError(f"Unsupported action {action!r}.")

            new_all = bool(known_slugs and new_active >= known_slugs)
            config_path = save_global_config(
                new_active,
                inactive_pair_mode=cfg.inactive_pair_mode,
                all_categories=new_all,
            )

        if session_cli_cats is not None or session_all_cats:
            session_cli_cats = sorted(new_active)
            session_all_cats = new_all

        if ctx is not None:
            try:
                await ctx.notify_tools_changed()
            except (ValueError, AttributeError, RuntimeError):
                pass
            try:
                session = ctx.session
                if session is not None:
                    await session.send_tool_list_changed()
            except (ValueError, AttributeError, RuntimeError):
                pass

        return ManageCategoriesResult(
            transport_mode="stdio",
            action=action,
            persisted=True,
            active_categories=sorted(new_active),
            active_count=len(new_active),
            total_categories=len(known_slugs),
            all_categories=new_all,
            meta={
                "config_path": str(config_path),
                "inactive_pair_mode": cfg.inactive_pair_mode,
            },
        )

    register_resources(server, idx, _resolve_request_config)
    _compact_registered_tool_schemas(server)
    return server


def main(argv: list[str] | None = None) -> int:
    """CLI shim for ``python -m toolbox24_mcp.server``."""
    parser = argparse.ArgumentParser(description="Run ToolBox24 MCP Server")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--categories", type=str, default=None)
    parser.add_argument("--all-categories", action="store_true")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--disable-network-checkers", action="store_true")
    args = parser.parse_args(argv)

    cli_cats = [c.strip() for c in args.categories.split(",") if c.strip()] if args.categories else None
    if args.transport == "http":
        from toolbox24_mcp.transports.http import run_http_server

        run_http_server(
            host=args.host,
            port=args.port,
            cli_categories=cli_cats,
            all_categories=args.all_categories,
            disable_network_checkers=args.disable_network_checkers,
        )
        return 0

    from toolbox24_mcp.transports.stdio import run_stdio_server

    run_stdio_server(
        cli_categories=cli_cats,
        all_categories=args.all_categories,
        disable_network_checkers=args.disable_network_checkers,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""ToolBox24 MCP Server — 7-tool 5/5 TDQS surface, 140k+ catalog, MCP Resources & dual transports."""

from __future__ import annotations

import argparse
import importlib
import time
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
    SmartSolveResult,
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
    "Convert a magnitude between compatible physical, affine temperature, reciprocal, radix, color, or currency units "
    "(ISO 80000 / NIST SP 811). Use this when both unit symbols are known; do not use to disambiguate symbols "
    "(use `resolve_unit_symbol`), browse dimensions (use `list_categories`), or run calculators/bridges/batches "
    "(use `search_tools`, `execute_tool`, or `smart_solve`). Pass `value_exact_str` to preserve trailing sig-figs; "
    "set `include_proof=false` for compact output."
)

_RESOLVE_UNIT_DESC = (
    "Resolve ambiguous unit aliases, Unicode/SI prefixes ('uF', 'μm', 'Δ°C', 'psig'), or colloquial names into "
    "canonical unit codes and test pair compatibility. Use this before `convert_units` when a symbol is uncertain "
    "or dimensions may differ; do not use to compute conversions (use `convert_units`), list categories "
    "(use `list_categories`), or inspect tool schemas (use `get_tool_schema`)."
)

_LIST_CATEGORIES_DESC = (
    "List all 93 ToolBox24 metrology dimensions, calculator/utility categories, 9 discipline groups, and 7 packs "
    "with registered vs. virtual route counts. Use this to discover valid `category`, `group`, and `pack` slugs; "
    "do not use to modify active scope (use `manage_categories`), search individual tools (use `search_tools`), "
    "or resolve unit symbols (use `resolve_unit_symbol`)."
)

_SEARCH_TOOLS_DESC = (
    "Search or paginate the 140,000+ ToolBox24 catalog (unit pairs, 78 bridges, 97 calculators, 175 utilities) with "
    "weighted FTS5, exact/formula/semantic ranking (`search_mode`). Use this to find `tool_id`s or browse filters; "
    "do not use to inspect schemas (use `get_tool_schema`), run tools (use `execute_tool`), or convert known units "
    "(use `convert_units`)."
)

_GET_SCHEMA_DESC = (
    "Retrieve input JSON Schema, constraints, formula, standard, and worked example for one `tool_id` before "
    "`execute_tool`. Use this for bridges, calculators, utilities, `converter:<slug>`, or `'pipeline'`; do not use "
    "to search tools (use `search_tools`), resolve symbols (use `resolve_unit_symbol`), or run computations "
    "(use `execute_tool` or `convert_units`)."
)

_EXECUTE_TOOL_DESC = (
    "Execute one bridge, calculator/solver (ASME, IAPWS-IF97, ASTM B258, Sellmeier, CODATA/IAEA), utility, "
    "`'batch-unit-converter'`, or multi-step `'pipeline'`. Use this after `get_tool_schema`; do not use for single "
    "unit conversions (use `convert_units`), discovery (use `search_tools`), or natural-language solving "
    "(use `smart_solve`)."
)

_MANAGE_CATEGORIES_DESC = (
    "Mutate or reset active categories/packs (`enable`, `disable`, `enable_pack`, `reset`). Persists to config.json "
    "in stdio mode or returns `X-Toolbox24-Categories` header guidance in HTTP mode. Use this only to change scope; "
    "do not use to inspect categories (use `list_categories`) or search tools (use `search_tools`)."
)

_SMART_SOLVE_DESC = (
    "Deterministically solve natural-language engineering, physics, or conversion problems offline by extracting "
    "quantities/units, discovering the matching bridge/calculator via `search_tools`, normalizing inputs via "
    "`convert_units`, and executing via `execute_tool`. Use this for end-to-end NL requests; do not use when exact "
    "`tool_id` and parameters are already known (use `execute_tool` or `convert_units` directly)."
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

    def _exec_meta(started_at: float) -> dict[str, Any]:
        return {
            "duration_ms": round((time.perf_counter() - started_at) * 1000.0, 3),
        }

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
            u_cnt = int(cat["unit_count"])
            a_cnt = int(cat["active_pair_count"])
            t_cnt = int(cat["tool_count"])
            v_cnt = max(0, u_cnt * max(0, u_cnt - 1))
            entry: dict[str, Any] = {
                "slug": cat["slug"],
                "name": cat["name"],
                "discipline_group": cat["discipline_group"],
                "kind": cat["kind"],
                "coherent_si_unit": cat["coherent_si_unit"],
                "unit_count": u_cnt,
                "active_pair_count": a_cnt,
                "tool_count": t_cnt,
                "registered_tool_count": t_cnt,
                "virtual_route_count": v_cnt,
                "active_route_count": a_cnt,
                "executable_tool_count": t_cnt + a_cnt,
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
        search_mode: Annotated[
            Literal["auto", "exact", "keyword", "semantic"],
            Field(
                default="auto",
                description="Search ranking mode: 'auto', 'exact', 'keyword', or 'semantic'.",
            ),
        ] = "auto",
        compact: Annotated[
            bool,
            Field(
                default=False,
                description="When true, omits verbose short_desc/formula metadata from search results.",
            ),
        ] = False,
        ctx: Context | None = None,
    ) -> SearchToolsResult:
        """Search or browse the 140k+ catalog with category, pack, sub_category, tool_type, search_mode, and pagination."""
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
            search_mode=search_mode,
        )
        if compact:
            for item in res.get("results", []):
                item.pop("short_desc", None)
                item.pop("formula", None)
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
                short_desc="Execute up to 20 convert_units and execute_tool steps with $prev, $steps[i], $vars.<name>, when, and assert_checks.",
                canonical_url="https://www.toolbox24.org",
                input_schema={
                    "type": "object",
                    "properties": {
                        "compact": {"type": "boolean", "default": False, "description": "Omit verbose step proofs."},
                        "variables": {"type": "object", "description": "Optional initial pipeline variables."},
                        "steps": {
                            "type": "array",
                            "maxItems": 20,
                            "description": "Ordered list of 1-20 pipeline steps using op='convert_units' or op='execute_tool'.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "op": {"type": "string", "enum": ["convert_units", "execute_tool"]},
                                    "assign": {"type": "string"},
                                    "when": {"type": "object"},
                                    "assert_checks": {"type": "array"},
                                    "tool_id": {"type": "string"},
                                    "params": {"type": "object"},
                                    "value": {"type": ["number", "string"]},
                                    "from_unit": {"type": "string"},
                                    "to_unit": {"type": "string"},
                                    "expected_unit": {"type": "string"},
                                    "category": {"type": "string"},
                                },
                                "required": ["op"],
                            },
                        },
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

        if clean_id in ("uncertainty-propagation", "sensitivity-analysis", "calculation-report"):
            meta_specs = {
                "uncertainty-propagation": (
                    "Uncertainty Propagation (First-Order RSS)",
                    "Propagate input parameter tolerances (±) through any calculator or bridge via central differences.",
                    {
                        "type": "object",
                        "properties": {
                            "target_tool_id": {"type": "string", "description": "Calculator or bridge tool_id."},
                            "base_params": {"type": "object", "description": "Nominal parameter dictionary."},
                            "tolerances": {"type": "object", "description": "Map of parameter -> abs float or {'abs'|'pct': float}."},
                            "output_key": {"type": "string", "description": "Optional target output key."},
                        },
                        "required": ["target_tool_id", "base_params", "tolerances"],
                    },
                    {
                        "target_tool_id": "reynolds-number-calculator",
                        "base_params": {"density_kg_m3": 998.2, "velocity_m_s": 2.0, "diameter_m": 0.05, "viscosity_pa_s": 0.001002},
                        "tolerances": {"velocity_m_s": {"pct": 2.0}, "diameter_m": 0.001},
                    },
                ),
                "sensitivity-analysis": (
                    "Parameter Sensitivity Sweep",
                    "Sweep one numeric input parameter across values and compute min/max/mean and arc elasticity.",
                    {
                        "type": "object",
                        "properties": {
                            "target_tool_id": {"type": "string", "description": "Calculator or bridge tool_id."},
                            "base_params": {"type": "object", "description": "Nominal parameter dictionary."},
                            "sweep_param": {"type": "string", "description": "Parameter name to sweep."},
                            "values": {"type": "array", "maxItems": 50, "description": "Sequence of numeric values."},
                            "output_key": {"type": "string", "description": "Optional target output key."},
                        },
                        "required": ["target_tool_id", "base_params", "sweep_param", "values"],
                    },
                    {
                        "target_tool_id": "reynolds-number-calculator",
                        "base_params": {"density_kg_m3": 998.2, "velocity_m_s": 2.0, "diameter_m": 0.05, "viscosity_pa_s": 0.001002},
                        "sweep_param": "velocity_m_s",
                        "values": [0.5, 1.0, 2.0, 4.0],
                    },
                ),
                "calculation-report": (
                    "Reproducible Calculation Report Generator",
                    "Execute a calculator or bridge and return a reproducible Markdown + structured calculation report.",
                    {
                        "type": "object",
                        "properties": {
                            "target_tool_id": {"type": "string", "description": "Calculator or bridge tool_id."},
                            "params": {"type": "object", "description": "Tool input parameters."},
                            "title": {"type": "string", "description": "Optional report heading."},
                        },
                        "required": ["target_tool_id", "params"],
                    },
                    {
                        "target_tool_id": "reynolds-number-calculator",
                        "params": {"density_kg_m3": 998.2, "velocity_m_s": 2.0, "diameter_m": 0.05, "viscosity_pa_s": 0.001002},
                        "title": "Water Pipe Flow Verification",
                    },
                ),
            }
            m_name, m_desc, m_schema, m_ex = meta_specs[clean_id]
            return ToolSchemaResult(
                tool_id=clean_id,
                slug=clean_id,
                name=m_name,
                category_slug="calculators",
                tool_type="calculator",
                execute_via="execute_tool",
                short_desc=m_desc,
                canonical_url="https://www.toolbox24.org/calculators",
                input_schema=m_schema,
                example=m_ex,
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
            meta_mod = importlib.import_module("toolbox24_mcp.engines.metadata")
            opt_details = {
                k: record[k]
                for k in ("sub_category", "formula", "iso_standard", "requires_extra")
                if record.get(k) is not None
            }
            opt_details["applicability_limits"] = meta_mod.get_applicability_limits(
                str(record["tool_id"]), str(record["tool_type"]), str(record["category_slug"])
            )
            ver_cases = meta_mod.get_verification_cases(str(record["tool_id"]))
            if ver_cases:
                opt_details["verification_cases"] = ver_cases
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
        compact: Annotated[
            bool,
            Field(
                default=False,
                description="When true, omits verbose derivation steps from bridge and pipeline outputs.",
            ),
        ] = False,
        ctx: Context | None = None,
    ) -> ExecuteToolResult:
        """Execute an engineering bridge, scientific/math calculator, dataset solver, utility, or pipeline."""
        t0 = time.perf_counter()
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
                compact=compact,
            )
            pipe_res.setdefault(
                "success",
                pipe_res.get("failed_step_index") is None
                and (pipe_res.get("diagnostics") or {}).get("status") != "FAIL",
            )
            pipe_res.setdefault(
                "provenance",
                {"formula": "Sequential/conditional multi-step pipeline", "standard": "ISO 80000 / NIST SP 811", "data_source": "toolbox24_catalog"},
            )
            pipe_res["execution"] = _exec_meta(t0)
            return ExecuteToolResult(**pipe_res)

        if clean_id in ("uncertainty-propagation", "sensitivity-analysis", "calculation-report"):
            analysis_mod = importlib.import_module("toolbox24_mcp.engines.analysis")
            if clean_id == "uncertainty-propagation":
                a_out = analysis_mod.propagate_uncertainty(
                    call_params, index=idx, disable_network_checkers=disable_network_checkers
                )
            elif clean_id == "sensitivity-analysis":
                a_out = analysis_mod.sensitivity_sweep(
                    call_params, index=idx, disable_network_checkers=disable_network_checkers
                )
            else:
                a_out = analysis_mod.generate_calculation_report(
                    call_params, index=idx, disable_network_checkers=disable_network_checkers
                )
            a_diag = a_out.get("diagnostics") if isinstance(a_out.get("diagnostics"), dict) else None
            return ExecuteToolResult(
                tool_id=clean_id,
                tool_type="calculator",
                outputs=a_out,
                diagnostics=a_diag,
                citation={"standard": "JCGM 100:2008 / ISO 80000", "canonical_url": "https://www.toolbox24.org/calculators"},
                success=(a_diag or {}).get("status") != "FAIL" if a_diag else True,
                provenance={
                    "formula": a_out.get("formula"),
                    "standard": a_out.get("standard") or "JCGM 100:2008 (GUM)",
                    "data_source": "toolbox24_analysis",
                },
                execution=_exec_meta(t0),
            )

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

        if record is not None:
            from toolbox24_mcp.engines.schema_validator import validate_tool_params

            validate_tool_params(record.get("input_schema"), call_params, str(record["tool_id"]))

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
            if record is not None and record.get("input_schema"):
                sv_mod = importlib.import_module("toolbox24_mcp.engines.schema_validator")
                sv_mod.validate_tool_params(record["input_schema"], call_params, str(record["tool_id"]))
            bridge_mod = importlib.import_module("toolbox24_mcp.engines.bridge")
            result = bridge_mod.execute_bridge(bridge_lookup, call_params, index=idx)
            meta_mod = importlib.import_module("toolbox24_mcp.engines.metadata")
            result.setdefault("provenance", meta_mod.build_execution_provenance(str(bridge_lookup), "bridge", result))
            bridge_url = (
                (result.get("citation") or {}).get("canonical_url")
                or result.get("canonical_url")
                or (record.get("canonical_url") if record else None)
                or "https://www.toolbox24.org"
            )
            citation = dict(result.get("citation") or {})
            citation.setdefault("standard", (record.get("iso_standard") if record else None) or "ISO 80000")
            citation.setdefault("canonical_url", str(bridge_url))

            diagnostics = result.pop("diagnostics", None)
            result.pop("citation", None)
            if compact:
                result.pop("derivation_steps", None)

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
                success=(diagnostics or {}).get("status") != "FAIL",
                provenance={
                    "formula": result.get("governing_law"),
                    "standard": citation.get("standard"),
                    "data_source": "toolbox24_bridges",
                },
                execution=_exec_meta(t0),
            )

        if record is None:
            raise_unknown_tool_error(tool_id, idx)

        assert record is not None
        if disable_network_checkers and record.get("requires_network"):
            raise ToolError(
                f"Network tool '{record['tool_id']}' is disabled (--disable-network-checkers)."
            )

        if record.get("input_schema"):
            sv_mod = importlib.import_module("toolbox24_mcp.engines.schema_validator")
            sv_mod.validate_tool_params(record["input_schema"], call_params, str(record["tool_id"]))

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
        meta_mod = importlib.import_module("toolbox24_mcp.engines.metadata")
        result.setdefault(
            "provenance",
            meta_mod.build_execution_provenance(str(record["tool_id"]), str(record["tool_type"]), result),
        )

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
            success=(diagnostics or {}).get("status") != "FAIL" if isinstance(diagnostics, dict) else True,
            provenance={
                "formula": record.get("formula"),
                "standard": citation.get("standard") or record.get("iso_standard"),
                "data_source": result.get("data_source") or record.get("engine_module"),
            },
            execution=_exec_meta(t0),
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

    @server.tool(
        name="smart_solve",
        title="Solve Natural-Language Scientific & Engineering Problems",
        description=_SMART_SOLVE_DESC + (_HTTP_SCOPE_NOTE if transport_mode == "http" else ""),
        annotations=execute_annotations,
    )
    async def smart_solve(
        request: Annotated[
            str,
            Field(
                min_length=3,
                description="Natural-language calculation, conversion, or engineering problem statement with quantities and units.",
            ),
        ],
        target_units: Annotated[
            list[str] | None,
            Field(
                default=None,
                description="Optional list of target output unit symbols (e.g., ['N', 'kN', 'lbf']).",
            ),
        ] = None,
        compact: Annotated[
            bool,
            Field(
                default=False,
                description="When true, omits verbose derivation steps to minimize response size.",
            ),
        ] = False,
        ctx: Context | None = None,
    ) -> SmartSolveResult:
        """Deterministically discover, unit-normalize, and solve a natural-language engineering request."""
        t0 = time.perf_counter()
        cfg = _resolve_request_config(ctx)
        ss_mod = importlib.import_module("toolbox24_mcp.engines.smart_solve")
        res = ss_mod.execute_smart_solve(
            request=request,
            index=idx,
            target_units=target_units,
            compact=compact,
            active_categories=cfg.active_categories,
            inactive_pair_mode=cfg.inactive_pair_mode,
            transport_mode=transport_mode,
            disable_network_checkers=disable_network_checkers,
        )
        res["execution"] = _exec_meta(t0)
        return SmartSolveResult(**res)

    register_resources(
        server,
        idx,
        _resolve_request_config,
        server_meta={
            "transport_mode": transport_mode,
            "disable_network_checkers": disable_network_checkers,
        },
    )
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

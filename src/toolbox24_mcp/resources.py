"""Read-only MCP Resources (toolbox24://...) offloading static catalogs from tools/list."""

from __future__ import annotations

import functools
import importlib
import importlib.util
import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer

from toolbox24_mcp import __version__
from toolbox24_mcp.config import GROUP_ORDER, GROUP_SHORT_LABELS, PACKS, ActiveConfig

if TYPE_CHECKING:
    from toolbox24_mcp.index.search import CatalogIndex


def _json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def register_resources(
    server: MCPServer,
    index: CatalogIndex,
    resolve_cfg: Callable[[None], ActiveConfig],
    server_meta: dict[str, Any] | None = None,
) -> None:
    """Register read-only toolbox24:// JSON resources on an MCPServer instance."""
    meta_cfg = dict(server_meta or {})

    @server.resource(
        "toolbox24://catalog/meta",
        name="catalog_meta",
        title="Catalog Metadata & Integrity",
        description="Server version, schema_version, canonical catalog_sha256, and category/unit/bridge counts.",
        mime_type="application/json",
    )
    def resource_catalog_meta() -> str:
        cfg = resolve_cfg(None)
        integrity = index.get_catalog_integrity()
        return _json_dumps(
            {
                "server_version": __version__,
                **integrity,
                "active_count": len(cfg.active_categories),
                "scope_source": cfg.source,
                "available_packs": sorted(PACKS.keys()),
            }
        )

    cached_categories_json: str | None = None
    cached_bridges_json: str | None = None

    @server.resource(
        "toolbox24://categories",
        name="categories_index",
        title="All 93 Metrology Categories",
        description="Complete index of all 93 categories, discipline groups, ISQ dimensions, SI units, and packs.",
        mime_type="application/json",
    )
    def resource_categories() -> str:
        nonlocal cached_categories_json
        if cached_categories_json is None:
            all_cats = index.get_all_categories()
            cached_categories_json = _json_dumps(
                {
                    "total_categories": len(all_cats),
                    "groups": [
                        {"group": g, "short_label": GROUP_SHORT_LABELS.get(g, g)}
                        for g in GROUP_ORDER
                    ],
                    "packs": PACKS,
                    "categories": [
                        {
                            "slug": c["slug"],
                            "name": c["name"],
                            "discipline_group": c["discipline_group"],
                            "kind": c["kind"],
                            "coherent_si_unit": c["coherent_si_unit"],
                            "isq_dimension": c["isq_dimension"],
                            "iso_standard": c["iso_standard"],
                            "unit_count": c["unit_count"],
                            "bridge_id": c["bridge_id"],
                        }
                        for c in all_cats
                    ],
                }
            )
        return cached_categories_json

    @functools.lru_cache(maxsize=128)
    def _cached_category_units(slug: str) -> str:
        cat = index.get_category(slug)
        if cat is None:
            return _json_dumps({"error": f"Unknown category: {slug!r}"})
        units = index.get_units_for_category(cat["slug"])
        return _json_dumps(
            {
                "category": cat,
                "unit_count": len(units),
                "units": [
                    {
                        "unit_key": u["unit_key"],
                        "slug": u["slug"],
                        "name": u["name"],
                        "symbol": u["symbol"],
                        "conversion_type": u["conversion_type"],
                        "factor_to_si": u["factor_to_si"],
                        "offset_to_si": u["offset_to_si"],
                        "aliases": u["aliases"],
                    }
                    for u in units
                ],
            }
        )

    @server.resource(
        "toolbox24://categories/{slug}",
        name="category_units",
        title="Category Units & Factors",
        description="Full unit table, symbols, exact SI factors/offsets, aliases, and coupled bridge for a category.",
        mime_type="application/json",
    )
    def resource_category_units(slug: str) -> str:
        return _cached_category_units(slug)

    @server.resource(
        "toolbox24://bridges",
        name="bridges_index",
        title="78 Engineering Bridges Manifest",
        description="Complete manifest of all 78 category-coupled Engineering Bridges and governing laws.",
        mime_type="application/json",
    )
    def resource_bridges() -> str:
        nonlocal cached_bridges_json
        if cached_bridges_json is None:
            bridges = index.get_all_bridges()
            cached_bridges_json = _json_dumps({"total_bridges": len(bridges), "bridges": bridges})
        return cached_bridges_json

    @server.resource(
        "toolbox24://bridges/{bridge_id}",
        name="bridge_detail",
        title="Engineering Bridge Detail",
        description="Full preset table, governing laws, and output specifications for an Engineering Bridge.",
        mime_type="application/json",
    )
    def resource_bridge_detail(bridge_id: str) -> str:
        cfg = index.get_bridge_config(bridge_id)
        if cfg is None:
            return _json_dumps({"error": f"Unknown bridge: {bridge_id!r}"})
        return _json_dumps(cfg)

    @server.resource(
        "toolbox24://reference/{dataset}",
        name="reference_dataset",
        title="Engineering Reference Datasets",
        description="Curated physical datasets: pipe_schedules, iapws_steam, awg_wire, sellmeier_optics, codata_2022, iaea_nuclides.",
        mime_type="application/json",
    )
    def resource_reference_dataset(dataset: str) -> str:
        ds_mod = importlib.import_module("toolbox24_mcp.engines.datasets")
        return _json_dumps(ds_mod.get_reference_dataset(dataset))

    @server.resource(
        "toolbox24://server/info",
        name="server_info",
        title="Server Info & Catalog Version",
        description="Server version, transport mode, catalog schema_version, and canonical catalog_sha256.",
        mime_type="application/json",
    )
    def resource_server_info() -> str:
        integrity = index.get_catalog_integrity()
        return _json_dumps(
            {
                "name": "toolbox24-mcp",
                "version": __version__,
                "transport_mode": meta_cfg.get("transport_mode", "stdio"),
                **integrity,
            }
        )

    @server.resource(
        "toolbox24://server/capabilities",
        name="server_capabilities",
        title="Server Capabilities & Optional Extras",
        description="Supported engines, search modes, pipeline features, and optional dependencies (pillow, CoolProp).",
        mime_type="application/json",
    )
    def resource_server_capabilities() -> str:
        has_pillow = importlib.util.find_spec("PIL") is not None
        has_coolprop = importlib.util.find_spec("CoolProp") is not None
        return _json_dumps(
            {
                "tools": [
                    "convert_units",
                    "resolve_unit_symbol",
                    "list_categories",
                    "search_tools",
                    "get_tool_schema",
                    "execute_tool",
                    "manage_categories",
                    "smart_solve",
                ],
                "search_modes": ["auto", "exact", "keyword", "semantic"],
                "pipeline_features": ["$prev", "$steps[i]", "$vars.<name>", "when", "assert_checks", "compact"],
                "network_checkers_enabled": not bool(meta_cfg.get("disable_network_checkers", False)),
                "optional_extras": {"pillow": has_pillow, "coolprop": has_coolprop},
            }
        )

    @server.resource(
        "toolbox24://server/limits",
        name="server_limits",
        title="Execution Limits & Security Bounds",
        description="Pipeline step/timeout ceilings, media byte/pixel caps, SSRF redirect limits, and pagination bounds.",
        mime_type="application/json",
    )
    def resource_server_limits() -> str:
        pipe_mod = importlib.import_module("toolbox24_mcp.engines.pipeline")
        media_mod = importlib.import_module("toolbox24_mcp.engines.utilities.media")
        return _json_dumps(
            {
                "max_pipeline_steps": pipe_mod.MAX_PIPELINE_STEPS,
                "pipeline_timeout_seconds": pipe_mod._DEFAULT_PIPELINE_TIMEOUT_S,
                "search_limit_max": 25,
                "max_image_bytes": media_mod.MAX_IMAGE_BYTES,
                "max_image_pixels": media_mod.MAX_IMAGE_PIXELS,
                "ssrf_max_redirects": 5,
            }
        )

    @server.resource(
        "toolbox24://server/health",
        name="server_health",
        title="Server Health & Catalog Integrity Check",
        description="Live SQLite catalog health check, row counts, and active category scope.",
        mime_type="application/json",
    )
    def resource_server_health() -> str:
        cfg = resolve_cfg(None)
        integrity = index.get_catalog_integrity()
        return _json_dumps(
            {
                "status": "ok",
                "catalog_sha256": integrity.get("catalog_sha256", ""),
                "total_catalog_tools": index.get_total_catalog_tools(),
                "active_categories_count": len(cfg.active_categories),
                "scope_source": cfg.source,
            }
        )

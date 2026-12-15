"""Read-only MCP Resources (toolbox24://...) offloading static catalogs from tools/list."""

from __future__ import annotations

import functools
import importlib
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
) -> None:
    """Register read-only toolbox24:// JSON resources on an MCPServer instance."""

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

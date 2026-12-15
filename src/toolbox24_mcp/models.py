"""Strict, 100%-documented Pydantic output models and TDQS-compliant JSON Schema cleaner."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def strip_schema_titles(
    node: Any,
    *,
    in_properties_map: bool = False,
    drop_defaults: bool = False,
    unwrap_optional_nulls: bool = False,
    is_root: bool = True,
) -> Any:
    """Normalize a Pydantic JSON Schema for MCP 2025-12 & Glama TDQS 5/5 compliance.

    - Strips JSON Schema metadata ``title`` keys (never a real property named ``title``).
    - When ``unwrap_optional_nulls=True`` (for ``inputSchema``), flattens Pydantic's
      ``{"anyOf": [{"type": T}, {"type": "null"}]}`` into ``{"type": T}`` so optional
      parameters emit zero union choices (``unionChoiceCount == 0``) and adds
      ``additionalProperties: false`` on the root object.
    - Preserves 100% of ``description``, ``enum``, ``default`` (non-null), ``minimum``,
      ``maximum``, ``minLength``, and ``examples`` metadata.
    """
    if isinstance(node, dict):
        cleaned: dict[str, Any] = {}
        for k, v in node.items():
            if k == "title" and not in_properties_map:
                continue
            cleaned[k] = strip_schema_titles(
                v,
                in_properties_map=(k == "properties"),
                drop_defaults=drop_defaults,
                unwrap_optional_nulls=unwrap_optional_nulls,
                is_root=False,
            )

        # Strip redundant "additionalProperties": True (JSON Schema default)
        if cleaned.get("additionalProperties") is True and cleaned.get("type") == "object":
            cleaned.pop("additionalProperties", None)

        # Flatten nullable anyOf branches cleanly
        any_of = cleaned.get("anyOf")
        if isinstance(any_of, list) and len(any_of) >= 2:
            null_branches = [b for b in any_of if b == {"type": "null"}]
            other_branches = [b for b in any_of if b != {"type": "null"}]
            if unwrap_optional_nulls and len(null_branches) == 1 and len(other_branches) == 1:
                other = other_branches[0]
                if isinstance(other, dict):
                    cleaned.pop("anyOf")
                    for ok, ov in other.items():
                        cleaned.setdefault(ok, ov)
            elif all(
                isinstance(b, dict) and set(b.keys()) == {"type"} and isinstance(b["type"], str)
                for b in any_of
            ):
                cleaned.pop("anyOf")
                cleaned["type"] = [b["type"] for b in any_of]
            elif len(null_branches) == 1 and len(other_branches) == 1:
                other = other_branches[0]
                if isinstance(other, dict) and isinstance(other.get("type"), str):
                    cleaned.pop("anyOf")
                    cleaned["type"] = [other["type"], "null"]
                    for ok, ov in other.items():
                        if ok != "type":
                            cleaned.setdefault(ok, ov)

        # Drop redundant "default": None on nullable/optional fields or all defaults on output schemas
        if "default" in cleaned and not in_properties_map and (drop_defaults or cleaned["default"] is None):
            cleaned.pop("default", None)

        # Enforce strict root inputSchema (additionalProperties: false)
        if is_root and unwrap_optional_nulls and cleaned.get("type") == "object":
            cleaned["additionalProperties"] = False

        return cleaned
    if isinstance(node, list):
        return [
            strip_schema_titles(
                item,
                drop_defaults=drop_defaults,
                unwrap_optional_nulls=unwrap_optional_nulls,
                is_root=False,
            )
            for item in node
        ]
    return node


class ConvertBatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float | str = Field(description="Numeric magnitude or exact decimal string to convert.")
    from_unit: str = Field(description="Source unit symbol or canonical key.")
    to_unit: str = Field(description="Target unit symbol or canonical key.")
    category: str | None = Field(default=None, description="Optional category slug for disambiguation.")


class ConvertResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float | str = Field(description="Converted value rounded to the requested precision (or formatted string for radix/color).")
    value_exact: str = Field(description="Full-precision exact decimal, rational, or canonical string representation.")
    from_unit: str = Field(description="Canonical source unit symbol or key used.")
    to_unit: str = Field(description="Canonical target unit symbol or key used.")
    category: str = Field(description="Shared physical dimension / category slug (e.g. 'pressure', 'temperature').")
    si_derivation_proof: dict[str, Any] | None = Field(
        default=None,
        description="Step-by-step coherent SI bridge derivation proof (omitted when include_proof=false).",
    )
    citation: dict[str, str] = Field(
        description="Metrology citation including ISO 80000 / NIST SP 811 / CODATA 2022 and canonical toolbox24.org URL."
    )
    is_active_route: bool = Field(description="Whether this directed unit pair has an active canonical route on toolbox24.org.")
    provenance: dict[str, Any] | None = Field(
        default=None,
        description="Precision and significant-figure provenance metadata (sigfigs_source, is_exact_si_factor).",
    )
    disambiguation: str | None = Field(
        default=None,
        description="Advisory note when gauge pressure, delta temperature, or regional unit defaults were applied.",
    )
    batch_results: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional per-item conversion results when invoked via batch conversion.",
    )
    note: str | None = Field(default=None, description="Optional scope or diagnostic note.")


class ResolveUnitResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(description="Original unit symbol, alias, or name queried.")
    normalized: str = Field(description="Deterministically canonicalized unit token after Unicode/SI-prefix normalization.")
    total: int = Field(description="Number of matching unit definitions found across the 93 categories.")
    matches: list[dict[str, Any]] = Field(
        description="Matching canonical unit records with category_slug, unit_key, symbol, name, conversion_type, and SI factors."
    )
    target_symbol: str | None = Field(
        default=None,
        description="Optional target unit symbol checked for pair compatibility.",
    )
    compatible: bool | None = Field(
        default=None,
        description="True when symbol and target_symbol share a convertible physical dimension; false on mismatch.",
    )
    matching_categories: list[str] | None = Field(
        default=None,
        description="Shared category slugs when symbol and target_symbol are directly convertible.",
    )
    recommended_bridges: list[dict[str, str]] | None = Field(
        default=None,
        description="Cross-dimension Engineering Bridge tool_ids (for execute_tool) linking incompatible physical quantities.",
    )
    disambiguation: str | None = Field(
        default=None,
        description="Disambiguation guidance for ambiguous symbols, gauge pressure, or delta temperature scales.",
    )


class ListCategoriesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_count: int = Field(description="Number of categories currently active in this session or request scope.")
    total_categories: int = Field(description="Total categories in the ToolBox24 catalog (93).")
    total_catalog_tools: int = Field(
        description="Total addressable catalog tools (139,800+ unit-pair routes + bridges + calculators + utilities)."
    )
    all_categories: bool = Field(description="True when all 93 categories are active.")
    scope_source: str = Field(description="Configuration source that determined active scope (e.g. 'default:all_categories').")
    group_filter: str | None = Field(default=None, description="Applied discipline group filter, if any.")
    pack_filter: str | None = Field(default=None, description="Applied domain pack filter, if any.")
    kind_filter: str | None = Field(default=None, description="Applied category kind filter ('converter', 'calculator', 'utility').")
    include_inactive: bool = Field(description="Whether inactive categories were included in the listing.")
    available_packs: list[str] = Field(description="Valid domain pack slugs accepted by search_tools(pack=...) and manage_categories.")
    groups: list[dict[str, Any]] = Field(description="Summary counts across all 9 scientific and engineering discipline groups.")
    categories: list[dict[str, Any]] = Field(description="Matching category entries with slug, kind, coherent_si_unit, unit_count, registered_tool_count, virtual_route_count, active_route_count, executable_tool_count, and bridge_id.")


class SearchToolsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(description="Original keyword or unit-pair query string (empty string in browse mode).")
    search_mode: str = Field(default="auto", description="Search ranking mode applied: 'auto', 'exact', 'keyword', or 'semantic'.")
    total: int = Field(description="Total matching tools/routes across the filtered scope (including virtual converter pairs in browse mode).")
    offset: int = Field(description="Zero-based pagination offset applied to this page.")
    limit: int = Field(description="Maximum number of results requested for this page (1-25).")
    has_more: bool = Field(description="True when additional matching results exist beyond offset + len(results).")
    next_offset: int | None = Field(default=None, description="Next offset value to fetch the following page, or null on the final page.")
    total_catalog_tools: int = Field(description="Total addressable tools in the full ToolBox24 catalog (140,000+).")
    pack_filter: str | None = Field(default=None, description="Applied domain pack slug filter, if any.")
    results: list[dict[str, Any]] = Field(description="Paginated tool summaries with exact tool_id, execute_via, tool_type, category_slug, relevance_score, match_reason, short_desc, and canonical_url.")
    inactive_matches: int = Field(description="Count of additional matches hidden in inactive categories (set include_inactive=true to reveal).")
    scope_source: str = Field(description="Configuration source that determined active category scope.")


class ToolSchemaResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(description="Exact canonical tool_id, bridge:<id>, converter:<slug>, <from>-to-<to> pair slug, or 'pipeline'.")
    slug: str = Field(description="URL-safe catalog slug.")
    name: str = Field(description="Human-readable tool name.")
    category_slug: str = Field(description="Parent category slug in the 93-category taxonomy.")
    tool_type: str = Field(description="Tool classification: 'bridge', 'calculator', 'utility', 'converter', or 'pipeline'.")
    execute_via: str = Field(
        default="execute_tool",
        description="Target MCP tool to invoke: 'convert_units' for converters/unit-pairs or 'execute_tool' for bridges/calculators/utilities/pipelines.",
    )
    short_desc: str = Field(description="Concise description of what the catalog tool computes.")
    canonical_url: str = Field(description="Canonical https://www.toolbox24.org reference URL.")
    requires_network: bool = Field(default=False, description="True if executing this tool performs an SSRF-guarded external network check.")
    is_active: bool = Field(default=True, description="Whether this tool's parent category is currently active.")
    input_schema: dict[str, Any] = Field(description="Exact JSON Schema describing accepted parameters, types, defaults, and enums.")
    example: dict[str, Any] = Field(description="Verified runnable example parameter object.")
    details: dict[str, Any] | None = Field(
        default=None,
        description="Additional metadata such as governing formula, ISO standard, coherent SI unit, or unit list.",
    )


class ExecuteToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(description="Executed tool_id, bridge:<id>, or 'pipeline'.")
    tool_type: str = Field(description="Executed tool classification ('bridge', 'calculator', 'utility', or 'pipeline').")
    outputs: dict[str, Any] = Field(description="Structured computation results, derivation steps, or transformed output payload.")
    diagnostics: dict[str, Any] | None = Field(
        default=None,
        description="Optional engineering diagnostics (status: OK/WARN/FAIL, regime, physical_bounds_ok, warnings, recommendations).",
    )
    citation: dict[str, str] = Field(description="Reference standards and canonical toolbox24.org URL.")
    pipeline_results: list[dict[str, Any]] | None = Field(
        default=None,
        description="Ordered step outputs when tool_id='pipeline'.",
    )
    failed_step_index: int | None = Field(
        default=None,
        description="Zero-based index of the first failing step in a pipeline, or null on full success.",
    )
    note: str | None = Field(default=None, description="Optional scope or operational advisory note.")
    success: bool = Field(default=True, description="True when execution completed without pipeline or bound failure.")
    provenance: dict[str, Any] | None = Field(
        default=None,
        description="Scientific provenance metadata (formula, standard, data_source) for the executed tool.",
    )
    execution: dict[str, Any] | None = Field(
        default=None,
        description="Execution timing and catalog integrity metadata (duration_ms, schema_version, catalog_sha256).",
    )


class ManageCategoriesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transport_mode: str = Field(description="Active transport mode ('stdio' persists to config.json; 'http' returns header guidance).")
    action: str = Field(description="Executed scope-mutation action ('enable', 'disable', 'enable_pack', or 'reset').")
    active_categories: list[str] = Field(description="Sorted list of currently active category slugs.")
    active_count: int = Field(description="Number of active categories after applying the action.")
    total_categories: int = Field(description="Total available categories in the catalog (93).")
    all_categories: bool = Field(description="True when all 93 categories are active.")
    persisted: bool = Field(description="True when the updated scope was persisted to global config.json (stdio only).")
    requested_categories: list[str] | None = Field(
        default=None,
        description="Target category set computed for stateless HTTP header guidance.",
    )
    suggested_header_value: str | None = Field(
        default=None,
        description="Ready-to-use X-Toolbox24-Categories HTTP header value (stateless HTTP mode).",
    )
    meta: dict[str, Any] | None = Field(default=None, description="Transport and config path metadata.")
    note: str | None = Field(default=None, description="Operational guidance note.")


class SmartSolveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool = Field(description="True when the request was resolved and executed cleanly.")
    intent: str = Field(description="Detected computational intent (e.g. unit_conversion, engineering_bridge_chain, scientific_calculator).")
    selected_tool: str | None = Field(default=None, description="Primary catalog tool_id or convert_units selected.")
    plan_steps: list[str] = Field(description="Ordered deterministic execution plan steps taken.")
    extracted_inputs: dict[str, Any] = Field(description="Quantities, units, and parameters extracted from the request.")
    outputs: dict[str, Any] = Field(description="Computed outputs and optional target unit conversions.")
    diagnostics: dict[str, Any] | None = Field(default=None, description="Engineering diagnostics and physical-bounds validation.")
    recommended_next_tools: list[str] = Field(description="Suggested follow-up catalog tool_id identifiers.")
    citation: dict[str, str] = Field(description="Reference standards and canonical toolbox24.org URL.")
    execution: dict[str, Any] | None = Field(default=None, description="Execution timing metadata (duration_ms).")

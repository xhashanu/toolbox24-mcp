"""Read-only SQLite FTS5 catalog index for units, categories, tools, and bridges."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Literal

from toolbox24_mcp.index.normalizer import (
    build_gauge_disambiguation_notice,
    normalize_unit_token,
)

if TYPE_CHECKING:
    from typing_extensions import Self

_PAIR_QUERY_RE = re.compile(r"^\s*(.+?)\s+(?:to|->|into|in)\s+(.+?)\s*$", re.IGNORECASE)
_FTS_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_PURE_NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
_FTS_STOPWORDS: frozenset[str] = frozenset(
    {
        "to",
        "in",
        "into",
        "from",
        "of",
        "the",
        "a",
        "an",
        "with",
        "and",
        "or",
        "for",
        "by",
        "on",
        "is",
        "are",
        "at",
        "as",
        "what",
        "how",
        "calculate",
        "compute",
        "find",
        "convert",
        "get",
        "generated",
        "using",
        "between",
    }
)

# Domain synonym & intent aliases for semantic / natural-language discovery
_SEMANTIC_ALIASES: dict[str, tuple[str, ...]] = {
    "hydraulic": ("pressure_hydraulic_force", "darcy-weisbach-drop", "reynolds-number-calculator"),
    "cylinder": ("pressure_hydraulic_force",),
    "bore": ("pressure_hydraulic_force", "pipe-schedule-lookup"),
    "piston": ("pressure_hydraulic_force",),
    "reynolds": ("reynolds-number-calculator", "darcy-weisbach-drop"),
    "turbulent": ("reynolds-number-calculator", "darcy-weisbach-drop"),
    "laminar": ("reynolds-number-calculator", "darcy-weisbach-drop"),
    "head loss": ("darcy-weisbach-drop",),
    "pipe": ("darcy-weisbach-drop", "pipe-schedule-lookup", "reynolds-number-calculator"),
    "steam": ("fluid-properties-lookup",),
    "iapws": ("fluid-properties-lookup",),
    "wet bulb": ("psychrometric-moist-air-calculator",),
    "dew point": ("psychrometric-moist-air-calculator",),
    "humidity": ("psychrometric-moist-air-calculator",),
    "lmtd": ("heat-exchanger-lmtd-calculator",),
    "heat exchanger": ("heat-exchanger-lmtd-calculator",),
    "mach": ("isentropic-compressible-flow-calculator",),
    "compressible": ("isentropic-compressible-flow-calculator",),
    "awg": ("awg-ampacity-lookup", "wire-voltage-drop-calculator"),
    "voltage drop": ("wire-voltage-drop-calculator", "awg-ampacity-lookup"),
    "ohms": ("ohms-law-calculator",),
    "ohm": ("ohms-law-calculator",),
    "wavelength": ("frequency_em_wavelength", "optical-dispersion-lookup"),
    "sellmeier": ("optical-dispersion-lookup",),
    "refractive": ("optical-dispersion-lookup",),
    "codata": ("codata-iaea-constants",),
    "nuclide": ("codata-iaea-constants",),
    "half life": ("codata-iaea-constants",),
    "torque": ("angular_acceleration_torque", "torque_power_rpm"),
    "heat flux": ("thermal_conductivity_heat_flux",),
    "capacitor": ("capacitance_charge_voltage",),
    "stored charge": ("capacitance_charge_voltage",),
    "arrhenius": ("arrhenius-equation-calculator",),
    "planck": ("blackbody-radiation-calculator", "codata-iaea-constants"),
    "stefan": ("blackbody-radiation-calculator",),
    "wien": ("blackbody-radiation-calculator",),
}


def _extract_concept_tokens(raw_query: str) -> list[str]:
    """Extract normalized non-stopword concept tokens; drop pure numbers when concepts exist."""
    tokens = _FTS_TOKEN_RE.findall(raw_query)
    if not tokens:
        return []
    filtered = [t for t in tokens if t.lower() not in _FTS_STOPWORDS]
    effective = filtered if filtered else tokens
    non_numeric = [t for t in effective if not _PURE_NUM_RE.match(t)]
    return non_numeric if non_numeric else effective


def _build_fts_queries(raw_query: str) -> tuple[str, str]:
    """Sanitize a free-text query into safe FTS5 (AND, OR) MATCH expressions."""
    effective = _extract_concept_tokens(raw_query)
    if not effective:
        return "", ""

    parts: list[str] = []
    for tok in effective:
        escaped = tok.replace('"', '""')
        if len(escaped) >= 2:
            parts.append(f'"{escaped}"*')
        else:
            parts.append(f'"{escaped}"')

    and_expr = " ".join(parts)
    or_expr = " OR ".join(parts) if len(parts) > 1 else ""
    return and_expr, or_expr


def _bm25_to_score(raw_bm25: float | None, *, base: float = 0.72) -> float:
    """Convert SQLite FTS5 negative BM25 rank into a bounded (0, 1) score."""
    if raw_bm25 is None:
        return base
    mag = abs(float(raw_bm25))
    # Monotonic saturation: mag=0 -> base*0.65, mag=10 -> ~0.88, mag=30 -> ~0.95
    return min(0.96, base * 0.65 + (1.0 - base * 0.65) * (mag / (mag + 6.0)))


def _row_to_category(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["all_pairs_active"] = bool(data.get("all_pairs_active", 1))
    return data


def _row_to_unit(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw_aliases = data.get("aliases")
    if isinstance(raw_aliases, str):
        try:
            parsed = json.loads(raw_aliases)
            data["aliases"] = parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            data["aliases"] = []
    elif not isinstance(raw_aliases, list):
        data["aliases"] = []
    return data


def _row_to_tool(row: sqlite3.Row) -> dict[str, Any]:
    from toolbox24_mcp.engines.schema_validator import enrich_tool_input_schema

    data = dict(row)
    data["requires_network"] = bool(data.get("requires_network", 0))
    for src_key, dst_key in (("input_schema_json", "input_schema"), ("example_json", "example")):
        raw = data.get(src_key)
        if isinstance(raw, str) and raw:
            try:
                data[dst_key] = json.loads(raw)
            except json.JSONDecodeError:
                data[dst_key] = {}
        else:
            data[dst_key] = {}
    data["input_schema"] = enrich_tool_input_schema(
        str(data.get("tool_id") or ""),
        str(data.get("tool_type") or ""),
        str(data.get("category_slug") or ""),
        bool(data["requires_network"]),
        data["input_schema"],
    )
    return data


class CatalogIndex:
    """Thread-safe read-only query interface over ``catalog.sqlite``."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        mode: Literal["stdio", "http"] = "stdio",
    ) -> None:
        self.db_path = (
            Path(db_path) if db_path is not None else Path(__file__).with_name("catalog.sqlite")
        )
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Catalog database not found: {self.db_path}")

        self.mode = mode
        self._lock = threading.RLock()
        uri_path = self.db_path.resolve().as_posix()
        uri = f"file:{uri_path}?mode=ro&immutable=1"

        if mode == "http":
            src = sqlite3.connect(uri, uri=True)
            try:
                mem = sqlite3.connect(":memory:", check_same_thread=False)
                src.backup(mem)
            finally:
                src.close()
            self._conn: sqlite3.Connection | None = mem
        else:
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)

        self._conn.row_factory = sqlite3.Row

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _conn_or_raise(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("CatalogIndex connection is closed.")
        return self._conn

    def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            conn = self._conn_or_raise()
            return conn.execute(sql, params).fetchall()

    def _fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self._lock:
            conn = self._conn_or_raise()
            return conn.execute(sql, params).fetchone()

    def get_meta(self) -> dict[str, str]:
        """Return all key-value metadata rows from ``meta``."""
        rows = self._fetchall("SELECT key, value FROM meta")
        return {str(r["key"]): str(r["value"]) for r in rows}

    def get_catalog_integrity(self) -> dict[str, str]:
        """Return schema version, canonical catalog_sha256, and catalog counts."""
        meta = self.get_meta()
        total_pairs = meta.get("total_active_pairs", "0")
        total_tools = meta.get("total_tools", "0")
        total_catalog = meta.get("total_catalog_tools") or str(int(total_pairs) + int(total_tools))
        return {
            "schema_version": meta.get("schema_version", "unknown"),
            "catalog_sha256": meta.get("catalog_sha256", ""),
            "total_categories": meta.get("total_categories", "0"),
            "total_units": meta.get("total_units", "0"),
            "total_active_pairs": total_pairs,
            "total_bridges": meta.get("total_bridges", "0"),
            "total_tools": total_tools,
            "total_catalog_tools": total_catalog,
        }

    def get_total_catalog_tools(self) -> int:
        """Return total addressable catalog tools (combinatorial converter routes + bridges + calculators + utilities)."""
        meta = self.get_meta()
        if "total_catalog_tools" in meta:
            return int(meta["total_catalog_tools"])
        return int(meta.get("total_active_pairs", "0")) + int(meta.get("total_tools", "0"))

    def resolve_combinatorial_pair_slug(self, slug_or_id: str) -> dict[str, Any] | None:
        """Resolve a virtual '<from-slug>-to-<to-slug>' combinatorial converter slug against units."""
        clean = slug_or_id.strip().lower()
        if "-to-" not in clean or ":" in clean:
            return None
        # Try splitting on each '-to-' occurrence (handles rare unit slugs containing '-to-')
        start = 0
        while True:
            pos = clean.find("-to-", start)
            if pos == -1:
                return None
            from_part = clean[:pos].strip()
            to_part = clean[pos + 4 :].strip()
            start = pos + 4
            if not from_part or not to_part:
                continue
            pair_res = self.resolve_unit_pair(from_part, to_part)
            if pair_res["ok"] and pair_res["matches"]:
                m = pair_res["matches"][0]
                c_slug = m["category_slug"]
                u_from = m["from_unit"]
                u_to = m["to_unit"]
                if u_from["unit_key"] == u_to["unit_key"]:
                    continue
                pair_active = self.is_pair_active(c_slug, u_from["unit_key"], u_to["unit_key"])
                canonical_slug = f"{u_from['slug']}-to-{u_to['slug']}"
                url = (
                    f"https://www.toolbox24.org/{canonical_slug}"
                    if pair_active
                    else f"https://www.toolbox24.org/{c_slug}"
                )
                return {
                    "tool_id": canonical_slug,
                    "slug": canonical_slug,
                    "category_slug": c_slug,
                    "category_name": m["category"]["name"],
                    "from_unit": u_from,
                    "to_unit": u_to,
                    "is_active_route": pair_active,
                    "canonical_url": url,
                    "execute_via": "convert_units",
                }

    def enumerate_virtual_pairs(
        self,
        category_slugs: list[str],
        offset: int = 0,
        limit: int = 10,
        active_set: frozenset[str] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Paginate virtual '<from-slug>-to-<to-slug>' converter routes across converter categories in O(U)."""
        if not category_slugs:
            return [], 0
        placeholders = ",".join("?" for _ in category_slugs)
        cat_rows = self._fetchall(
            f"""
            SELECT slug, name, unit_count, active_pair_count, all_pairs_active
            FROM categories
            WHERE kind = 'converter' AND slug IN ({placeholders}) AND active_pair_count > 0
            ORDER BY slug
            """,
            tuple(category_slugs),
        )
        total_pairs = sum(int(r["active_pair_count"]) for r in cat_rows)
        if offset >= total_pairs or limit <= 0:
            return [], total_pairs

        out: list[dict[str, Any]] = []
        cursor = 0
        remaining = limit
        for cat in cat_rows:
            cat_pairs = int(cat["active_pair_count"])
            if cursor + cat_pairs <= offset:
                cursor += cat_pairs
                continue
            local_skip = max(0, offset - cursor)
            c_slug = str(cat["slug"])
            c_name = str(cat["name"])
            is_active_cat = active_set is None or c_slug in active_set
            units = self.get_units_for_category(c_slug)
            n = len(units)
            if n < 2:
                cursor += cat_pairs
                continue

            inactive_set: set[tuple[str, str]] = set()
            if int(cat["all_pairs_active"]) == 0:
                in_rows = self._fetchall(
                    "SELECT from_key, to_key FROM inactive_pairs WHERE category_slug = ?",
                    (c_slug,),
                )
                inactive_set = {(str(r["from_key"]), str(r["to_key"])) for r in in_rows}

            if not inactive_set:
                # Direct O(1) index arithmetic when all pairs are active
                idx_pos = local_skip
                max_pos = n * (n - 1)
                while remaining > 0 and idx_pos < max_pos:
                    i = idx_pos // (n - 1)
                    rem = idx_pos % (n - 1)
                    j = rem if rem < i else rem + 1
                    u_from = units[i]
                    u_to = units[j]
                    pair_slug = f"{u_from['slug']}-to-{u_to['slug']}"
                    out.append(
                        {
                            "tool_id": pair_slug,
                            "execute_via": "convert_units",
                            "result_type": "pair",
                            "tool_type": "converter",
                            "name": f"{u_from['name']} to {u_to['name']}",
                            "category_slug": c_slug,
                            "from_unit": u_from["symbol"] or u_from["unit_key"],
                            "to_unit": u_to["symbol"] or u_to["unit_key"],
                            "short_desc": f"Convert {u_from['name']} ({u_from['symbol']}) to {u_to['name']} ({u_to['symbol']}) in {c_name}",
                            "canonical_url": f"https://www.toolbox24.org/{pair_slug}",
                            "is_active": is_active_cat,
                            "is_active_route": True,
                        }
                    )
                    idx_pos += 1
                    remaining -= 1
            else:
                skipped = 0
                for i, u_from in enumerate(units):
                    if remaining <= 0:
                        break
                    fk = u_from["unit_key"]
                    for j, u_to in enumerate(units):
                        if i == j or (fk, u_to["unit_key"]) in inactive_set:
                            continue
                        if skipped < local_skip:
                            skipped += 1
                            continue
                        pair_slug = f"{u_from['slug']}-to-{u_to['slug']}"
                        out.append(
                            {
                                "tool_id": pair_slug,
                                "execute_via": "convert_units",
                                "result_type": "pair",
                                "tool_type": "converter",
                                "name": f"{u_from['name']} to {u_to['name']}",
                                "category_slug": c_slug,
                                "from_unit": u_from["symbol"] or u_from["unit_key"],
                                "to_unit": u_to["symbol"] or u_to["unit_key"],
                                "short_desc": f"Convert {u_from['name']} ({u_from['symbol']}) to {u_to['name']} ({u_to['symbol']}) in {c_name}",
                                "canonical_url": f"https://www.toolbox24.org/{pair_slug}",
                                "is_active": is_active_cat,
                                "is_active_route": True,
                            }
                        )
                        remaining -= 1
                        if remaining <= 0:
                            break
            cursor += cat_pairs
            if remaining <= 0:
                break

        return out, total_pairs

    def get_all_bridges(self) -> list[dict[str, Any]]:
        """Return all engineering bridge summaries ordered by bridge_id."""
        rows = self._fetchall(
            "SELECT bridge_id, category_slug, config_json FROM bridges ORDER BY bridge_id"
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            cfg = json.loads(r["config_json"])
            out.append(
                {
                    "bridge_id": str(r["bridge_id"]),
                    "tool_id": f"bridge:{r['bridge_id']}",
                    "category_slug": str(r["category_slug"]),
                    "title": str(cfg.get("title") or r["bridge_id"]),
                    "governing_law_forward": str(cfg.get("governing_law_forward") or ""),
                    "governing_law_reverse": str(cfg.get("governing_law_reverse") or ""),
                    "allow_reverse": bool(cfg.get("allow_reverse", False)),
                    "input_base_unit": str(cfg.get("input_base_unit") or ""),
                    "output_base_unit": str(cfg.get("output_base_unit") or ""),
                }
            )
        return out

    def find_bridges_between(
        self,
        from_categories: list[str],
        to_categories: list[str],
    ) -> list[dict[str, str]]:
        """Find engineering bridges whose category or output links two physical quantities."""
        if not from_categories or not to_categories:
            return []
        from_set = set(from_categories)
        to_set = set(to_categories)
        # Collect target category SI/base symbols to match bridge output_base_unit
        target_symbols: set[str] = set()
        for slug in to_set:
            cat = self.get_category(slug)
            if cat and cat.get("coherent_si_unit"):
                target_symbols.add(str(cat["coherent_si_unit"]).strip())
        source_symbols: set[str] = set()
        for slug in from_set:
            cat = self.get_category(slug)
            if cat and cat.get("coherent_si_unit"):
                source_symbols.add(str(cat["coherent_si_unit"]).strip())

        candidates: list[dict[str, str]] = []
        seen: set[str] = set()
        for b in self.get_all_bridges():
            bid = b["bridge_id"]
            if bid in seen:
                continue
            b_cat = b["category_slug"]
            out_unit = b["output_base_unit"].strip()
            in_unit = b["input_base_unit"].strip()
            if b_cat in from_set and out_unit and out_unit in target_symbols:
                seen.add(bid)
                candidates.append(
                    {
                        "tool_id": f"bridge:{bid}",
                        "direction": "forward",
                        "title": b["title"],
                        "governing_law": b["governing_law_forward"],
                    }
                )
            elif b_cat in to_set and b["allow_reverse"] and out_unit and out_unit in source_symbols:
                seen.add(bid)
                candidates.append(
                    {
                        "tool_id": f"bridge:{bid}",
                        "direction": "reverse",
                        "title": b["title"],
                        "governing_law": b["governing_law_reverse"] or b["governing_law_forward"],
                    }
                )
            elif b_cat in from_set and in_unit and out_unit and any(
                tok in bid for tok in (s.replace("-", "_") for s in to_set)
            ):
                seen.add(bid)
                candidates.append(
                    {
                        "tool_id": f"bridge:{bid}",
                        "direction": "forward",
                        "title": b["title"],
                        "governing_law": b["governing_law_forward"],
                    }
                )
        return candidates[:5]

    def reverse_lookup_unit(self, token: str) -> dict[str, Any]:
        """Reverse-lookup a unit token across all 93 categories with disambiguation details."""
        norm = normalize_unit_token(token)
        matches = self.resolve_unit_token(token)
        return {
            "query": token,
            "normalized": norm.canonical,
            "disambiguation": norm.disambiguation,
            "total": len(matches),
            "matches": [
                {
                    "category_slug": m["category_slug"],
                    "unit_key": m["unit_key"],
                    "name": m["name"],
                    "symbol": m["symbol"],
                    "conversion_type": m["conversion_type"],
                    "factor_to_si": m["factor_to_si"],
                    "offset_to_si": m["offset_to_si"],
                }
                for m in matches
            ],
        }

    def get_all_categories(self) -> list[dict[str, Any]]:
        """Return all categories ordered by discipline group and slug."""
        rows = self._fetchall("SELECT * FROM categories ORDER BY discipline_group, slug")
        return [_row_to_category(r) for r in rows]

    def get_category(self, slug: str) -> dict[str, Any] | None:
        """Resolve a category by slug, key, or normalized name."""
        raw = slug.strip()
        if not raw:
            return None

        row = self._fetchone(
            "SELECT * FROM categories WHERE slug = ? OR key = ? LIMIT 1",
            (raw, raw),
        )
        if row is None:
            low = raw.lower()
            norm_slug = low.replace("_", "-").replace(" ", "-")
            norm_key = low.replace("-", "_").replace(" ", "_")
            row = self._fetchone(
                "SELECT * FROM categories WHERE slug = ? OR key = ? OR LOWER(name) = ? LIMIT 1",
                (norm_slug, norm_key, low),
            )
        return _row_to_category(row) if row is not None else None

    def get_units_for_category(self, slug: str) -> list[dict[str, Any]]:
        """Return all units belonging to a category slug or key."""
        cat = self.get_category(slug)
        cat_slug = cat["slug"] if cat is not None else slug.strip().lower().replace("_", "-")
        rows = self._fetchall(
            "SELECT * FROM units WHERE category_slug = ? ORDER BY rowid",
            (cat_slug,),
        )
        return [_row_to_unit(r) for r in rows]

    def get_unit(self, category_slug: str, unit_key: str) -> dict[str, Any] | None:
        """Return a single unit record by exact category slug and unit key."""
        row = self._fetchone(
            "SELECT * FROM units WHERE category_slug = ? AND unit_key = ? LIMIT 1",
            (category_slug, unit_key),
        )
        return _row_to_unit(row) if row is not None else None

    def resolve_unit_token(
        self,
        token: str,
        category_slug: str | None = None,
    ) -> list[dict[str, Any]]:
        """Resolve a unit token (symbol, key, slug, name, or alias) to matching units.

        Applies deterministic pre-FTS normalization (Unicode, anchored ASCII micro prefix,
        superscripts, delta temperature, gauge pressure, and bare SI symbol guards) and
        checks case-sensitive exact matches before case-insensitive fallbacks.
        """
        raw = token.strip()
        if not raw:
            return []

        cat_filter: str | None = None
        if category_slug is not None:
            cat = self.get_category(category_slug)
            if cat is None:
                return []
            cat_filter = cat["slug"]

        norm = normalize_unit_token(raw, category_slug=cat_filter)
        effective_cat = cat_filter if cat_filter is not None else norm.forced_category

        # 0. Direct forced (category, unit_key) resolution from deterministic normalizer
        if effective_cat is not None and norm.forced_unit_key is not None:
            direct = self.get_unit(effective_cat, norm.forced_unit_key)
            if direct is not None:
                return [direct]

        lookup_tokens = list(dict.fromkeys([norm.canonical, raw]))
        seen: set[tuple[str, str]] = set()
        results: list[dict[str, Any]] = []

        def _collect(rows: list[sqlite3.Row]) -> None:
            for r in rows:
                pair = (str(r["category_slug"]), str(r["unit_key"]))
                if pair not in seen:
                    seen.add(pair)
                    results.append(_row_to_unit(r))

        # 1. Exact case-sensitive matches (preserves SI prefixes like mJ vs MJ, µF vs UF)
        for tok in lookup_tokens:
            if effective_cat is not None:
                _collect(
                    self._fetchall(
                        """
                        SELECT u.*
                        FROM unit_aliases a
                        JOIN units u ON u.category_slug = a.category_slug AND u.unit_key = a.unit_key
                        WHERE a.is_case_sensitive = 1 AND a.alias = ? AND a.category_slug = ?
                        ORDER BY u.rowid
                        """,
                        (tok, effective_cat),
                    )
                )
                _collect(
                    self._fetchall(
                        "SELECT * FROM units WHERE category_slug = ? AND symbol = ? ORDER BY rowid",
                        (effective_cat, tok),
                    )
                )
            else:
                _collect(
                    self._fetchall(
                        """
                        SELECT u.*
                        FROM unit_aliases a
                        JOIN units u ON u.category_slug = a.category_slug AND u.unit_key = a.unit_key
                        WHERE a.is_case_sensitive = 1 AND a.alias = ?
                        ORDER BY u.category_slug, u.rowid
                        """,
                        (tok,),
                    )
                )
                _collect(
                    self._fetchall(
                        "SELECT * FROM units WHERE symbol = ? ORDER BY category_slug, rowid",
                        (tok,),
                    )
                )

        if results:
            return results

        # Do not fold SI-case-sensitive prefixed tokens (e.g., mJ vs MJ, uF vs UF) into unrelated case-insensitive symbols
        if norm.is_si_case_sensitive:
            return []

        # 2. Case-insensitive matches across keys, slugs, aliases, names, and symbols
        variant_list: list[str] = []
        for tok in lookup_tokens:
            low = tok.lower()
            variant_list.extend([low, low.replace("-", "_").replace(" ", "_"), low.replace("_", "-").replace(" ", "-")])
        variants = tuple(dict.fromkeys(variant_list))
        placeholders = ",".join("?" for _ in variants)

        if effective_cat is not None:
            _collect(
                self._fetchall(
                    f"""
                    SELECT * FROM units
                    WHERE category_slug = ?
                      AND (LOWER(unit_key) IN ({placeholders}) OR LOWER(slug) IN ({placeholders}))
                    ORDER BY rowid
                    """,
                    (effective_cat, *variants, *variants),
                )
            )
            _collect(
                self._fetchall(
                    f"""
                    SELECT u.*
                    FROM unit_aliases a
                    JOIN units u ON u.category_slug = a.category_slug AND u.unit_key = a.unit_key
                    WHERE a.is_case_sensitive = 0 AND a.category_slug = ? AND a.alias IN ({placeholders})
                    ORDER BY u.rowid
                    """,
                    (effective_cat, *variants),
                )
            )
            _collect(
                self._fetchall(
                    f"""
                    SELECT * FROM units
                    WHERE category_slug = ?
                      AND (LOWER(name) IN ({placeholders}) OR LOWER(symbol) IN ({placeholders}))
                    ORDER BY rowid
                    """,
                    (effective_cat, *variants, *variants),
                )
            )
        else:
            _collect(
                self._fetchall(
                    f"""
                    SELECT * FROM units
                    WHERE LOWER(unit_key) IN ({placeholders}) OR LOWER(slug) IN ({placeholders})
                    ORDER BY category_slug, rowid
                    """,
                    (*variants, *variants),
                )
            )
            _collect(
                self._fetchall(
                    f"""
                    SELECT u.*
                    FROM unit_aliases a
                    JOIN units u ON u.category_slug = a.category_slug AND u.unit_key = a.unit_key
                    WHERE a.is_case_sensitive = 0 AND a.alias IN ({placeholders})
                    ORDER BY u.category_slug, u.rowid
                    """,
                    variants,
                )
            )
            _collect(
                self._fetchall(
                    f"""
                    SELECT * FROM units
                    WHERE LOWER(name) IN ({placeholders}) OR LOWER(symbol) IN ({placeholders})
                    ORDER BY category_slug, rowid
                    """,
                    (*variants, *variants),
                )
            )

        return results

    def resolve_unit_pair(
        self,
        from_token: str,
        to_token: str,
        category_slug: str | None = None,
    ) -> dict[str, Any]:
        """Resolve a pair of unit tokens into candidate category matches."""
        from_norm = normalize_unit_token(from_token, category_slug=category_slug)
        to_norm = normalize_unit_token(to_token, category_slug=category_slug)

        # If either side explicitly specifies a delta temperature scale and no category was given,
        # bind both sides to temperature-interval so Δ°C -> °F resolves cleanly in interval mode.
        effective_category = category_slug
        if effective_category is None and (
            from_norm.is_delta_temperature or to_norm.is_delta_temperature
        ):
            effective_category = "temperature-interval"

        notices: list[str] = []
        for n in (from_norm, to_norm):
            if n.disambiguation and n.disambiguation not in notices:
                notices.append(n.disambiguation)

        if effective_category is not None:
            cat = self.get_category(effective_category)
            if cat is None:
                return {
                    "ok": False,
                    "matches": [],
                    "from_categories": [],
                    "to_categories": [],
                    "disambiguation": None,
                    "error": f"Unknown category {effective_category!r}.",
                }
            cat_slug = cat["slug"]
            from_matches = self.resolve_unit_token(from_token, category_slug=cat_slug)
            to_matches = self.resolve_unit_token(to_token, category_slug=cat_slug)
            if not from_matches:
                return {
                    "ok": False,
                    "matches": [],
                    "from_categories": [],
                    "to_categories": [cat_slug] if to_matches else [],
                    "disambiguation": None,
                    "error": f"Unit {from_token!r} is not in category {cat_slug!r}.",
                }
            if not to_matches:
                return {
                    "ok": False,
                    "matches": [],
                    "from_categories": [cat_slug],
                    "to_categories": [],
                    "disambiguation": None,
                    "error": f"Unit {to_token!r} is not in category {cat_slug!r}.",
                }
            gauge_note = build_gauge_disambiguation_notice(
                from_matches[0]["unit_key"], to_matches[0]["unit_key"], from_token, to_token
            )
            if gauge_note and gauge_note not in notices:
                notices.append(gauge_note)
            return {
                "ok": True,
                "matches": [
                    {
                        "category_slug": cat_slug,
                        "category": cat,
                        "from_unit": from_matches[0],
                        "to_unit": to_matches[0],
                    }
                ],
                "from_categories": [cat_slug],
                "to_categories": [cat_slug],
                "disambiguation": " ".join(notices) if notices else None,
                "error": None,
            }

        from_matches = self.resolve_unit_token(from_token)
        to_matches = self.resolve_unit_token(to_token)

        from_by_cat: dict[str, dict[str, Any]] = {}
        for u in from_matches:
            from_by_cat.setdefault(u["category_slug"], u)

        to_by_cat: dict[str, dict[str, Any]] = {}
        for u in to_matches:
            to_by_cat.setdefault(u["category_slug"], u)

        from_cats = sorted(from_by_cat)
        to_cats = sorted(to_by_cat)

        if not from_by_cat:
            return {
                "ok": False,
                "matches": [],
                "from_categories": [],
                "to_categories": to_cats,
                "disambiguation": None,
                "error": f"Unknown source unit {from_token!r}.",
            }
        if not to_by_cat:
            return {
                "ok": False,
                "matches": [],
                "from_categories": from_cats,
                "to_categories": [],
                "disambiguation": None,
                "error": f"Unknown target unit {to_token!r}.",
            }

        common = sorted(set(from_by_cat) & set(to_by_cat))
        if not common:
            return {
                "ok": False,
                "matches": [],
                "from_categories": from_cats,
                "to_categories": to_cats,
                "disambiguation": None,
                "error": (
                    f"Dimensional mismatch: {from_token!r} belongs to {from_cats}, "
                    f"while {to_token!r} belongs to {to_cats}."
                ),
            }

        matches: list[dict[str, Any]] = []
        for slug in common:
            cat = self.get_category(slug)
            if cat is None:
                continue
            gauge_note = build_gauge_disambiguation_notice(
                from_by_cat[slug]["unit_key"], to_by_cat[slug]["unit_key"], from_token, to_token
            )
            if gauge_note and gauge_note not in notices:
                notices.append(gauge_note)
            matches.append(
                {
                    "category_slug": slug,
                    "category": cat,
                    "from_unit": from_by_cat[slug],
                    "to_unit": to_by_cat[slug],
                }
            )

        return {
            "ok": bool(matches),
            "matches": matches,
            "from_categories": from_cats,
            "to_categories": to_cats,
            "disambiguation": " ".join(notices) if notices else None,
            "error": None if matches else "No valid matching categories found.",
        }

    def is_pair_active(self, category_slug: str, from_key: str, to_key: str) -> bool:
        """Check whether a directed unit pair has an active canonical route."""
        if from_key == to_key:
            return True

        cat_row = self._fetchone(
            "SELECT all_pairs_active FROM categories WHERE slug = ? LIMIT 1",
            (category_slug,),
        )
        if cat_row is None:
            return False
        if int(cat_row["all_pairs_active"]) == 1:
            return True

        inactive = self._fetchone(
            """
            SELECT 1 FROM inactive_pairs
            WHERE category_slug = ? AND from_key = ? AND to_key = ?
            LIMIT 1
            """,
            (category_slug, from_key, to_key),
        )
        return inactive is None

    def _safe_fts_fetchall(self, sql: str, fts_expr: str, params: tuple[Any, ...]) -> list[sqlite3.Row]:
        if not fts_expr:
            return []
        try:
            return self._fetchall(sql, (fts_expr, *params))
        except sqlite3.OperationalError:
            return []

    def search_tools(
        self,
        query: str = "",
        active_categories: set[str] | frozenset[str] | None = None,
        category: str | None = None,
        pack: str | None = None,
        sub_category: str | None = None,
        tool_type: str | None = None,
        limit: int = 10,
        offset: int = 0,
        include_inactive: bool = False,
        search_mode: Literal["auto", "exact", "keyword", "semantic"] = "auto",
        min_score: float = 0.0,
    ) -> dict[str, Any]:
        """Search or browse tools, bridges, calculators, utilities, and 139k+ unit routes with pagination."""
        from toolbox24_mcp.config import PACKS

        mode = search_mode if search_mode in ("auto", "exact", "keyword", "semantic") else "auto"
        limit_clamped = max(1, min(int(limit), 25))
        offset_clamped = max(0, int(offset))
        active_set = frozenset(active_categories) if active_categories is not None else None
        total_catalog_tools = self.get_total_catalog_tools()

        pack_slug: str | None = None
        pack_cats: frozenset[str] | None = None
        if pack is not None and pack.strip():
            pack_key = pack.strip().lower().removeprefix("pack:").replace("-", "_")
            if pack_key not in PACKS:
                return {
                    "query": query,
                    "search_mode": mode,
                    "total": 0,
                    "offset": offset_clamped,
                    "limit": limit_clamped,
                    "has_more": False,
                    "next_offset": None,
                    "total_catalog_tools": total_catalog_tools,
                    "pack_filter": pack,
                    "results": [],
                    "inactive_matches": 0,
                }
            pack_slug = pack_key
            pack_cats = frozenset(PACKS[pack_key])

        cat_filter: str | None = None
        if category is not None and category.strip():
            cat = self.get_category(category)
            if cat is None:
                return {
                    "query": query,
                    "search_mode": mode,
                    "total": 0,
                    "offset": offset_clamped,
                    "limit": limit_clamped,
                    "has_more": False,
                    "next_offset": None,
                    "total_catalog_tools": total_catalog_tools,
                    "pack_filter": pack_slug,
                    "results": [],
                    "inactive_matches": 0,
                }
            cat_filter = cat["slug"]

        sub_filter = sub_category.strip().lower().replace("-", "_") if sub_category and sub_category.strip() else None

        def _is_cat_in_pack(c_slug: str) -> bool:
            return pack_cats is None or c_slug in pack_cats

        def _is_cat_visible(c_slug: str) -> bool:
            return include_inactive or active_set is None or c_slug in active_set

        clean_query = query.strip()

        # 0. Browse mode (empty query): deterministic paginated listing across tools + virtual 139k+ converter routes
        if not clean_query:
            all_cats = self.get_all_categories()
            candidate_cats: list[str] = []
            inactive_matches = 0
            for c in all_cats:
                c_slug = str(c["slug"])
                if cat_filter is not None and c_slug != cat_filter:
                    continue
                if not _is_cat_in_pack(c_slug):
                    continue
                if not _is_cat_visible(c_slug):
                    inactive_matches += int(c["tool_count"]) + int(c["active_pair_count"])
                    continue
                candidate_cats.append(c_slug)

            if not candidate_cats:
                return {
                    "query": "",
                    "search_mode": mode,
                    "total": 0,
                    "offset": offset_clamped,
                    "limit": limit_clamped,
                    "has_more": False,
                    "next_offset": None,
                    "total_catalog_tools": total_catalog_tools,
                    "pack_filter": pack_slug,
                    "results": [],
                    "inactive_matches": inactive_matches,
                }

            db_tools_total = 0
            db_page: list[dict[str, Any]] = []
            if tool_type != "converter":
                placeholders = ",".join("?" for _ in candidate_cats)
                where = [f"category_slug IN ({placeholders})"]
                params: list[Any] = list(candidate_cats)
                if tool_type is not None:
                    where.append("tool_type = ?")
                    params.append(tool_type)
                if sub_filter is not None:
                    where.append("LOWER(REPLACE(COALESCE(sub_category, ''), '-', '_')) = ?")
                    params.append(sub_filter)
                where_sql = " AND ".join(where)
                db_tools_total = int(
                    self._fetchone(f"SELECT COUNT(*) FROM tools WHERE {where_sql}", tuple(params))[0]
                )
                if offset_clamped < db_tools_total:
                    rows = self._fetchall(
                        f"""
                        SELECT tool_id, slug, name, category_slug, sub_category,
                               tool_type, short_desc, formula, iso_standard,
                               canonical_url
                        FROM tools
                        WHERE {where_sql}
                        ORDER BY search_tier ASC, tool_type ASC, tool_id ASC
                        LIMIT ? OFFSET ?
                        """,
                        (*params, limit_clamped, offset_clamped),
                    )
                    for r in rows:
                        c_slug = str(r["category_slug"])
                        db_page.append(
                            {
                                "tool_id": str(r["tool_id"]),
                                "execute_via": "execute_tool",
                                "result_type": str(r["tool_type"]),
                                "tool_type": str(r["tool_type"]),
                                "name": str(r["name"]),
                                "category_slug": c_slug,
                                "sub_category": r["sub_category"],
                                "short_desc": str(r["short_desc"]),
                                "formula": r["formula"],
                                "iso_standard": r["iso_standard"],
                                "canonical_url": str(r["canonical_url"]),
                                "is_active": active_set is None or c_slug in active_set,
                            }
                        )

            virtual_page: list[dict[str, Any]] = []
            virtual_total = 0
            if tool_type in (None, "converter") and sub_filter is None:
                rem = limit_clamped - len(db_page)
                v_offset = max(0, offset_clamped - db_tools_total)
                virtual_page, virtual_total = self.enumerate_virtual_pairs(
                    candidate_cats,
                    offset=v_offset,
                    limit=rem,
                    active_set=active_set,
                )

            combined = db_page + virtual_page
            grand_total = db_tools_total + virtual_total
            has_more = (offset_clamped + len(combined)) < grand_total
            return {
                "query": "",
                "search_mode": mode,
                "total": grand_total,
                "offset": offset_clamped,
                "limit": limit_clamped,
                "has_more": has_more,
                "next_offset": (offset_clamped + len(combined)) if has_more else None,
                "total_catalog_tools": total_catalog_tools,
                "pack_filter": pack_slug,
                "results": combined,
                "inactive_matches": inactive_matches,
            }

        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        inactive_matches = 0

        # 1. Direct "<from> to <to>" or "<from-slug>-to-<to-slug>" unit pair detection
        resolved_exact_pair = False
        if tool_type in (None, "converter") and sub_filter is None:
            pair_m = _PAIR_QUERY_RE.match(clean_query)
            if pair_m:
                from_tok, to_tok = pair_m.group(1), pair_m.group(2)
                pair_res = self.resolve_unit_pair(from_tok, to_tok, category_slug=cat_filter)
                if pair_res["ok"]:
                    resolved_exact_pair = True
                    for m in pair_res["matches"]:
                        c_slug = m["category_slug"]
                        if not _is_cat_in_pack(c_slug):
                            continue
                        is_active_cat = active_set is None or c_slug in active_set
                        if not _is_cat_visible(c_slug):
                            inactive_matches += 1
                            continue
                        u_from = m["from_unit"]
                        u_to = m["to_unit"]
                        pair_active = self.is_pair_active(c_slug, u_from["unit_key"], u_to["unit_key"])
                        pair_slug = f"{u_from['slug']}-to-{u_to['slug']}"
                        url = (
                            f"https://www.toolbox24.org/{pair_slug}"
                            if pair_active
                            else f"https://www.toolbox24.org/{c_slug}"
                        )
                        rid = f"pair:{c_slug}:{u_from['unit_key']}:{u_to['unit_key']}"
                        if rid not in seen_ids:
                            seen_ids.add(rid)
                            results.append(
                                {
                                    "tool_id": pair_slug,
                                    "execute_via": "convert_units",
                                    "result_type": "pair",
                                    "tool_type": "converter",
                                    "name": f"{u_from['name']} to {u_to['name']}",
                                    "category_slug": c_slug,
                                    "from_unit": u_from["symbol"] or u_from["unit_key"],
                                    "to_unit": u_to["symbol"] or u_to["unit_key"],
                                    "short_desc": f"Convert {u_from['name']} ({u_from['symbol']}) to {u_to['name']} ({u_to['symbol']}) in {m['category']['name']}",
                                    "canonical_url": url,
                                    "is_active": is_active_cat,
                                    "is_active_route": pair_active,
                                }
                            )
            elif "-to-" in clean_query.lower():
                comb = self.resolve_combinatorial_pair_slug(clean_query)
                if comb is not None:
                    c_slug = comb["category_slug"]
                    if (cat_filter is None or c_slug == cat_filter) and _is_cat_in_pack(c_slug):
                        is_active_cat = active_set is None or c_slug in active_set
                        if not _is_cat_visible(c_slug):
                            inactive_matches += 1
                        else:
                            resolved_exact_pair = True
                            u_from, u_to = comb["from_unit"], comb["to_unit"]
                            results.append(
                                {
                                    "tool_id": comb["tool_id"],
                                    "execute_via": "convert_units",
                                    "result_type": "pair",
                                    "tool_type": "converter",
                                    "name": f"{u_from['name']} to {u_to['name']}",
                                    "category_slug": c_slug,
                                    "from_unit": u_from["symbol"] or u_from["unit_key"],
                                    "to_unit": u_to["symbol"] or u_to["unit_key"],
                                    "short_desc": f"Convert {u_from['name']} ({u_from['symbol']}) to {u_to['name']} ({u_to['symbol']}) in {comb['category_name']}",
                                    "canonical_url": comb["canonical_url"],
                                    "is_active": is_active_cat,
                                    "is_active_route": comb["is_active_route"],
                                }
                            )

        if resolved_exact_pair and results:
            for item in results:
                item.setdefault("relevance_score", 1.0)
                item.setdefault("match_reason", "exact_pair")
            page = results[offset_clamped : offset_clamped + limit_clamped]
            has_more = (offset_clamped + len(page)) < len(results)
            return {
                "query": query,
                "search_mode": mode,
                "total": len(results),
                "offset": offset_clamped,
                "limit": limit_clamped,
                "has_more": has_more,
                "next_offset": (offset_clamped + len(page)) if has_more else None,
                "total_catalog_tools": total_catalog_tools,
                "pack_filter": pack_slug,
                "results": page,
                "inactive_matches": inactive_matches,
            }

        # Helper to store/merge scored candidates keeping the highest relevance per unique key
        scored_map: dict[str, dict[str, Any]] = {}
        tier_map: dict[str, int] = {}

        def _upsert_candidate(key: str, entry: dict[str, Any], *, tier: int = 2) -> None:
            score = float(entry.get("relevance_score", 0.0))
            prev = scored_map.get(key)
            if prev is None or score > float(prev.get("relevance_score", 0.0)):
                scored_map[key] = entry
                tier_map[key] = tier

        def _tool_row_to_entry(
            r: sqlite3.Row,
            *,
            is_active_cat: bool,
            score: float,
            reason: str,
        ) -> dict[str, Any]:
            return {
                "tool_id": str(r["tool_id"]),
                "execute_via": "execute_tool",
                "result_type": str(r["tool_type"]),
                "tool_type": str(r["tool_type"]),
                "name": str(r["name"]),
                "category_slug": str(r["category_slug"]),
                "sub_category": r["sub_category"],
                "short_desc": str(r["short_desc"]),
                "formula": r["formula"],
                "iso_standard": r["iso_standard"],
                "canonical_url": str(r["canonical_url"]),
                "is_active": is_active_cat,
                "relevance_score": round(min(1.0, max(0.0, score)), 4),
                "match_reason": reason,
            }

        def _passes_tool_filters(r: sqlite3.Row) -> tuple[bool, bool]:
            c_slug = str(r["category_slug"])
            if cat_filter is not None and c_slug != cat_filter:
                return False, False
            if tool_type is not None and str(r["tool_type"]) != tool_type:
                return False, False
            if sub_filter is not None:
                sub_val = str(r["sub_category"] or "").lower().replace("-", "_")
                if sub_val != sub_filter:
                    return False, False
            if not _is_cat_in_pack(c_slug):
                return False, False
            if not _is_cat_visible(c_slug):
                return False, True
            return True, False

        q_lower = clean_query.lower()
        q_slug = q_lower.replace("_", "-").replace(" ", "-")
        concept_tokens = _extract_concept_tokens(clean_query)
        concept_lower = [t.lower() for t in concept_tokens]

        # 2a. Exact tool_id / slug / bridge:<id> / exact name match
        if tool_type in (None, "calculator", "utility", "bridge"):
            exact_rows = self._fetchall(
                """
                SELECT tool_id, slug, name, category_slug, sub_category,
                       tool_type, short_desc, formula, iso_standard,
                       canonical_url, search_tier
                FROM tools
                WHERE LOWER(tool_id) IN (?, ?, ?)
                   OR LOWER(slug) IN (?, ?)
                   OR LOWER(name) = ?
                LIMIT 10
                """,
                (q_lower, q_slug, f"bridge:{q_lower.removeprefix('bridge:').replace('-', '_')}", q_lower, q_slug, q_lower),
            )
            for r in exact_rows:
                ok, was_inactive = _passes_tool_filters(r)
                if was_inactive:
                    inactive_matches += 1
                    continue
                if not ok:
                    continue
                tid = str(r["tool_id"])
                is_id_hit = q_lower in (tid.lower(), str(r["slug"]).lower(), tid.lower().removeprefix("bridge:"))
                _upsert_candidate(
                    tid,
                    _tool_row_to_entry(
                        r,
                        is_active_cat=(active_set is None or str(r["category_slug"]) in active_set),
                        score=1.0 if is_id_hit else 0.96,
                        reason="exact_id" if is_id_hit else "exact_name",
                    ),
                    tier=int(r["search_tier"] or 1),
                )

        # Exact converter:<slug> or exact category / unit symbol lookup in exact mode
        if tool_type in (None, "converter") and sub_filter is None:
            exact_cat = self.get_category(clean_query.removeprefix("converter:"))
            if exact_cat is not None and (tool_type != "converter" or exact_cat["kind"] == "converter"):
                c_slug = str(exact_cat["slug"])
                if (cat_filter is None or c_slug == cat_filter) and _is_cat_in_pack(c_slug):
                    if not _is_cat_visible(c_slug):
                        inactive_matches += 1
                    else:
                        _upsert_candidate(
                            f"converter:{c_slug}",
                            {
                                "tool_id": f"converter:{c_slug}",
                                "execute_via": "convert_units",
                                "result_type": "category",
                                "tool_type": "converter" if exact_cat["kind"] == "converter" else str(exact_cat["kind"]),
                                "name": str(exact_cat["name"]),
                                "category_slug": c_slug,
                                "discipline_group": str(exact_cat["discipline_group"]),
                                "coherent_si_unit": exact_cat["coherent_si_unit"],
                                "unit_count": int(exact_cat["unit_count"]),
                                "short_desc": exact_cat["description"] or f"{exact_cat['name']} unit converter ({exact_cat['unit_count']} units)",
                                "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                                "is_active": active_set is None or c_slug in active_set,
                                "relevance_score": 0.98,
                                "match_reason": "exact_category",
                            },
                            tier=1,
                        )

        and_expr, or_expr = _build_fts_queries(clean_query)
        fetch_cap = max(50, (offset_clamped + limit_clamped) * 4)

        has_and_hits = False
        deferred_tool_or: list[sqlite3.Row] = []

        # 2b. Search tools_fts (calculators, utilities, bridges) with weighted BM25
        if mode != "exact" and tool_type in (None, "calculator", "utility", "bridge") and and_expr:
            where_clauses = ["tools_fts MATCH ?"]
            extra_params: list[Any] = []
            if cat_filter is not None:
                where_clauses.append("t.category_slug = ?")
                extra_params.append(cat_filter)
            if tool_type is not None:
                where_clauses.append("t.tool_type = ?")
                extra_params.append(tool_type)
            if sub_filter is not None:
                where_clauses.append("LOWER(REPLACE(COALESCE(t.sub_category, ''), '-', '_')) = ?")
                extra_params.append(sub_filter)

            sql = f"""
                SELECT t.tool_id, t.slug, t.name, t.category_slug, t.sub_category,
                       t.tool_type, t.short_desc, t.formula, t.iso_standard,
                       t.canonical_url, t.requires_extra, t.requires_network, t.search_tier,
                       bm25(tools_fts, 8.0, 2.0, 1.0, 6.0, 2.5, 4.0) AS rank
                FROM tools_fts
                JOIN tools t ON t.tool_id = tools_fts.tool_id
                WHERE {' AND '.join(where_clauses)}
                ORDER BY rank ASC, t.search_tier ASC
                LIMIT ?
            """
            rows = self._safe_fts_fetchall(sql, and_expr, (*extra_params, fetch_cap))
            if rows:
                has_and_hits = True
            elif or_expr:
                deferred_tool_or = self._safe_fts_fetchall(sql, or_expr, (*extra_params, fetch_cap))

            for r in rows:
                ok, was_inactive = _passes_tool_filters(r)
                if was_inactive:
                    inactive_matches += 1
                    continue
                if not ok:
                    continue
                tid = str(r["tool_id"])
                score = _bm25_to_score(r["rank"], base=0.78)
                formula_str = str(r["formula"] or "").lower()
                name_str = str(r["name"] or "").lower()
                reason = "fts_and"
                if q_lower in name_str:
                    score = min(0.98, score + 0.08)
                if formula_str and any(tok in formula_str for tok in concept_lower if len(tok) >= 2):
                    score = min(0.97, score + 0.05)
                    reason = "formula_match"
                _upsert_candidate(
                    tid,
                    _tool_row_to_entry(
                        r,
                        is_active_cat=(active_set is None or str(r["category_slug"]) in active_set),
                        score=score,
                        reason=reason,
                    ),
                    tier=int(r["search_tier"] or 2),
                )

        # 2c. Semantic alias & formula-aware overlap (bridges + calculators)
        if mode in ("auto", "semantic") and tool_type in (None, "calculator", "utility", "bridge") and concept_lower:
            alias_targets: set[str] = set()
            for phrase, targets in _SEMANTIC_ALIASES.items():
                if phrase in q_lower or any(tok == phrase for tok in concept_lower):
                    alias_targets.update(targets)

            need_semantic_scan = mode == "semantic" or bool(alias_targets) or (len(concept_lower) >= 3 and len(scored_map) < 3)
            if need_semantic_scan:
                sem_where = []
                sem_params: list[Any] = []
                if cat_filter is not None:
                    sem_where.append("category_slug = ?")
                    sem_params.append(cat_filter)
                if tool_type is not None:
                    sem_where.append("tool_type = ?")
                    sem_params.append(tool_type)
                if sub_filter is not None:
                    sem_where.append("LOWER(REPLACE(COALESCE(sub_category, ''), '-', '_')) = ?")
                    sem_params.append(sub_filter)
                where_sql = f"WHERE {' AND '.join(sem_where)}" if sem_where else ""
                cand_rows = self._fetchall(
                    f"""
                    SELECT tool_id, slug, name, category_slug, sub_category,
                           tool_type, short_desc, formula, iso_standard,
                           canonical_url, search_tier, keywords
                    FROM tools
                    {where_sql}
                    """,
                    tuple(sem_params),
                )
                for r in cand_rows:
                    ok, was_inactive = _passes_tool_filters(r)
                    if was_inactive:
                        inactive_matches += 1
                        continue
                    if not ok:
                        continue
                    tid = str(r["tool_id"])
                    bare_tid = tid.removeprefix("bridge:")
                    haystack = " ".join(
                        [
                            tid.lower(),
                            str(r["name"] or "").lower(),
                            str(r["short_desc"] or "").lower(),
                            str(r["formula"] or "").lower(),
                            str(r["keywords"] or "").lower(),
                        ]
                    )
                    matched_toks = sum(1 for tok in concept_lower if tok in haystack)
                    is_alias_hit = tid in alias_targets or bare_tid in alias_targets
                    formula_hit = bool(r["formula"]) and any(
                        tok in str(r["formula"]).lower() for tok in concept_lower if len(tok) >= 2
                    )
                    if not is_alias_hit and matched_toks < min(2, len(concept_lower)) and not formula_hit:
                        continue
                    overlap_ratio = matched_toks / max(1, len(concept_lower))
                    sem_score = 0.45 + 0.35 * overlap_ratio
                    if is_alias_hit:
                        sem_score += 0.22
                    if str(r["tool_type"]) == "bridge" and matched_toks >= 2:
                        sem_score += 0.06
                    if formula_hit:
                        sem_score += 0.08
                    reason = "semantic_alias" if is_alias_hit else ("formula_match" if formula_hit else "semantic_overlap")
                    _upsert_candidate(
                        tid,
                        _tool_row_to_entry(
                            r,
                            is_active_cat=(active_set is None or str(r["category_slug"]) in active_set),
                            score=min(0.95, sem_score),
                            reason=reason,
                        ),
                        tier=int(r["search_tier"] or 2),
                    )

        # 3. Search categories_fts & units_fts for converters/units
        deferred_cat_or: list[sqlite3.Row] = []
        deferred_unit_or: list[sqlite3.Row] = []

        if mode != "exact" and tool_type in (None, "converter") and sub_filter is None and and_expr:
            cat_where = ["categories_fts MATCH ?"]
            cat_params: list[Any] = []
            if cat_filter is not None:
                cat_where.append("c.slug = ?")
                cat_params.append(cat_filter)
            if tool_type == "converter":
                cat_where.append("c.kind = 'converter'")

            cat_sql = f"""
                SELECT c.slug, c.name, c.discipline_group, c.kind, c.coherent_si_unit,
                       c.isq_dimension, c.governing_law, c.description, c.unit_count,
                       bm25(categories_fts, 6.0, 1.5, 5.0, 2.0, 4.0, 2.0) AS rank
                FROM categories_fts
                JOIN categories c ON c.slug = categories_fts.slug
                WHERE {' AND '.join(cat_where)}
                ORDER BY rank ASC
                LIMIT ?
            """
            cat_rows = self._safe_fts_fetchall(cat_sql, and_expr, (*cat_params, fetch_cap))
            if cat_rows:
                has_and_hits = True
            elif or_expr:
                deferred_cat_or = self._safe_fts_fetchall(cat_sql, or_expr, (*cat_params, fetch_cap))

            for r in cat_rows:
                c_slug = str(r["slug"])
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                score = _bm25_to_score(r["rank"], base=0.72)
                if q_lower == str(r["name"]).lower() or q_lower == c_slug:
                    score = min(0.97, score + 0.12)
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "category",
                        "tool_type": "converter" if r["kind"] == "converter" else str(r["kind"]),
                        "name": str(r["name"]),
                        "category_slug": c_slug,
                        "discipline_group": str(r["discipline_group"]),
                        "coherent_si_unit": r["coherent_si_unit"],
                        "unit_count": int(r["unit_count"]),
                        "short_desc": r["description"] or f"{r['name']} unit converter ({r['unit_count']} units)",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": round(score, 4),
                        "match_reason": "fts_and",
                    },
                    tier=2,
                )

            unit_where = ["units_fts MATCH ?"]
            unit_params: list[Any] = []
            if cat_filter is not None:
                unit_where.append("u.category_slug = ?")
                unit_params.append(cat_filter)

            unit_sql = f"""
                SELECT u.category_slug, u.unit_key, u.slug, u.name, u.symbol, u.conversion_type,
                       bm25(units_fts, 1.5, 4.0, 5.0, 6.0, 4.0) AS rank
                FROM units_fts
                JOIN units u ON u.category_slug = units_fts.category_slug
                            AND u.unit_key = units_fts.unit_key
                WHERE {' AND '.join(unit_where)}
                ORDER BY rank ASC
                LIMIT ?
            """
            unit_rows = self._safe_fts_fetchall(unit_sql, and_expr, (*unit_params, fetch_cap))
            if unit_rows:
                has_and_hits = True
            elif or_expr:
                deferred_unit_or = self._safe_fts_fetchall(unit_sql, or_expr, (*unit_params, fetch_cap))

            for r in unit_rows:
                c_slug = str(r["category_slug"])
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                score = _bm25_to_score(r["rank"], base=0.70)
                if q_lower in (str(r["symbol"]).lower(), str(r["name"]).lower(), str(r["unit_key"]).lower()):
                    score = min(0.95, score + 0.14)
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "unit",
                        "tool_type": "converter",
                        "name": f"{r['name']} ({r['symbol']})",
                        "category_slug": c_slug,
                        "unit_key": str(r["unit_key"]),
                        "symbol": str(r["symbol"]),
                        "short_desc": f"Unit {r['name']} [{r['symbol']}] in {c_slug}",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": round(score, 4),
                        "match_reason": "fts_and",
                    },
                    tier=2,
                )

        # 3b. Exact unit-token match within OR unit candidates (e.g. 'darcy weisbach pipe' -> Darcy unit)
        if mode in ("auto", "semantic") and tool_type in (None, "converter") and sub_filter is None and deferred_unit_or:
            concept_set = set(concept_lower)
            for r in deferred_unit_or:
                u_name_l = str(r["name"] or "").lower()
                u_key_l = str(r["unit_key"] or "").lower()
                if u_name_l not in concept_set and u_key_l not in concept_set:
                    continue
                c_slug = str(r["category_slug"])
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "unit",
                        "tool_type": "converter",
                        "name": f"{r['name']} ({r['symbol']})",
                        "category_slug": c_slug,
                        "unit_key": str(r["unit_key"]),
                        "symbol": str(r["symbol"]),
                        "short_desc": f"Unit {r['name']} [{r['symbol']}] in {c_slug}",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": round(_bm25_to_score(r["rank"], base=0.58), 4),
                        "match_reason": "unit_token",
                    },
                    tier=3,
                )

        # 3c. Gated OR fallback: only in keyword mode or when zero strong hits exist
        allow_or_fallback = (mode == "keyword") or (mode in ("auto", "semantic") and not has_and_hits and not scored_map)
        if allow_or_fallback and mode != "exact":
            for r in deferred_tool_or:
                ok, was_inactive = _passes_tool_filters(r)
                if was_inactive:
                    inactive_matches += 1
                    continue
                if not ok:
                    continue
                tid = str(r["tool_id"])
                _upsert_candidate(
                    tid,
                    _tool_row_to_entry(
                        r,
                        is_active_cat=(active_set is None or str(r["category_slug"]) in active_set),
                        score=_bm25_to_score(r["rank"], base=0.45),
                        reason="fts_or",
                    ),
                    tier=int(r["search_tier"] or 3),
                )
            for r in deferred_cat_or:
                c_slug = str(r["slug"])
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "category",
                        "tool_type": "converter" if r["kind"] == "converter" else str(r["kind"]),
                        "name": str(r["name"]),
                        "category_slug": c_slug,
                        "discipline_group": str(r["discipline_group"]),
                        "coherent_si_unit": r["coherent_si_unit"],
                        "unit_count": int(r["unit_count"]),
                        "short_desc": r["description"] or f"{r['name']} unit converter ({r['unit_count']} units)",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": round(_bm25_to_score(r["rank"], base=0.40), 4),
                        "match_reason": "fts_or",
                    },
                    tier=3,
                )
            for r in deferred_unit_or:
                c_slug = str(r["category_slug"])
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "unit",
                        "tool_type": "converter",
                        "name": f"{r['name']} ({r['symbol']})",
                        "category_slug": c_slug,
                        "unit_key": str(r["unit_key"]),
                        "symbol": str(r["symbol"]),
                        "short_desc": f"Unit {r['name']} [{r['symbol']}] in {c_slug}",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": round(_bm25_to_score(r["rank"], base=0.38), 4),
                        "match_reason": "fts_or",
                    },
                    tier=3,
                )

        # 3c. Fallback for non-alphanumeric symbol tokens (e.g., "°", "Ω", "€") or exact symbol match
        if tool_type in (None, "converter") and sub_filter is None and not scored_map and clean_query:
            for u in self.resolve_unit_token(clean_query, category_slug=cat_filter):
                c_slug = u["category_slug"]
                if not _is_cat_in_pack(c_slug):
                    continue
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                conv_tid = f"converter:{c_slug}"
                _upsert_candidate(
                    conv_tid,
                    {
                        "tool_id": conv_tid,
                        "execute_via": "convert_units",
                        "result_type": "unit",
                        "tool_type": "converter",
                        "name": f"{u['name']} ({u['symbol']})",
                        "category_slug": c_slug,
                        "unit_key": u["unit_key"],
                        "symbol": u["symbol"],
                        "short_desc": f"Unit {u['name']} [{u['symbol']}] in {c_slug}",
                        "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                        "is_active": is_active_cat,
                        "relevance_score": 0.9,
                        "match_reason": "unit_symbol",
                    },
                    tier=2,
                )

        # Rank merged results by (-relevance_score, tier, tool_id) and enforce min_score
        min_thresh = max(0.0, float(min_score))
        ordered_keys = sorted(
            (k for k, v in scored_map.items() if float(v.get("relevance_score", 0.0)) >= min_thresh),
            key=lambda k: (-float(scored_map[k].get("relevance_score", 0.0)), tier_map.get(k, 3), k),
        )
        results = [scored_map[k] for k in ordered_keys]

        total_found = len(results)
        page = results[offset_clamped : offset_clamped + limit_clamped]
        has_more = (offset_clamped + len(page)) < total_found
        return {
            "query": query,
            "search_mode": mode,
            "total": total_found,
            "offset": offset_clamped,
            "limit": limit_clamped,
            "has_more": has_more,
            "next_offset": (offset_clamped + len(page)) if has_more else None,
            "total_catalog_tools": total_catalog_tools,
            "pack_filter": pack_slug,
            "results": page,
            "inactive_matches": inactive_matches,
        }

    def get_tool_record(self, tool_id: str) -> dict[str, Any] | None:
        """Return a tool record by exact ``tool_id`` or ``slug``."""
        clean = tool_id.strip()
        if not clean:
            return None
        row = self._fetchone(
            "SELECT * FROM tools WHERE tool_id = ? OR slug = ? LIMIT 1",
            (clean, clean),
        )
        return _row_to_tool(row) if row is not None else None

    def get_bridge_config(self, bridge_or_cat_id: str) -> dict[str, Any] | None:
        """Resolve an engineering bridge configuration by bridge_id or category_slug."""
        raw = bridge_or_cat_id.strip()
        if not raw:
            return None

        clean = raw.removeprefix("bridge:")
        norm_under = clean.lower().replace("-", "_")
        norm_hyphen = clean.lower().replace("_", "-")

        row = self._fetchone(
            """
            SELECT bridge_id, category_slug, config_json
            FROM bridges
            WHERE bridge_id IN (?, ?, ?) OR category_slug IN (?, ?, ?)
            LIMIT 1
            """,
            (clean, norm_under, norm_hyphen, clean, norm_under, norm_hyphen),
        )
        if row is None:
            cat = self.get_category(clean)
            if cat is not None and cat.get("bridge_id"):
                row = self._fetchone(
                    "SELECT bridge_id, category_slug, config_json FROM bridges WHERE bridge_id = ? LIMIT 1",
                    (cat["bridge_id"],),
                )
        if row is None:
            return None

        cfg = json.loads(row["config_json"])
        if isinstance(cfg, dict):
            cfg.setdefault("bridge_id", str(row["bridge_id"]))
            cfg.setdefault("category_slug", str(row["category_slug"]))
            return cfg
        return None

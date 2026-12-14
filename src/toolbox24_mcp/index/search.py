"""Read-only SQLite FTS5 catalog index for units, categories, tools, and bridges."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from typing_extensions import Self

_PAIR_QUERY_RE = re.compile(r"^\s*(.+?)\s+(?:to|->|into|in)\s+(.+?)\s*$", re.IGNORECASE)
_FTS_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _build_fts_queries(raw_query: str) -> tuple[str, str]:
    """Sanitize a free-text query into safe FTS5 (AND, OR) MATCH expressions."""
    tokens = _FTS_TOKEN_RE.findall(raw_query)
    if not tokens:
        return "", ""

    parts: list[str] = []
    for tok in tokens:
        escaped = tok.replace('"', '""')
        if len(escaped) >= 2:
            parts.append(f'"{escaped}"*')
        else:
            parts.append(f'"{escaped}"')

    and_expr = " ".join(parts)
    or_expr = " OR ".join(parts) if len(parts) > 1 else ""
    return and_expr, or_expr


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
            self._conn = sqlite3.connect(uri, uri=True)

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

        Case-sensitive symbol/alias matches are checked before case-insensitive matches
        to preserve SI prefix distinctions (e.g. ``mJ`` vs ``MJ``).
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

        seen: set[tuple[str, str]] = set()
        results: list[dict[str, Any]] = []

        def _collect(rows: list[sqlite3.Row]) -> None:
            for r in rows:
                pair = (str(r["category_slug"]), str(r["unit_key"]))
                if pair not in seen:
                    seen.add(pair)
                    results.append(_row_to_unit(r))

        # 1. Exact case-sensitive matches (preserves SI prefixes like mJ vs MJ)
        if cat_filter is not None:
            _collect(
                self._fetchall(
                    """
                    SELECT u.*
                    FROM unit_aliases a
                    JOIN units u ON u.category_slug = a.category_slug AND u.unit_key = a.unit_key
                    WHERE a.is_case_sensitive = 1 AND a.alias = ? AND a.category_slug = ?
                    ORDER BY u.rowid
                    """,
                    (raw, cat_filter),
                )
            )
            _collect(
                self._fetchall(
                    "SELECT * FROM units WHERE category_slug = ? AND symbol = ? ORDER BY rowid",
                    (cat_filter, raw),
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
                    (raw,),
                )
            )
            _collect(
                self._fetchall(
                    "SELECT * FROM units WHERE symbol = ? ORDER BY category_slug, rowid",
                    (raw,),
                )
            )

        if results:
            return results

        # 2. Case-insensitive matches across keys, slugs, aliases, names, and symbols
        low = raw.lower()
        low_under = low.replace("-", "_").replace(" ", "_")
        low_hyphen = low.replace("_", "-").replace(" ", "-")
        variants = tuple(dict.fromkeys([low, low_under, low_hyphen]))
        placeholders = ",".join("?" for _ in variants)

        if cat_filter is not None:
            _collect(
                self._fetchall(
                    f"""
                    SELECT * FROM units
                    WHERE category_slug = ?
                      AND (LOWER(unit_key) IN ({placeholders}) OR LOWER(slug) IN ({placeholders}))
                    ORDER BY rowid
                    """,
                    (cat_filter, *variants, *variants),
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
                    (cat_filter, *variants),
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
                    (cat_filter, *variants, *variants),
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
        if category_slug is not None:
            cat = self.get_category(category_slug)
            if cat is None:
                return {
                    "ok": False,
                    "matches": [],
                    "from_categories": [],
                    "to_categories": [],
                    "error": f"Unknown category {category_slug!r}.",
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
                    "error": f"Unit {from_token!r} is not in category {cat_slug!r}.",
                }
            if not to_matches:
                return {
                    "ok": False,
                    "matches": [],
                    "from_categories": [cat_slug],
                    "to_categories": [],
                    "error": f"Unit {to_token!r} is not in category {cat_slug!r}.",
                }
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
                "error": f"Unknown source unit {from_token!r}.",
            }
        if not to_by_cat:
            return {
                "ok": False,
                "matches": [],
                "from_categories": from_cats,
                "to_categories": [],
                "error": f"Unknown target unit {to_token!r}.",
            }

        common = sorted(set(from_by_cat) & set(to_by_cat))
        if not common:
            return {
                "ok": False,
                "matches": [],
                "from_categories": from_cats,
                "to_categories": to_cats,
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
        query: str,
        active_categories: set[str] | frozenset[str] | None = None,
        category: str | None = None,
        tool_type: str | None = None,
        limit: int = 8,
        include_inactive: bool = False,
    ) -> dict[str, Any]:
        """Search tools, engineering bridges, categories, and unit conversions via FTS5."""
        limit_clamped = max(1, min(int(limit), 50))
        active_set = frozenset(active_categories) if active_categories is not None else None

        cat_filter: str | None = None
        if category is not None:
            cat = self.get_category(category)
            if cat is None:
                return {
                    "query": query,
                    "total": 0,
                    "results": [],
                    "inactive_matches": 0,
                }
            cat_filter = cat["slug"]

        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        inactive_matches = 0

        def _is_cat_visible(cat_slug: str) -> bool:
            return include_inactive or active_set is None or cat_slug in active_set

        # 1. Direct "<from> to <to>" unit pair detection
        if tool_type in (None, "converter"):
            pair_m = _PAIR_QUERY_RE.match(query)
            if pair_m:
                from_tok, to_tok = pair_m.group(1), pair_m.group(2)
                pair_res = self.resolve_unit_pair(from_tok, to_tok, category_slug=cat_filter)
                if pair_res["ok"]:
                    for m in pair_res["matches"]:
                        c_slug = m["category_slug"]
                        is_active_cat = active_set is None or c_slug in active_set
                        if not _is_cat_visible(c_slug):
                            inactive_matches += 1
                            continue
                        u_from = m["from_unit"]
                        u_to = m["to_unit"]
                        pair_active = self.is_pair_active(c_slug, u_from["unit_key"], u_to["unit_key"])
                        url = (
                            f"https://www.toolbox24.org/{u_from['slug']}-to-{u_to['slug']}"
                            if pair_active
                            else f"https://www.toolbox24.org/{c_slug}"
                        )
                        rid = f"pair:{c_slug}:{u_from['unit_key']}:{u_to['unit_key']}"
                        if rid not in seen_ids:
                            seen_ids.add(rid)
                            results.append(
                                {
                                    "tool_id": "convert_units",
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

        and_expr, or_expr = _build_fts_queries(query)

        # 2. Search tools_fts (calculators, utilities, bridges)
        if tool_type in (None, "calculator", "utility", "bridge") and and_expr:
            where_clauses = ["tools_fts MATCH ?"]
            extra_params: list[Any] = []
            if cat_filter is not None:
                where_clauses.append("t.category_slug = ?")
                extra_params.append(cat_filter)
            if tool_type is not None:
                where_clauses.append("t.tool_type = ?")
                extra_params.append(tool_type)

            sql = f"""
                SELECT t.tool_id, t.slug, t.name, t.category_slug, t.sub_category,
                       t.tool_type, t.short_desc, t.formula, t.iso_standard,
                       t.canonical_url, t.requires_extra, t.requires_network, t.search_tier,
                       bm25(tools_fts) AS rank
                FROM tools_fts
                JOIN tools t ON t.tool_id = tools_fts.tool_id
                WHERE {' AND '.join(where_clauses)}
                ORDER BY t.search_tier ASC, rank ASC
                LIMIT ?
            """
            rows = self._safe_fts_fetchall(sql, and_expr, (*extra_params, limit_clamped * 4))
            if not rows and or_expr:
                rows = self._safe_fts_fetchall(sql, or_expr, (*extra_params, limit_clamped * 4))

            for r in rows:
                c_slug = str(r["category_slug"])
                is_active_cat = active_set is None or c_slug in active_set
                if not _is_cat_visible(c_slug):
                    inactive_matches += 1
                    continue
                tid = str(r["tool_id"])
                if tid in seen_ids:
                    continue
                seen_ids.add(tid)
                results.append(
                    {
                        "tool_id": tid,
                        "result_type": str(r["tool_type"]),
                        "tool_type": str(r["tool_type"]),
                        "name": str(r["name"]),
                        "category_slug": c_slug,
                        "short_desc": str(r["short_desc"]),
                        "formula": r["formula"],
                        "iso_standard": r["iso_standard"],
                        "canonical_url": str(r["canonical_url"]),
                        "is_active": is_active_cat,
                    }
                )

        # 3. Search categories_fts & units_fts for converters/units
        if tool_type in (None, "converter"):
            if and_expr:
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
                           bm25(categories_fts) AS rank
                    FROM categories_fts
                    JOIN categories c ON c.slug = categories_fts.slug
                    WHERE {' AND '.join(cat_where)}
                    ORDER BY rank ASC
                    LIMIT ?
                """
                cat_rows = self._safe_fts_fetchall(cat_sql, and_expr, (*cat_params, limit_clamped * 3))
                if not cat_rows and or_expr:
                    cat_rows = self._safe_fts_fetchall(cat_sql, or_expr, (*cat_params, limit_clamped * 3))

                for r in cat_rows:
                    c_slug = str(r["slug"])
                    is_active_cat = active_set is None or c_slug in active_set
                    if not _is_cat_visible(c_slug):
                        inactive_matches += 1
                        continue
                    rid = f"cat:{c_slug}"
                    if rid in seen_ids:
                        continue
                    seen_ids.add(rid)
                    results.append(
                        {
                            "tool_id": f"converter:{c_slug}",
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
                        }
                    )

                unit_where = ["units_fts MATCH ?"]
                unit_params: list[Any] = []
                if cat_filter is not None:
                    unit_where.append("u.category_slug = ?")
                    unit_params.append(cat_filter)

                unit_sql = f"""
                    SELECT u.category_slug, u.unit_key, u.slug, u.name, u.symbol, u.conversion_type,
                           bm25(units_fts) AS rank
                    FROM units_fts
                    JOIN units u ON u.category_slug = units_fts.category_slug
                                AND u.unit_key = units_fts.unit_key
                    WHERE {' AND '.join(unit_where)}
                    ORDER BY rank ASC
                    LIMIT ?
                """
                unit_rows = self._safe_fts_fetchall(unit_sql, and_expr, (*unit_params, limit_clamped * 3))
                if not unit_rows and or_expr:
                    unit_rows = self._safe_fts_fetchall(unit_sql, or_expr, (*unit_params, limit_clamped * 3))

                for r in unit_rows:
                    c_slug = str(r["category_slug"])
                    is_active_cat = active_set is None or c_slug in active_set
                    if not _is_cat_visible(c_slug):
                        inactive_matches += 1
                        continue
                    u_key = str(r["unit_key"])
                    rid = f"unit:{c_slug}:{u_key}"
                    if rid in seen_ids:
                        continue
                    seen_ids.add(rid)
                    results.append(
                        {
                            "tool_id": f"converter:{c_slug}",
                            "result_type": "unit",
                            "tool_type": "converter",
                            "name": f"{r['name']} ({r['symbol']})",
                            "category_slug": c_slug,
                            "unit_key": u_key,
                            "symbol": str(r["symbol"]),
                            "short_desc": f"Unit {r['name']} [{r['symbol']}] in {c_slug}",
                            "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                            "is_active": is_active_cat,
                        }
                    )

            # Fallback for non-alphanumeric symbol tokens (e.g., "°", "Ω", "€") when FTS yields nothing
            if not results and query.strip():
                for u in self.resolve_unit_token(query, category_slug=cat_filter):
                    c_slug = u["category_slug"]
                    is_active_cat = active_set is None or c_slug in active_set
                    if not _is_cat_visible(c_slug):
                        inactive_matches += 1
                        continue
                    rid = f"unit:{c_slug}:{u['unit_key']}"
                    if rid in seen_ids:
                        continue
                    seen_ids.add(rid)
                    results.append(
                        {
                            "tool_id": f"converter:{c_slug}",
                            "result_type": "unit",
                            "tool_type": "converter",
                            "name": f"{u['name']} ({u['symbol']})",
                            "category_slug": c_slug,
                            "unit_key": u["unit_key"],
                            "symbol": u["symbol"],
                            "short_desc": f"Unit {u['name']} [{u['symbol']}] in {c_slug}",
                            "canonical_url": f"https://www.toolbox24.org/{c_slug}",
                            "is_active": is_active_cat,
                        }
                    )

        final_results = results[:limit_clamped]
        return {
            "query": query,
            "total": len(final_results),
            "results": final_results,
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

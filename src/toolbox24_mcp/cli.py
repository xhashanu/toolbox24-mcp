"""CLI entrypoint for toolbox24-mcp (serve, setup, enable, disable, status)."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from collections.abc import Sequence

from toolbox24_mcp import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="toolbox24-mcp",
        description="ToolBox24 MCP Server (stdio / Streamable HTTP) and category manager.",
    )
    parser.add_argument("--version", action="version", version=f"toolbox24-mcp {__version__}")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--categories", type=str, default=None, help="Comma-separated active category slugs or packs.")
    parser.add_argument("--all-categories", action="store_true", help="Enable all 93 categories for this session.")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--disable-network-checkers", action="store_true")

    sub = parser.add_subparsers(dest="command")
    p_setup = sub.add_parser("setup", help="Run interactive MCP client scanner & category setup wizard.")
    p_setup.add_argument("--non-interactive", action="store_true")

    p_en = sub.add_parser("enable", help="Enable one or more categories or packs in config.json.")
    p_en.add_argument("items", nargs="+")

    p_dis = sub.add_parser("disable", help="Disable one or more categories in config.json.")
    p_dis.add_argument("items", nargs="+")

    sub.add_parser("status", help="Show active categories, config path, and exact tools/list token count.")
    return parser


def _cmd_toggle(action: str, items: list[str]) -> int:
    from toolbox24_mcp.config import PACKS, resolve_config, save_global_config
    from toolbox24_mcp.index.search import CatalogIndex

    with CatalogIndex(mode="stdio") as idx:
        all_cats = idx.get_all_categories()
        known = frozenset(str(c["slug"]) for c in all_cats)

    cfg = resolve_config(all_known_categories=known)
    current = set(cfg.active_categories)
    targets: set[str] = set()
    for raw in items:
        for part in raw.split(","):
            tok = part.strip().lower()
            if not tok:
                continue
            if tok in ("all", "*"):
                targets.update(known)
            elif tok.replace("-", "_") in PACKS:
                targets.update(p for p in PACKS[tok.replace("-", "_")] if p in known)
            else:
                slug = tok.replace("_", "-")
                if slug not in known:
                    print(f"Unknown category or pack: {part!r}", file=sys.stderr)
                    return 2
                targets.add(slug)

    updated = (current | targets) if action == "enable" else (current - targets)
    path = save_global_config(sorted(updated))
    print(f"Updated {path}: {len(updated)}/{len(known)} active categories.")
    return 0


def _cmd_status() -> int:
    from mcp.types import ListToolsResult

    from toolbox24_mcp.config import resolve_config
    from toolbox24_mcp.index.search import CatalogIndex
    from toolbox24_mcp.server import create_server

    with CatalogIndex(mode="stdio") as idx:
        all_cats = idx.get_all_categories()
        known = frozenset(str(c["slug"]) for c in all_cats)
        integrity = idx.get_catalog_integrity()
        cfg = resolve_config(all_known_categories=known)
        srv = create_server(transport_mode="stdio", index=idx)
        tools = asyncio.run(srv.list_tools())
        payload = json.dumps(
            ListToolsResult(tools=tools).model_dump(by_alias=True, exclude_none=True),
            separators=(",", ":"),
        )
        tokens = math.ceil(len(payload) / 3.8)

    print(f"ToolBox24 MCP v{__version__}")
    print(f"Catalog schema:    {integrity.get('schema_version')} (sha256: {integrity.get('catalog_sha256', '')[:16]}...)")
    print(f"Catalog tools:     {integrity.get('total_catalog_tools')} ({integrity.get('total_active_pairs')} routes + {integrity.get('total_bridges')} bridges + {integrity.get('total_tools')} tools)")
    print(f"Config source:     {cfg.source}")
    print(f"Active categories: {len(cfg.active_categories)} / {len(known)}")
    print(f"tools/list size:   {len(payload)} chars (~{tokens} / 8,000 tokens)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "setup":
        from toolbox24_mcp.setup_wizard import run_setup_wizard

        res = run_setup_wizard(non_interactive=bool(args.non_interactive))
        print(f"Saved config to {res['config_path']} ({len(res['active_categories'])} categories, ~{res['estimated_tokens']} tokens).")
        return 0
    if args.command == "enable":
        return _cmd_toggle("enable", list(args.items))
    if args.command == "disable":
        return _cmd_toggle("disable", list(args.items))
    if args.command == "status":
        return _cmd_status()

    cli_cats = [c.strip() for c in args.categories.split(",") if c.strip()] if args.categories else None
    if args.transport == "http":
        from toolbox24_mcp.transports.http import run_http_server

        run_http_server(
            host=args.host,
            port=args.port,
            cli_categories=cli_cats,
            all_categories=bool(args.all_categories),
            disable_network_checkers=bool(args.disable_network_checkers),
        )
        return 0

    from toolbox24_mcp.transports.stdio import run_stdio_server

    run_stdio_server(
        cli_categories=cli_cats,
        all_categories=bool(args.all_categories),
        disable_network_checkers=bool(args.disable_network_checkers),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

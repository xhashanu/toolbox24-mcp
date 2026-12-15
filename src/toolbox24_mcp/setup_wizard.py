"""Privacy-safe 9-client MCP scanner, pack recommender, and pure-Python setup wizard."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from toolbox24_mcp.config import (
    GROUP_ORDER,
    GROUP_SHORT_LABELS,
    PACKS,
    format_active_scope_hint,
    save_global_config,
)
from toolbox24_mcp.index.search import CatalogIndex

PACK_LABELS: dict[str, str] = {
    "developer_infra": "Developer & Infra",
    "design_media": "Design & Media",
    "finance_commerce": "Finance & Commerce",
    "engineering_physics": "Engineering & Physics",
    "logistics_travel": "Logistics & Travel",
    "lab_scientific": "Lab & Scientific",
    "everyday_starter": "Everyday Starter",
}

PACK_SIGNALS: dict[str, tuple[str, ...]] = {
    "developer_infra": (
        "github", "gitlab", "postgres", "mysql", "sqlite", "redis", "docker",
        "kubernetes", "cloudflare", "aws", "supabase", "vercel", "filesystem", "playwright",
    ),
    "design_media": ("figma", "storybook", "framer", "canva", "cloudinary", "blender", "ffmpeg"),
    "finance_commerce": (
        "stripe", "shopify", "plaid", "quickbooks", "xero", "yahoo-finance",
        "polygon", "sheets", "excel", "hubspot", "salesforce",
    ),
    "engineering_physics": (
        "kicad", "freecad", "matlab", "wolfram", "home-assistant", "mqtt",
        "arduino", "ros", "jupyter", "scada", "plc",
    ),
    "logistics_travel": ("google-maps", "mapbox", "weather", "uber", "airbnb", "shippo"),
    "lab_scientific": ("arxiv", "pubmed", "chembl", "biopython", "zotero"),
}


@dataclass(frozen=True)
class ClientSpec:
    name: str
    path: Path
    root_key: str
    fmt: str = "json"  # "json" | "toml"


def _default_client_specs(home: Path | None = None, cwd: Path | None = None) -> list[ClientSpec]:
    h = home or Path.home()
    c = cwd or Path.cwd()
    appdata = Path(os.environ.get("APPDATA", str(h / "AppData" / "Roaming")))
    is_win = sys.platform == "win32"
    is_mac = sys.platform == "darwin"

    specs: list[ClientSpec] = []
    if is_win:
        specs.append(ClientSpec("Claude Desktop", appdata / "Claude" / "claude_desktop_config.json", "mcpServers"))
        specs.append(ClientSpec("Windsurf / Devin", appdata / "devin" / "mcp_config.json", "mcpServers"))
        specs.append(ClientSpec("Cline (VS Code)", appdata / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev" / "settings" / "cline_mcp_settings.json", "mcpServers"))
    elif is_mac:
        specs.append(ClientSpec("Claude Desktop", h / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json", "mcpServers"))
        specs.append(ClientSpec("Windsurf / Devin", h / ".config" / "devin" / "mcp_config.json", "mcpServers"))
        specs.append(ClientSpec("Cline (VS Code)", h / "Library" / "Application Support" / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev" / "settings" / "cline_mcp_settings.json", "mcpServers"))
    else:
        specs.append(ClientSpec("Claude Desktop", h / ".config" / "Claude" / "claude_desktop_config.json", "mcpServers"))
        specs.append(ClientSpec("Windsurf / Devin", h / ".config" / "devin" / "mcp_config.json", "mcpServers"))
        specs.append(ClientSpec("Cline (VS Code)", h / ".config" / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev" / "settings" / "cline_mcp_settings.json", "mcpServers"))

    specs.extend([
        ClientSpec("Cursor", h / ".cursor" / "mcp.json", "mcpServers"),
        ClientSpec("Cursor (Project)", c / ".cursor" / "mcp.json", "mcpServers"),
        ClientSpec("Claude Code", h / ".claude.json", "mcpServers"),
        ClientSpec("Claude Code (Project)", c / ".mcp.json", "mcpServers"),
        ClientSpec("VS Code / Copilot", h / ".copilot" / "mcp-config.json", "mcpServers"),
        ClientSpec("VS Code (Legacy)", c / ".vscode" / "mcp.json", "servers"),
        ClientSpec("Gemini CLI", h / ".gemini" / "settings.json", "mcpServers"),
        ClientSpec("Gemini CLI (Project)", c / ".gemini" / "settings.json", "mcpServers"),
        ClientSpec("OpenAI Codex", h / ".codex" / "config.toml", "mcp_servers", fmt="toml"),
        ClientSpec("Zed", h / ".config" / "zed" / "settings.json", "context_servers"),
    ])
    return specs


def _parse_toml_mcp_servers(raw: str) -> dict[str, dict[str, Any]]:
    """Parse [mcp_servers.<name>] from TOML using tomllib (Py3.11+) or stdlib regex fallback (Py3.10)."""
    try:
        import tomllib  # type: ignore[import-not-found]

        data = tomllib.loads(raw)
        servers = data.get("mcp_servers", {})
        return servers if isinstance(servers, dict) else {}
    except ImportError:
        pass

    servers: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^\[mcp_servers\.([A-Za-z0-9_\"'-]+)\]$", s)
        if m:
            current = m.group(1).strip("\"'")
            servers[current] = {}
            continue
        if s.startswith("["):
            current = None
            continue
        if current and "=" in s:
            k, v = s.split("=", 1)
            key = k.strip()
            if key in ("command", "url", "args"):
                servers[current][key] = v.strip().strip("\"'")
    return servers


def _safe_extract_server_signals(name: str, entry: Any) -> list[str]:
    """Privacy-strict extraction: ONLY server name, command, non-flag package args, and URL hostname.
    NEVER reads or inspects env, headers, tokens, or secrets.
    """
    tokens: list[str] = [name.strip().lower()]
    if not isinstance(entry, dict):
        return tokens
    cmd = entry.get("command")
    if isinstance(cmd, str) and cmd.strip():
        tokens.append(Path(cmd.strip()).name.lower())
    args = entry.get("args")
    if isinstance(args, list):
        for a in args:
            if not isinstance(a, str):
                continue
            s = a.strip()
            if not s or s.startswith("-") or "=" in s:
                continue
            tokens.append(s.lower())
    url = entry.get("url")
    if isinstance(url, str) and url.strip():
        host = urllib.parse.urlparse(url.strip()).hostname
        if host:
            tokens.append(host.lower())
    return tokens


def detect_installed_mcps(
    specs: list[ClientSpec] | None = None,
    *,
    home: Path | None = None,
    cwd: Path | None = None,
) -> tuple[list[ClientSpec], dict[str, list[str]]]:
    """Read-only scan of installed MCP clients. Never reads env, headers, or secrets."""
    targets = specs if specs is not None else _default_client_specs(home=home, cwd=cwd)
    detected_clients: list[ClientSpec] = []
    detected_mcps: dict[str, list[str]] = {}

    for spec in targets:
        if not spec.path.is_file():
            continue
        try:
            raw = spec.path.read_text(encoding="utf-8")
            if spec.fmt == "toml":
                servers = _parse_toml_mcp_servers(raw)
            else:
                doc = json.loads(raw)
                servers = doc.get(spec.root_key, {}) if isinstance(doc, dict) else {}
        except (OSError, ValueError):
            continue

        detected_clients.append(spec)
        if not isinstance(servers, dict):
            continue
        for srv_name, srv_cfg in servers.items():
            if not isinstance(srv_name, str) or srv_name.lower() == "toolbox24":
                continue
            detected_mcps[srv_name] = _safe_extract_server_signals(srv_name, srv_cfg)

    return detected_clients, detected_mcps


def recommend_packs(detected_mcps: dict[str, list[str]]) -> list[tuple[str, list[str]]]:
    """Map detected MCP signals deterministically to ToolBox24 domain packs."""
    matched: list[tuple[str, list[str]]] = []
    for pack_id, keywords in PACK_SIGNALS.items():
        triggers: list[str] = []
        for srv_name, signals in detected_mcps.items():
            blob = " ".join(signals)
            if any(kw in blob for kw in keywords):
                triggers.append(srv_name)
        if triggers:
            matched.append((pack_id, sorted(set(triggers))))
    if not matched:
        return [("everyday_starter", [])]
    return matched


def register_client_config(spec: ClientSpec, *, use_npx: bool = False) -> Path:
    """Write toolbox24 MCP entry into a client config after saving a timestamped .bak backup."""
    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = spec.path.with_name(f"{spec.path.name}.{ts}.bak")
    if spec.path.exists():
        shutil.copy2(spec.path, backup)
    else:
        spec.path.parent.mkdir(parents=True, exist_ok=True)

    entry = (
        {"command": "npx", "args": ["-y", "@toolbox24/mcp"]}
        if use_npx
        else {"command": "uvx", "args": ["toolbox24-mcp"]}
    )

    if spec.fmt == "toml":
        existing = spec.path.read_text(encoding="utf-8") if spec.path.exists() else ""
        if "[mcp_servers.toolbox24]" not in existing:
            args_toml = ", ".join(f'"{a}"' for a in entry["args"])
            block = f'\n[mcp_servers.toolbox24]\ncommand = "{entry["command"]}"\nargs = [{args_toml}]\n'
            spec.path.write_text(existing.rstrip() + "\n" + block, encoding="utf-8")
        return backup

    doc: dict[str, Any] = {}
    if spec.path.exists():
        try:
            parsed = json.loads(spec.path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                doc = parsed
        except (OSError, ValueError):
            doc = {}
    root = doc.setdefault(spec.root_key, {})
    if isinstance(root, dict):
        root["toolbox24"] = entry
    spec.path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return backup


def estimate_prompt_tokens(active_categories: set[str], all_cats_meta: list[dict[str, Any]]) -> int:
    """Fast deterministic estimate of full 7-tool strict-schema tools/list prompt overhead."""
    hint = format_active_scope_hint(active_categories, all_cats_meta)
    # Base 7-tool strict outputSchema JSON payload (~27,710 chars) + 2x scope hint (convert_units + search_tools)
    approx_chars = 27710 + 2 * len(hint)
    return int((approx_chars + 3.79) // 3.8)


def run_setup_wizard(*, non_interactive: bool = False) -> dict[str, Any]:
    """Run the zero-dependency interactive ToolBox24 MCP setup wizard."""
    print(
        "Privacy notice: Scanning local AI client configs read-only for MCP server names/packages only "
        "(env, headers, and secrets are never read).",
        file=sys.stderr,
    )
    detected_clients, detected_mcps = detect_installed_mcps()
    recs = recommend_packs(detected_mcps)
    rec_map = dict(recs)

    with CatalogIndex(mode="stdio") as idx:
        all_cats_meta = idx.get_all_categories()
        known_slugs = {str(c["slug"]) for c in all_cats_meta}
        total_pairs = sum(int(c.get("active_pair_count", 0)) for c in all_cats_meta)

    selected_packs: set[str] = {p for p, _ in recs}
    selected_cats: set[str] = set()
    for p in selected_packs:
        selected_cats.update(s for s in PACKS.get(p, ()) if s in known_slugs)

    if not non_interactive and sys.stdin.isatty():
        print(f"\nToolBox24 MCP Setup ({total_pairs:,}+ active routes • {len(all_cats_meta)} categories)")
        print("─" * 62)
        client_names = ", ".join(sorted({c.name for c in detected_clients})) or "None"
        mcp_names = ", ".join(sorted(detected_mcps.keys())) or "None"
        print(f"Detected clients: {client_names}")
        print(f"Detected MCPs:    {mcp_names}\n")

        pack_keys = [
            "developer_infra", "design_media", "finance_commerce",
            "engineering_physics", "logistics_travel", "lab_scientific",
        ]
        while True:
            for i, pk in enumerate(pack_keys, 1):
                mark = "x" if pk in selected_packs else " "
                reason = f"  <- matched: {', '.join(rec_map[pk])}" if pk in rec_map else ""
                print(f"  {i}. [{mark}] {PACK_LABELS[pk]} ({len(PACKS[pk])} categories){reason}")
            est = estimate_prompt_tokens(selected_cats, all_cats_meta)
            print(f"\nSelected: {len(selected_cats)} categories | Est. prompt overhead: ~{est} / 1,500 tokens [OK]")
            ans = input("Toggle pack [1-6], [a] All 93, [g] Browse groups, or [Enter] Confirm: ").strip().lower()
            if ans == "":
                break
            if ans == "a":
                selected_cats = set(known_slugs)
                selected_packs = set(pack_keys)
            elif ans == "g":
                for gi, gk in enumerate(GROUP_ORDER, 1):
                    g_slugs = [str(c["slug"]) for c in all_cats_meta if c["discipline_group"] == gk]
                    active_in_g = sum(1 for s in g_slugs if s in selected_cats)
                    print(f"  {gi}. {GROUP_SHORT_LABELS[gk]} ({active_in_g}/{len(g_slugs)} active)")
                raw_g = input("Toggle group # (or Enter to return): ").strip()
                if raw_g.isdigit() and 1 <= int(raw_g) <= len(GROUP_ORDER):
                    gk = GROUP_ORDER[int(raw_g) - 1]
                    g_slugs = {str(c["slug"]) for c in all_cats_meta if c["discipline_group"] == gk}
                    if g_slugs.issubset(selected_cats):
                        selected_cats -= g_slugs
                    else:
                        selected_cats |= g_slugs
            elif ans.isdigit() and 1 <= int(ans) <= len(pack_keys):
                pk = pack_keys[int(ans) - 1]
                if pk in selected_packs:
                    selected_packs.remove(pk)
                else:
                    selected_packs.add(pk)
                selected_cats = set()
                for p in selected_packs:
                    selected_cats.update(s for s in PACKS.get(p, ()) if s in known_slugs)

        if detected_clients:
            reg_ans = input(f"\nRegister toolbox24 into {len(detected_clients)} detected client(s)? [y/N]: ").strip().lower()
            if reg_ans == "y":
                for spec in detected_clients:
                    bak = register_client_config(spec)
                    print(f"  Registered {spec.name} ({spec.path}) [backup: {bak.name}]")

    cfg_path = save_global_config(
        sorted(selected_cats),
        detected_mcps=sorted(detected_mcps.keys()),
    )
    est_tokens = estimate_prompt_tokens(selected_cats, all_cats_meta)
    return {
        "config_path": str(cfg_path),
        "active_categories": sorted(selected_cats),
        "detected_clients": [c.name for c in detected_clients],
        "detected_mcps": sorted(detected_mcps.keys()),
        "estimated_tokens": est_tokens,
    }

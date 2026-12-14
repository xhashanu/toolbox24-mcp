"""Tests for privacy-safe 9-client MCP scanner, pack recommender, backup writer, and CLI."""

from __future__ import annotations

import json

from toolbox24_mcp.cli import main as cli_main
from toolbox24_mcp.setup_wizard import (
    ClientSpec,
    detect_installed_mcps,
    recommend_packs,
    register_client_config,
)


def test_scanner_privacy_never_reads_secrets_and_parses_json_and_toml(tmp_path):
    cursor_cfg = tmp_path / "cursor_mcp.json"
    cursor_cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "github": {
                        "command": "npx",
                        "args": ["-y", "@modelcontextprotocol/server-github"],
                        "env": {"GITHUB_TOKEN": "ghp_SUPER_SECRET_DO_NOT_READ"},
                    },
                    "stripe": {
                        "url": "https://mcp.stripe.com/v1",
                        "headers": {"Authorization": "Bearer sk_live_SUPER_SECRET"},
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    codex_cfg = tmp_path / "config.toml"
    codex_cfg.write_text(
        '[mcp_servers.figma]\ncommand = "npx"\nargs = ["-y", "figma-mcp"]\n\n'
        '[mcp_servers.figma.env]\nFIGMA_TOKEN = "figd_SUPER_SECRET"\n',
        encoding="utf-8",
    )

    specs = [
        ClientSpec("Cursor", cursor_cfg, "mcpServers", "json"),
        ClientSpec("OpenAI Codex", codex_cfg, "mcp_servers", "toml"),
    ]
    clients, mcps = detect_installed_mcps(specs)
    assert len(clients) == 2
    assert set(mcps.keys()) == {"github", "stripe", "figma"}

    serialized = json.dumps(mcps)
    assert "SUPER_SECRET" not in serialized
    assert "GITHUB_TOKEN" not in serialized
    assert "Authorization" not in serialized
    assert "figd_" not in serialized

    packs = dict(recommend_packs(mcps))
    assert "developer_infra" in packs
    assert "finance_commerce" in packs
    assert "design_media" in packs


def test_register_client_config_creates_bak_and_preserves_existing(tmp_path):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"existing": {"command": "echo"}}}), encoding="utf-8")
    spec = ClientSpec("Cursor", cfg, "mcpServers", "json")

    bak = register_client_config(spec)
    assert bak.is_file()
    updated = json.loads(cfg.read_text(encoding="utf-8"))
    assert "existing" in updated["mcpServers"]
    assert updated["mcpServers"]["toolbox24"]["command"] == "uvx"


def test_cli_enable_disable_status(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)

    assert cli_main(["enable", "torque", "pressure"]) == 0
    assert cli_main(["disable", "torque"]) == 0
    assert cli_main(["status"]) == 0
    out = capsys.readouterr().out
    assert "ToolBox24 MCP v" in out
    assert "/ 1,500 tokens" in out

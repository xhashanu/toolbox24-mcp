<!-- mcp-name: org.toolbox24/mcp -->
# @toolbox24/mcp

Thin npm launcher for the **ToolBox24 Metrology MCP Server** ([`toolbox24-mcp`](https://pypi.org/project/toolbox24-mcp/) on PyPI) — ISO 80000 & NIST SP 811 scientific unit converter with step-by-step SI derivation proofs and academic citations.

## Prerequisites

Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (`uvx`) on `PATH`, or `toolbox24-mcp` installed via `pip`/`pipx`.

## Quick Start

```bash
npx -y @toolbox24/mcp
```

## MCP Client Configuration

### Claude Desktop / Cursor / Antigravity

```json
{
  "mcpServers": {
    "toolbox24": {
      "command": "npx",
      "args": ["-y", "@toolbox24/mcp"]
    }
  }
}
```

### VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "toolbox24": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "@toolbox24/mcp"]
    }
  }
}
```

## Tools

- **`convert_unit`**: Convert a numeric value between compatible physical units via coherent SI base units with SI derivation proof and ISO 80000 / NIST SP 811 / CODATA 2022 citation.
- **`list_quantities`**: List all supported ISO 80000 physical quantities or inspect all units for a specific quantity.

## Source & License

Single-source Python implementation at [github.com/xhashanu/toolbox24-mcp](https://github.com/xhashanu/toolbox24-mcp). Licensed under MIT.

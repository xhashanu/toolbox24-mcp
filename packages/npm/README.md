<!-- mcp-name: org.toolbox24/mcp -->
# @toolbox24/mcp

Thin npm launcher for the **ToolBox24 Metrology MCP Server** ([`toolbox24-mcp`](https://pypi.org/project/toolbox24-mcp/) on PyPI) — ISO 80000 & NIST SP 811 scientific unit converter with step-by-step SI derivation proofs and academic citations.

## Prerequisites

Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (`uvx`) on `PATH`, or `toolbox24-mcp` installed via `pip`/`pipx`.

## Quick Start

```bash
npx -y @toolbox24/mcp
```

Or connect directly to the hosted anonymous Streamable HTTP endpoint at `https://www.toolbox24.org/mcp`.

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

## Tools (6-Tool `< 1,500`-Token Surface)

- **`convert_units`**: Convert physical, affine, reciprocal, radix, color, and currency units with NIST SP 811 / ISO 80000 proofs.
- **`list_categories`**: List active or all 93 categories across 9 discipline groups.
- **`search_tools`**: Sub-5ms SQLite FTS5 search across units, 78 Engineering Bridges, 76 calculators, and 175 utilities.
- **`get_tool_schema`**: Fetch on-demand JSON Schema for any tool.
- **`execute_tool`**: Lazy-load and run Engineering Bridges, calculators, and utilities.
- **`manage_categories`**: Enable/disable categories and packs with live `tools/list_changed` reload.

```bash
npx -y @toolbox24/mcp setup    # Interactive client scanner & pack selector
npx -y @toolbox24/mcp status   # Active categories & exact token budget
```

## Source & License

Single-source Python implementation at [github.com/xhashanu/toolbox24-mcp](https://github.com/xhashanu/toolbox24-mcp). Licensed under MIT.

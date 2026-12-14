<!-- mcp-name: org.toolbox24/mcp -->
# ToolBox24 MCP Server

ISO 80000 & NIST SP 811 scientific unit converter and metrology MCP server — single Python codebase published to **PyPI** (`toolbox24-mcp`) with a zero-dependency thin **npm** launcher (`@toolbox24/mcp`).

Converts physical quantities across **75 ISO 80000 categories** through coherent SI base units using exact decimal/rational arithmetic, returning IEEE 754 values, full-precision strings, step-by-step SI derivation proofs, and academic citations (`ISO 80000`, `NIST SP 811`, `CODATA 2022`).

## Quick Start

### Python / PyPI (`toolbox24-mcp`)

```bash
uvx toolbox24-mcp
```

### Node.js / npm (`@toolbox24/mcp`)

Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (`uvx`) or `pip install toolbox24-mcp`:

```bash
npx -y @toolbox24/mcp
```

## MCP Client Configuration

### Claude Desktop / Cursor / Antigravity

Using `uvx` (`toolbox24-mcp`):

```json
{
  "mcpServers": {
    "toolbox24": {
      "command": "uvx",
      "args": ["toolbox24-mcp"]
    }
  }
}
```

Or using `npx` (`@toolbox24/mcp`):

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
      "command": "uvx",
      "args": ["toolbox24-mcp"]
    }
  }
}
```

## Tools

- **`convert_unit`**: Convert a numeric value between compatible physical units via coherent SI base units. Returns `value`, `value_exact`, `si_derivation_proof`, and `citation` metadata.
- **`list_quantities`**: List all 75 supported ISO 80000 physical quantities, or inspect all units and symbols for a specific quantity.

## Publishing & Registry Distribution

See [docs/PUBLISHING_AND_REGISTRIES.md](docs/PUBLISHING_AND_REGISTRIES.md) for step-by-step instructions covering:
- npm Trusted Publishing (OIDC) bootstrap for `@toolbox24/mcp`
- Official MCP Registry (`org.toolbox24/mcp`)
- Smithery (`smithery.yaml`)
- Docker MCP Catalog (`registry/docker-mcp-registry/servers/toolbox24/server.yaml`)

## License

MIT — see [LICENSE](LICENSE).

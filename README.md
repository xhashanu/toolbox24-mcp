<!-- mcp-name: org.toolbox24/mcp -->
# ToolBox24 MCP Server

[![ToolBox24 MCP Server on Glama](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp/badge)](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp)

ISO 80000 & NIST SP 811 scientific unit converter and metrology MCP server — single Python codebase published to **PyPI** (`toolbox24-mcp`) with a zero-dependency thin **npm** launcher (`@toolbox24/mcp`).

Converts physical quantities across **93 categories (139,000+ routes)** through coherent SI base units using exact decimal/rational arithmetic, returning IEEE 754 values, full-precision strings, step-by-step SI derivation proofs, and academic citations (`ISO 80000`, `NIST SP 811`, `CODATA 2022`).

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

## Tools (6-Tool `< 1,500`-Token Surface)

- **`convert_units`**: Convert physical, affine (temperature), reciprocal (fuel economy & wavelength), radix (base 2–36), color, and currency units via coherent SI base units with NIST SP 811 / ISO 80000 derivation proofs and canonical `www.toolbox24.org` citations.
- **`list_categories`**: List active or all 93 categories across 9 discipline groups and 7 domain packs.
- **`search_tools`**: Sub-5ms SQLite FTS5 search across 2,393 units, 78 Engineering Bridges, 76 calculators, and 175 utilities.
- **`get_tool_schema`**: Fetch on-demand input JSON Schema and worked example for any tool.
- **`execute_tool`**: Lazy-loading dispatcher for Engineering Bridges, calculators, and developer/text/encoding/media utilities.
- **`manage_categories`**: Enable, disable, or inspect active categories/packs with live `notifications/tools/list_changed` reload (or `X-Toolbox24-Categories` header guidance over Streamable HTTP).

## CLI & Interactive Setup

```bash
uvx toolbox24-mcp setup              # Scan local AI clients (read-only) & pick category packs
uvx toolbox24-mcp status             # Show active categories and exact tools/list token count
uvx toolbox24-mcp enable torque      # Toggle categories from CLI
uvx toolbox24-mcp --transport http   # Run stateless Streamable HTTP server on /mcp
```

## Remote Streamable HTTP & Glama Inspector

- **Anonymous Streamable HTTP Endpoint:** `https://www.toolbox24.org/mcp`
- **Glama MCP Server Listing:** [glama.ai/mcp/servers/@xhashanu/toolbox24-mcp](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp) — browse the server's tools, check its quality score, or test it online using the [Glama MCP Inspector](https://glama.ai/mcp/inspector).

## Publishing & Registry Distribution

See [docs/PUBLISHING_AND_REGISTRIES.md](docs/PUBLISHING_AND_REGISTRIES.md) for step-by-step instructions covering:
- npm Trusted Publishing (OIDC) bootstrap for `@toolbox24/mcp`
- Official MCP Registry (`org.toolbox24/mcp`)
- Smithery (`smithery.yaml`)
- Docker MCP Catalog (`registry/docker-mcp-registry/servers/toolbox24/server.yaml`)

## License

MIT — see [LICENSE](LICENSE).

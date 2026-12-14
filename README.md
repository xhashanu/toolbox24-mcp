<!-- mcp-name: org.toolbox24/mcp -->
# ToolBox24 MCP Server

ISO 80000 & NIST SP 811 scientific unit converter and metrology MCP server.

Converts physical quantities through coherent SI base units using exact rational/decimal arithmetic, returning IEEE 754 values, full-precision strings, step-by-step SI derivation proofs, and academic citations.

## Quick Start

Run directly with [`uvx`](https://docs.astral.sh/uv/):

```bash
uvx toolbox24-mcp
```

### Claude Desktop / Cursor

Add to your MCP client configuration:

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

## Tools

- **`convert_unit`**: Convert a numeric value between compatible physical units via coherent SI base units. Returns `value`, `value_exact`, `si_derivation_proof`, and `citation` (`ISO 80000`, `NIST SP 811`, `CODATA 2022`, canonical `toolbox24.org` URL).
- **`list_quantities`**: List all supported ISO 80000 physical quantities, or inspect all units and symbols for a specific quantity.

## License

MIT — see [LICENSE](LICENSE).

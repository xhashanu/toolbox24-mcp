<!-- mcp-name: org.toolbox24/mcp -->
# @toolbox24/mcp

[![CI](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/@toolbox24/mcp?logo=npm&logoColor=white&label=npm)](https://www.npmjs.com/package/@toolbox24/mcp)
[![PyPI](https://img.shields.io/pypi/v/toolbox24-mcp?logo=pypi&logoColor=white&label=PyPI)](https://pypi.org/project/toolbox24-mcp/)
[![Glama MCP](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp/badge)](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp)
[![Live Endpoint](https://img.shields.io/badge/Streamable%20HTTP-www.toolbox24.org%2Fmcp-0A7EA4)](https://www.toolbox24.org/mcp)

Zero-dependency npm launcher for the **ToolBox24 Metrology & Engineering MCP Server** ([`toolbox24-mcp`](https://pypi.org/project/toolbox24-mcp/) on PyPI) — ISO 80000 & NIST SP 811 scientific unit converter, 78 Engineering Bridges, 97 calculators & reference datasets, and read-only `toolbox24://` MCP Resources.

## Prerequisites

Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (`uvx`) on `PATH`, or `toolbox24-mcp` installed via `pip`/`pipx`.

The launcher pins the matching Python release (`toolbox24-mcp==0.4.1`), keeps `stdout` strictly clean for JSON-RPC frames via line-buffered UTF-8 filtering, and resolves Windows `AppExecutionAlias` / WinGet `uvx` installations automatically.

## Quick Start

```bash
npx -y @toolbox24/mcp
```

Or connect directly to the hosted anonymous Streamable HTTP endpoint at **`https://www.toolbox24.org/mcp`** (no local runtime required).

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

## Tools (7-Tool Non-Overlapping Progressive-Discovery Surface)

All **93 categories** (**140,196 addressable catalog entries**) are enabled by default:

- **`convert_units`**: Exact ISO 80000 / NIST SP 811 single-quantity unit conversion across 85 dimensions (including affine temperature, `Δ°C`, `psig`/`barg`/`kPag`, reciprocal, radix, color, and currency) with SI derivation proofs and string-input sig-fig provenance.
- **`resolve_unit_symbol`**: Canonicalizes ambiguous unit aliases, Unicode glyphs, and SI prefixes (`uF` vs. `UF`, `μF`, `Δ°C`, `psig`, `BTU`, `fl oz`), checks pair compatibility, and recommends cross-dimension Engineering Bridges.
- **`list_categories`**: Read-only directory of all 93 categories, 9 scientific discipline groups, 7 domain packs, unit counts, active route counts, and total catalog size.
- **`search_tools`**: SQLite FTS5 search and deterministic pagination (`limit` 1–25, `offset`) across 139,846 unit routes, 78 Engineering Bridges, 97 scientific/engineering calculators, and 175 utilities.
- **`get_tool_schema`**: Exact input JSON Schema, formula, ISO standard, and runnable example for any `tool_id`, `bridge:<id>`, `converter:<category>`, `<from>-to-<to>` route slug, or `pipeline`.
- **`execute_tool`**: Strict-envelope execution (`outputs`, `diagnostics`, `citation`) for 78 Engineering Bridges, 97 calculators & reference datasets (ASME B36.10M + Colebrook-White, IAPWS-IF97 Region 4, ASTM B258 AWG, Sellmeier optics, CODATA 2022, IAEA nuclides), 175 utilities, `batch-unit-converter`, and multi-step `pipeline` chains.
- **`manage_categories`**: Mutate or reset active categories and packs (`enable`, `disable`, `enable_pack`, `reset`) with live `notifications/tools/list_changed` reload.

Static manifests and reference datasets are also exposed via read-only `toolbox24://` MCP Resources (`toolbox24://catalog/meta`, `toolbox24://categories`, `toolbox24://bridges`, `toolbox24://reference/{dataset}`).

```bash
npx -y @toolbox24/mcp setup    # Read-only client scanner & pack selector
npx -y @toolbox24/mcp status   # Active categories, catalog_sha256 & token budget
```

## Source & License

Single-source Python implementation at [github.com/xhashanu/toolbox24-mcp](https://github.com/xhashanu/toolbox24-mcp). Licensed under MIT.

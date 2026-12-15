<!-- mcp-name: org.toolbox24/mcp -->
# ToolBox24 MCP Server

[![CI](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/ci.yml)
[![Deploy MCP](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/deploy.yml/badge.svg)](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/deploy.yml)
[![Publish](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/publish.yml/badge.svg)](https://github.com/xhashanu/toolbox24-mcp/actions/workflows/publish.yml)
[![PyPI](https://img.shields.io/pypi/v/toolbox24-mcp?logo=pypi&logoColor=white&label=PyPI)](https://pypi.org/project/toolbox24-mcp/)
[![npm](https://img.shields.io/npm/v/@toolbox24/mcp?logo=npm&logoColor=white&label=npm)](https://www.npmjs.com/package/@toolbox24/mcp)
[![Glama MCP](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp/badge)](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp)
[![Live Endpoint](https://img.shields.io/badge/Streamable%20HTTP-www.toolbox24.org%2Fmcp-0A7EA4?logo=cloudflare&logoColor=white)](https://www.toolbox24.org/mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-4B5563.svg)](LICENSE)

[![Python 3.10–3.13](https://img.shields.io/pypi/pyversions/toolbox24-mcp?logo=python&logoColor=white)](https://pypi.org/project/toolbox24-mcp/)
[![MCP SDK 2.x](https://img.shields.io/badge/MCP%20SDK-%3E%3D2.0-1F2937)](https://modelcontextprotocol.io)
[![SQLite FTS5](https://img.shields.io/badge/Catalog-SQLite%20FTS5%20%2B%20SHA--256-003B57?logo=sqlite&logoColor=white)](#architecture-stack--cicd)
[![Starlette / Uvicorn](https://img.shields.io/badge/HTTP-Starlette%20%2B%20Uvicorn-2563EB)](https://www.toolbox24.org/mcp)
[![Docker Multi-Stage](https://img.shields.io/badge/Container-Docker%20Multi--Stage-2496ED?logo=docker&logoColor=white)](Dockerfile)
[![Standards](https://img.shields.io/badge/Standards-ISO%2080000%20%C2%B7%20NIST%20SP%20811%20%C2%B7%20CODATA%202022-374151)](#who-it-is-built-for)

A deterministic Model Context Protocol (MCP) server for physical unit conversion, cross-dimension engineering equations, and curated physical reference datasets. It runs offline locally via **PyPI** (`toolbox24-mcp`), **npm** (`@toolbox24/mcp`), or **Docker**, and is also available anonymously over Streamable HTTP at **`https://www.toolbox24.org/mcp`**.

All conversions route through coherent SI base units using exact rational (`Fraction`) and `Decimal` arithmetic rather than chained floating-point approximations, returning IEEE 754 values, high-precision strings, explicit SI derivation equations, string-input significant-figure provenance, structured engineering diagnostics (`OK` / `WARN` / `FAIL`), and standard references (`ISO 80000`, `NIST SP 811`, `CODATA 2022`, `ASME B36.10M`, `IAPWS-IF97`, `ASTM B258`, `IAEA`).

---

## Who It Is Built For

| Audience | What You Can Delegate to the Server | Key Guarantees |
| :--- | :--- | :--- |
| **Scientists & Researchers** | Exact SI conversions across 93 ISQ dimensions, CODATA 2022 fundamental constants, IAEA radionuclide half-lives & specific activity, IAPWS-IF97 Region 4 water/steam properties (plus optional `CoolProp`), and Sellmeier optical dispersion (`N-BK7`, fused silica, sapphire, `CaF2`, `ZnSe`, `Si`). | Exact rational factors (e.g. $1\text{ psi} = \frac{8896443230521}{1290320000}\text{ Pa}$), explicit `value_exact_str` significant-figure tracking, and `catalog_sha256` verification. |
| **Students** | Step-by-step SI derivation proofs (`include_proof=True`), dimensional-consistency checks, and clear separation between affine temperature (`°C`), temperature intervals (`Δ°C`), gauge pressure (`psig`/`barg`/`kPag`), and absolute pressure (`Pa`/`kPa`). | When two units belong to different physical dimensions (e.g., `kWh` vs. `kW`), returns the governing physical relation ($E = P \cdot t$) and corresponding Engineering Bridge instead of guessing. |
| **Engineers** | 78 cross-dimension Engineering Bridges, ASME B36.10M / B36.19M pipe schedules + Colebrook-White head-loss solver, ASTM B258 AWG wire tables & branch/feeder voltage-drop checks, NAMUR NE43 4–20 mA loop diagnostics, and multi-step `pipeline` chains. | Dual-constraint physical diagnostics (`velocity <= 3.0 m/s` and `ΔP/L <= 400 Pa/m`, 3%/5% voltage drop, vacuum/absolute-zero bounds) with concrete sizing recommendations. |

---

## Example: Multi-Domain AI Answer Walkthrough

Below is an example of how an AI assistant answers a four-domain question (**Fluid Mechanics · Thermodynamics · Electrical Engineering · Optics**) by calling ToolBox24 MCP tools instead of estimating constants from memory.

### User Prompt

> *"We are routing `0.005 m³/s` of 20 °C cooling water (inlet gauge pressure `35.0 psig`) through `100 m` of 2-inch Schedule 40 steel pipe for a laser heat exchanger, with a `100 °C` saturation reference check. The 240 V single-phase pump draws `18 A` over `45 m` of `12 AWG` copper wire (75 °C rating), and the laser diagnostic port uses an `N-BK7` window at `587.56 nm`. Convert the inlet pressure to absolute `kPa` with its SI derivation, check the pipe pressure drop and flow regime, verify 12 AWG ampacity and 3% branch voltage drop, and report the `N-BK7` refractive and group indices."*

### Tool Calls & Structured Responses (Excerpts from `v0.4.1`)

<details>
<summary><strong>Inspect raw MCP tool payloads returned to the assistant (5 calls)</strong></summary>

1. `convert_units(value=35, value_exact_str="35.0", from_unit="psig", to_unit="kPa", include_proof=True)`
```json
{
  "value": 342.64150526089264,
  "value_exact": "342.641505260893",
  "category": "pressure",
  "si_derivation_proof": {
    "dimension_vector": "[M L⁻¹ T⁻²]",
    "coherent_si_unit": "Pa",
    "exact_factor": "8896443230521/1290320000",
    "equation": "35.0 psig × (8896443230521/1290320000) + 101325 Pa = 342641.505260893 Pa; 342641.505260893 Pa ÷ 1000 Pa/kPa = 342.641505260893 kPa"
  },
  "provenance": {
    "sigfigs_source": "string_input",
    "input_sigfigs": 3,
    "value_rounded_sigfigs": "343"
  },
  "disambiguation": "Assumed 101,325 Pa standard atmosphere; bare pressure unit 'kPa' treated as absolute. Use 'barg'/'psig'/'kPag' for gauge."
}
```

2. `execute_tool(tool_id="darcy-weisbach-drop", params={"flow_rate_m3_s": 0.005, "nps": "2", "schedule": "40", "length_m": 100.0})`
```json
{
  "outputs": {
    "diameter_m": 0.05251,
    "velocity_m_s": 2.3089,
    "reynolds_number": 120778.03,
    "darcy_friction_factor": 0.021286,
    "solver_iterations": 8,
    "pressure_drop_kpa": 107.8534,
    "head_loss_m": 11.0178,
    "pressure_gradient_pa_m": 1078.53
  },
  "diagnostics": {
    "status": "WARN",
    "regime": "turbulent",
    "warnings": ["Pressure gradient (1078.5 Pa/m) exceeds 400 Pa/m piping guideline."],
    "recommendations": [
      "Upsize pipe to NPS 3\" Sch 40 (ID 77.9 mm: v = 1.05 m/s, ΔP/L = 149.3 Pa/m) to satisfy both <= 3.0 m/s velocity and <= 400 Pa/m pressure-gradient guidelines."
    ]
  }
}
```

3. `execute_tool(tool_id="fluid-properties-lookup", params={"fluid": "water", "temperature_c": 100.0})`  
   → `saturation_pressure_kpa: 101.41798`, `saturated_liquid_density_kg_m3: 958.35`, `h_fg_kj_kg: 2256.43`, `liquid_viscosity_pa_s: 0.0002817`, `liquid_thermal_conductivity_w_m_k: 0.6791` (`IAPWS-IF97 Region 4`).

4. `execute_tool(tool_id="awg-ampacity-lookup", params={"awg": "12", "material": "copper", "temp_rating_c": 75})` + `execute_tool(tool_id="voltage-drop-calculator", params={"current_a": 18.0, "length_m": 45.0, "voltage_v": 240.0, "area_mm2": 3.3088, "phases": 1})`  
   → `area_mm2: 3.3088`, `ampacity_guideline_a: 25` (`OK`), `voltage_drop_v: 8.23 V` (`3.43%`, `WARN: exceeds 3% branch-circuit guideline`, `recommendations: ["Upsize conductor to >= 3.78 mm² to stay under 3% branch drop."]`).

5. `execute_tool(tool_id="optical-dispersion-lookup", params={"material": "N-BK7", "wavelength": 587.56, "wavelength_unit": "nm"})`  
   → `refractive_index_n: 1.5168`, `group_index_ng: 1.54136`, `abbe_number_vd: 64.17`, `valid_band_um: [0.3, 2.5]` (`SCHOTT N-BK7`).

</details>

### Resulting AI Response

> | Domain | Quantity | Result | Status / Note | Reference |
> | :--- | :--- | :--- | :--- | :--- |
> | **Pressure** | `35.0 psig` → absolute `kPa` | **`342.64 kPa`** (`343 kPa` to 3 sig. figs.) | Assumes `101,325 Pa` standard atmosphere | ISO 80000-4 / NIST SP 811 |
> | **Fluid Mechanics** | `2"` Sch 40 (`ID 52.51 mm`), `100 m`, `0.005 m³/s` | `v = 2.31 m/s`, `Re = 120,778`, `f = 0.02129`, **`ΔP = 107.85 kPa`** (`11.02 m` head) | **WARN:** `ΔP/L = 1,078.5 Pa/m > 400 Pa/m` — upsize to **`NPS 3" Sch 40`** (`ID 77.9 mm`: `v = 1.05 m/s`, `ΔP/L = 149.3 Pa/m`) | Colebrook-White / ASME B36.10M |
> | **Thermodynamics** | Water saturation at `100.0 °C` | `P_sat = 101.42 kPa`, `ρ_f = 958.35 kg/m³`, `h_fg = 2,256.43 kJ/kg`, `k_f = 0.6791 W/(m·K)` | Loop outlet (`342.64 − 107.85 = 234.79 kPa` abs) remains well above `101.42 kPa` boiling threshold | IAPWS-IF97 Region 4 |
> | **Electrical** | `12 AWG` Cu (`3.31 mm²`), `18 A`, `240 V` 1φ, `45 m` | Ampacity `25 A` (`OK`), **`ΔV = 8.23 V` (`3.43%`)** | **WARN:** Exceeds 3% branch limit (`margin = 0.875`); upsize to `>= 3.78 mm²` (**`10 AWG`** Cu) | ASTM B258 |
> | **Optics** | `N-BK7` at `587.56 nm` (`d`-line) | **`n = 1.5168`**, **`n_g = 1.54136`**, `V_d = 64.17` | Within `0.30–2.50 µm` transmission band | SCHOTT N-BK7 |
>
> **SI Pressure Derivation:**  
> `35.0 psig × (8896443230521/1290320000) + 101325 Pa = 342641.505260893 Pa ÷ 1000 Pa/kPa = 342.641505260893 kPa`
>
> **Sizing Summary:** Both the `2"` Sch 40 header (`1,078.5 Pa/m`) and the `12 AWG` pump run (`3.43%` drop) pass basic velocity/thermal limits but trigger engineering guideline warnings. Moving to **`NPS 3" Sch 40`** (note: `2-1/2"` Sch 40 still sits near `443 Pa/m`) and **`10 AWG` copper** brings both subsystems within standard operating margins.

---

## Quick Start & Client Configuration

### 1. Hosted Streamable HTTP (No Local Install Required)

- **Live MCP Endpoint:** `https://www.toolbox24.org/mcp`
- **Discovery Server Cards:** `https://www.toolbox24.org/.well-known/mcp.json` & `https://www.toolbox24.org/.well-known/mcp/server-card.json`
- **Health & Catalog Integrity:** `https://www.toolbox24.org/healthz`
- **A2A JSON-RPC Endpoint:** `https://www.toolbox24.org/a2a`

```json
{
  "mcpServers": {
    "toolbox24": {
      "url": "https://www.toolbox24.org/mcp"
    }
  }
}
```

### 2. Local Offline Execution (PyPI `uvx` · npm `npx` · Docker)

```bash
# Python / PyPI (recommended local runtime)
uvx toolbox24-mcp

# Optional real-fluid thermodynamic backend (CoolProp)
pip install "toolbox24-mcp[thermo]"

# Node.js / npm zero-dependency launcher (requires uvx or pip install toolbox24-mcp)
npx -y @toolbox24/mcp

# Docker (stdio by default, or pass --transport http --host 0.0.0.0 --port 8765)
docker build -t toolbox24-mcp .
docker run -i --rm toolbox24-mcp
```

#### Claude Desktop / Cursor / Antigravity (`mcpServers`)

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

Or via npm:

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

#### VS Code (`.vscode/mcp.json`)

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

#### CLI Helpers

```bash
uvx toolbox24-mcp setup              # Read-only local client scanner & category pack selector
uvx toolbox24-mcp status             # Active categories, catalog_sha256, and tools/list token count
uvx toolbox24-mcp enable torque      # Toggle individual categories or packs in config.json
uvx toolbox24-mcp --transport http   # Run stateless Streamable HTTP server (/mcp, /a2a, /healthz)
```

---

## 7-Tool Surface & MCP Resources

All **93 categories** (**140,196 addressable catalog entries**: 139,846 unit routes, 78 Engineering Bridges, 97 scientific/engineering calculators, and 175 utilities) are enabled by default. Every tool declares strict JSON Schema `outputSchema` (`additionalProperties: false`), flat `inputSchema` (`schemaDepth <= 1`, zero union types), all four MCP `annotations`, and self-correcting `isError` hints.

| Tool | Purpose | Measured `tools/list` Footprint | Typical Local Call Latency |
| :--- | :--- | :---: | :---: |
| **`convert_units`** | Exact ISO 80000 / NIST SP 811 single-quantity conversion across 85 physical, affine (`°C`, `psig`/`barg`/`kPag`), delta (`Δ°C`), reciprocal, radix, color, and currency dimensions with SI proofs and sig-fig provenance. | ~1,278 tok | ~3.2–3.6 ms |
| **`resolve_unit_symbol`** | Canonicalizes ambiguous symbols, Unicode glyphs, and SI micro prefixes (`uF` vs. `UF`, `μF`, `Δ°C`, `psig`, `BTU`, `fl oz`), checks pair compatibility, and suggests cross-dimension Engineering Bridges. | ~924 tok | ~5.9 ms |
| **`list_categories`** | Read-only directory of all 93 categories, 9 discipline groups, 7 domain packs, unit counts, active route counts, and total catalog size. | ~1,084 tok | ~2.4 ms |
| **`search_tools`** | SQLite FTS5 search and deterministic `offset`/`limit` pagination across 140,196 catalog entries with `pack`, `category`, `sub_category`, and `tool_type` filters. | ~1,340 tok | ~4.1–5.9 ms |
| **`get_tool_schema`** | On-demand input JSON Schema, governing formula, ISO standard, and runnable example for any `tool_id`, `bridge:<id>`, `converter:<category>`, `<from>-to-<to>` route, or `pipeline`. | ~937 tok | ~4.4 ms |
| **`execute_tool`** | Strict-envelope dispatcher (`outputs`, `diagnostics`, `citation`) for 78 Engineering Bridges, 97 calculators & reference datasets, 175 utilities, `batch-unit-converter`, and multi-step `pipeline` chains (`$prev` / `$steps[i].field`). | ~871 tok | ~9.2 ms |
| **`manage_categories`** | Narrow or restore active categories/packs (`enable`, `disable`, `enable_pack`, `reset`) with live `notifications/tools/list_changed` in stdio mode or `X-Toolbox24-Categories` header guidance over HTTP. | ~898 tok | ~2.0 ms |
| **Total (7 tools)** | Full `tools/list` payload including strict `outputSchema` (`~4,170` input + description tokens). | **~7,329 tok** | **< 10 ms** |

### Read-Only MCP Resources (`toolbox24://...`)

Static tables and manifests are exposed as JSON MCP Resources so they add zero tokens to `tools/list`:

- `toolbox24://catalog/meta` — server version, `schema_version`, canonical `catalog_sha256`, and catalog counts
- `toolbox24://categories` & `toolbox24://categories/{slug}` — all 93 categories and per-category exact SI factor/offset tables
- `toolbox24://bridges` & `toolbox24://bridges/{bridge_id}` — all 78 Engineering Bridge manifests and preset tables
- `toolbox24://reference/{dataset}` — `pipe_schedules`, `iapws_steam`, `awg_wire`, `sellmeier_optics`, `codata_2022`, `iaea_nuclides`

---

## Architecture, Stack & CI/CD

```mermaid
flowchart LR
    subgraph Runtime["Single Python Codebase (src/toolbox24_mcp)"]
        DB["Embedded SQLite + FTS5<br/>(catalog_sha256 verified)"]
        ENG["Exact Fraction/Decimal Units<br/>78 Bridges · 97 Calculators · 175 Utilities"]
        MCP["MCP SDK >= 2.0<br/>7 Tools + toolbox24:// Resources"]
        DB --> ENG --> MCP
    end

    subgraph Transports["Dual Transports"]
        STDIO["stdio (uvx / npx / Docker)"]
        HTTP["Starlette + Uvicorn<br/>/mcp · /a2a · /healthz · /.well-known/mcp*.json"]
    end

    subgraph CICD["GitHub Actions Automation"]
        CI["CI Matrix (Py 3.10–3.13 + Node 24)<br/>ruff · pytest · TDQS 5/5 · wheel SQLite check"]
        DEPLOY["Bare-Metal Deploy (systemd + Nginx)<br/>https://www.toolbox24.org/mcp"]
        PUB["Tag v* Release<br/>PyPI OIDC -> CDN Wait -> npm OIDC -> MCP Registry"]
    end

    MCP --> STDIO
    MCP --> HTTP
    CI --> DEPLOY
    CI --> PUB
```

| Layer | Technology / Controls |
| :--- | :--- |
| **Core Runtime** | Python `>=3.10` (tested on `3.10`, `3.11`, `3.12`, `3.13`), `mcp>=2.0.0`, Pydantic v2 strict `outputSchema`, `fractions.Fraction` / `decimal.Decimal` arithmetic. |
| **Catalog & Search** | Embedded read-only `catalog.sqlite` with SQLite FTS5 (`units_fts`, `tools_fts`, `categories_fts`), O(1) virtual route pagination, and deterministic `catalog_sha256` verification. |
| **HTTP Hardening** | Stateless Streamable HTTP on Starlette/Uvicorn, `OriginGuardMiddleware` (open CORS on `/.well-known/mcp*.json` discovery cards, strict allowlist on `/mcp`), 64 KiB body cap (`413`), sliding-window IP rate limiter (`429`), and pre-compute big-number DoS guards. |
| **Packaging & Distribution** | Hatchling wheel on PyPI (`toolbox24-mcp`), zero-dependency Node.js ESM wrapper on npm (`@toolbox24/mcp`) with UTF-8 JSON-RPC stdout framing, multi-stage non-root `Dockerfile`, Official MCP Registry (`org.toolbox24/mcp`), and Glama listing ([`@xhashanu/toolbox24-mcp`](https://glama.ai/mcp/servers/@xhashanu/toolbox24-mcp)). |
| **CI/CD & Testing** | GitHub Actions (`ci.yml`, `deploy.yml`, `publish.yml`): Ruff lint, Hypothesis property tests, Glama 5/5 TDQS compliance gate, wheel SQLite integrity check, bare-metal deploy with automatic rollback, and OIDC publishing to PyPI → npm → MCP Registry. |

---

## Publishing & Registry Distribution

See [docs/PUBLISHING_AND_REGISTRIES.md](docs/PUBLISHING_AND_REGISTRIES.md) for release procedures covering PyPI/npm OIDC Trusted Publishing, Official MCP Registry (`org.toolbox24/mcp`), Glama (`glama.json`), Smithery (`smithery.yaml`), and Docker MCP Catalog.

## License

MIT — see [LICENSE](LICENSE).

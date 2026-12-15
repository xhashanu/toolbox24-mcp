# Publishing & Registry Submission Guide (`org.toolbox24/mcp`)

This repository maintains a **single Python codebase** (`src/toolbox24_mcp/`) and distributes **ToolBox24 Metrology** (`org.toolbox24/mcp`) as:
- **PyPI**: `toolbox24-mcp` (`src/toolbox24_mcp/`) — full MCP server implementation
- **npm**: `@toolbox24/mcp` (`packages/npm/`) — zero-dependency thin launcher that invokes `uvx toolbox24-mcp==<version>` (with fallback to `toolbox24-mcp` on `PATH`)

> **Important Release State Note**:
> `toolbox24-mcp==0.1.0` is already live on PyPI, whereas `@toolbox24/mcp` does not yet exist on npmjs.com. Because npmjs.com requires a package to exist before Trusted Publishing can be configured on its settings page—and PyPI rejects re-uploading `0.1.0`—follow **Steps A and B** in order below.

---

## Step A — First-Time Manual npm Publish for `@toolbox24/mcp` (`0.1.0`)

Perform this one-time bootstrap using the **`toolbox24`** npm account (which owns the `@toolbox24` scope):

1. Log in to npmjs.com in your terminal as the `toolbox24` account:
   ```bash
   cd packages/npm
   npm login
   ```
2. Run the wrapper test and inspect the tarball contents:
   ```bash
   npm test
   npm pack --dry-run
   ```
   Confirm it includes `bin/toolbox24-mcp.mjs`, `README.md` (with `<!-- mcp-name: org.toolbox24/mcp -->`), `LICENSE`, and `package.json`.
3. Publish `0.1.0` publicly:
   ```bash
   npm publish --access public
   ```
4. Verify availability:
   `https://registry.npmjs.org/@toolbox24%2Fmcp/0.1.0` should return HTTP 200.

---

## Step B — Configure npm Authentication (`NPM_TOKEN` or OIDC Trusted Publishing) & Tag `v0.2.x`

`.github/workflows/publish.yml` supports **both** authentication methods automatically:

### Option 1: Granular Access Token (`NPM_TOKEN` — Works Immediately)
1. On npmjs.com, go to **Access Tokens → Generate New Token → Granular Access Token**.
2. Grant **Read and write** permission on `@toolbox24/mcp` (and enable **Bypass two-factor authentication (2FA)** for automation if prompted).
3. In GitHub (`xhashanu/toolbox24-mcp`), open **Settings → Secrets and variables → Actions** and add secret `NPM_TOKEN`.
4. `actions/setup-node@v4` configures `registry-url: https://registry.npmjs.org` with `NODE_AUTH_TOKEN`, so `npm publish --access public` authenticates automatically.

### Option 2: npm Trusted Publishing (OIDC — Passwordless)
Once `@toolbox24/mcp` exists on npmjs.com (leave `NPM_TOKEN` unset to use OIDC):

1. Open the package access settings on npmjs.com while signed in as **`toolbox24`**:
   `https://www.npmjs.com/package/@toolbox24/mcp/access`
2. Under **Trusted Publisher**, select **GitHub Actions** and enter **exact** values:
   - **Organization or user**: `xhashanu`
   - **Repository**: `toolbox24-mcp`
   - **Workflow filename**: `publish.yml`
   - **Environment name**: *(leave blank — `.github/workflows/publish.yml` intentionally omits `environment:` on the `npm` job)*
3. Save the Trusted Publisher configuration.
   > Note: `.github/workflows/publish.yml` uses Node `24` (npm `>= 11.5.1`) with `permissions: { id-token: write, contents: read }` and performs native OIDC provenance publishing via `npm publish --provenance --access public`.

### Release Checklist (Staggered `main` → Tag Order)
For each release (e.g. `0.4.1`), bump the version across:
- `pyproject.toml` (`version = "0.4.1"`) and refresh `uv.lock` (`uv lock`)
- `src/toolbox24_mcp/__init__.py` (`__version__ = "0.4.1"`)
- `scripts/catalog_postprocess.py` (`SCHEMA_VERSION = "0.4.1"`)
- `packages/npm/package.json` (`"version": "0.4.1"`) and `packages/npm/bin/toolbox24-mcp.mjs`
- `server.json` (`"version": "0.4.1"` at root and in both `packages[]` entries; `description` must be `<= 100` chars; `remotes[0].url` must be `https://www.toolbox24.org/mcp`)
- `Dockerfile` (`org.opencontainers.image.version="0.4.1"`)

Run `uv run python scripts/export_from_mysql.py --patch-sqlite` so `meta.catalog_sha256` and `meta.schema_version` are synchronized — `.github/workflows/ci.yml` and `.github/workflows/publish.yml` verify version parity, `server.json` length/endpoint constraints, `mcp-name` tokens, and built-wheel `catalog.sqlite` integrity before publishing.

1. Commit and push **`main` first** so `CI` and `Deploy MCP Bare-Metal` verify builds and update `https://www.toolbox24.org/mcp` to `0.4.1`:
   ```bash
   git push origin main
   ```
2. Once `CI` and `Deploy MCP Bare-Metal` are green, push the matching release tag (triggers PyPI → CDN propagation wait → npm → Official MCP Registry):
   ```bash
   git tag v0.4.1
   git push origin v0.4.1
   ```
3. Legacy subdomain note: configure a **`308 Permanent Redirect`** (not `301`/`302`, which downgrade `POST` to `GET`) from `https://mcp.toolbox24.org/*` → `https://www.toolbox24.org/$1` in Cloudflare or Nginx (see `deploy/nginx-mcp.conf`).

---

## Step C — Official MCP Registry (`org.toolbox24/mcp`)

The root `server.json` conforms to `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json` and declares both `@toolbox24/mcp` (`npm`) and `toolbox24-mcp` (`pypi`), matching:
- `<!-- mcp-name: org.toolbox24/mcp -->` in `README.md`
- `<!-- mcp-name: org.toolbox24/mcp -->` in `packages/npm/README.md`
- `"mcpName": "org.toolbox24/mcp"` in `packages/npm/package.json`

When a `v*` tag is pushed, the `mcp-registry` job in `.github/workflows/publish.yml` waits for both PyPI and npm to serve the tagged version, authenticates via DNS (`MCP_REGISTRY_PRIVATE_KEY` secret), and runs `mcp-publisher publish`.

---

## Step D — Smithery (`smithery.ai`)

1. Sign in at `https://smithery.ai` with your GitHub account.
2. Click **Deploy / Add Server** and connect repository **`xhashanu/toolbox24-mcp`**.
3. Smithery reads `smithery.yaml` from the repository root.

---

## Step E — Docker MCP Catalog (`docker/mcp-registry`)

A ready-to-submit server definition is stored at `registry/docker-mcp-registry/servers/toolbox24/server.yaml`.

1. Commit and push all changes to `main`, then copy the 40-character commit SHA (`git rev-parse HEAD`).
2. Fork and clone `https://github.com/docker/mcp-registry`, copy `registry/docker-mcp-registry/servers/toolbox24/server.yaml` into `servers/toolbox24/server.yaml`, and replace `<COMMIT_SHA>`.
3. Validate with `task validate` and `task build -- --tools toolbox24`, then open a PR against `docker/mcp-registry`.

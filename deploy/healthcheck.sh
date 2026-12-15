#!/usr/bin/env bash
# Post-deploy healthcheck for bare-metal toolbox24-mcp (loopback 127.0.0.1:8765)

set -euo pipefail

MCP_HOST="${MCP_HOST:-127.0.0.1}"
MCP_PORT="${MCP_PORT:-8765}"
BASE_URL="http://${MCP_HOST}:${MCP_PORT}"
MAX_ATTEMPTS="${MCP_HEALTH_ATTEMPTS:-15}"

echo "[INFO] Waiting for toolbox24-mcp at ${BASE_URL}/health..."
healthy=0
for i in $(seq 1 "${MAX_ATTEMPTS}"); do
    if curl -fsS --max-time 3 "${BASE_URL}/health" >/dev/null 2>&1; then
        healthy=1
        break
    fi
    sleep 1
done

if [[ "${healthy}" -ne 1 ]]; then
    echo "[ERROR] ${BASE_URL}/health did not become healthy after ${MAX_ATTEMPTS}s" >&2
    exit 1
fi

echo "[INFO] Verifying Streamable HTTP MCP initialize handshake..."
INIT_RESP="$(curl -fsS --max-time 5 -X POST "${BASE_URL}/mcp" \
    -H "Content-Type: application/json" \
    -H "Accept: application/json, text/event-stream" \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"deploy-healthcheck","version":"1.0"}}}')"

if ! printf '%s' "${INIT_RESP}" | grep -q '"serverInfo"'; then
    echo "[ERROR] MCP initialize response missing serverInfo: ${INIT_RESP}" >&2
    exit 1
fi

echo "[INFO] toolbox24-mcp healthcheck passed (${BASE_URL})."

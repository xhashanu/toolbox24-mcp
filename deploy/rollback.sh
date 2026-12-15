#!/usr/bin/env bash
# ToolBox24 MCP Bare-Metal Rollback Script
# Usage:
#   bash deploy/rollback.sh              # Roll back to .last_good_sha
#   bash deploy/rollback.sh <commit_sha> # Roll back to specific commit

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${MCP_APP_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
SERVICE_NAME="${MCP_SERVICE_NAME:-toolbox24-mcp}"
VENV_DIR="${MCP_VENV_DIR:-${APP_DIR}/.venv}"
UV_BIN="${UV_BIN:-}"
if [[ -z "${UV_BIN}" ]]; then
    for cand in "$(command -v uv || true)" "/usr/local/bin/uv" "${HOME:-/root}/.local/bin/uv" "${HOME:-/root}/.cargo/bin/uv"; do
        if [[ -n "${cand}" && -x "${cand}" ]]; then
            UV_BIN="${cand}"
            break
        fi
    done
    UV_BIN="${UV_BIN:-/usr/local/bin/uv}"
fi
LAST_GOOD_FILE="${SCRIPT_DIR}/.last_good_sha"

TARGET_SHA="${1:-}"
if [[ -z "${TARGET_SHA}" ]]; then
    if [[ -f "${LAST_GOOD_FILE}" ]]; then
        TARGET_SHA="$(tr -d '[:space:]' < "${LAST_GOOD_FILE}")"
    else
        echo "[ERROR] No target SHA provided and ${LAST_GOOD_FILE} not found." >&2
        exit 1
    fi
fi

echo "[INFO] Rolling back toolbox24-mcp in ${APP_DIR} to ${TARGET_SHA}..."
cd "${APP_DIR}"
git -c "safe.directory=${APP_DIR}" reset --hard "${TARGET_SHA}"

"${UV_BIN}" pip install --python "${VENV_DIR}/bin/python" --upgrade ".[hosted]"

if [[ "$(id -u)" -eq 0 ]]; then
    systemctl restart "${SERVICE_NAME}"
else
    sudo -n systemctl restart "${SERVICE_NAME}"
fi

bash "${SCRIPT_DIR}/healthcheck.sh"
echo "[INFO] Rollback to ${TARGET_SHA} completed and verified."

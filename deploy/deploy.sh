#!/usr/bin/env bash
# ToolBox24 MCP Bare-Metal Deployment Script (uv + systemd)
# Usage:
#   bash deploy/deploy.sh               # Fetch & reset to origin/main
#   bash deploy/deploy.sh --rev <sha>   # Deploy specific commit/ref

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${MCP_APP_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
GIT_REMOTE="${MCP_GIT_REMOTE:-origin}"
DEPLOY_BRANCH="${MCP_DEPLOY_BRANCH:-main}"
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
LOG_DIR="${SCRIPT_DIR}/logs"
LOCK_FILE="/tmp/toolbox24-mcp-deploy.lock"
LAST_GOOD_FILE="${SCRIPT_DIR}/.last_good_sha"
HISTORY_FILE="${SCRIPT_DIR}/.deploy_history"
AUTO_ROLLBACK_ON_FAIL="${MCP_AUTO_ROLLBACK_ON_FAIL:-1}"
KEEP_DEPLOY_HISTORY="${MCP_KEEP_DEPLOY_HISTORY:-20}"

mkdir -p "${LOG_DIR}"

if command -v flock >/dev/null 2>&1; then
    exec 9>"${LOCK_FILE}"
    if ! flock -n 9; then
        echo "[ERROR] Another toolbox24-mcp deployment is already in progress (${LOCK_FILE})." >&2
        exit 1
    fi
fi

TARGET_REV=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --rev)
            TARGET_REV="${2:-}"
            shift 2
            ;;
        *)
            echo "[ERROR] Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

exec > >(tee -a "${LOG_DIR}/deploy.log") 2>&1

log_info()  { printf '[%s] [INFO] %s\n'  "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"; }
log_warn()  { printf '[%s] [WARN] %s\n'  "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }
log_error() { printf '[%s] [ERROR] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }

log_info "=== Starting toolbox24-mcp bare-metal deploy (dir=${APP_DIR}, branch=${DEPLOY_BRANCH}) ==="

cd "${APP_DIR}"

PREV_SHA=""
if git -c "safe.directory=${APP_DIR}" rev-parse --verify HEAD >/dev/null 2>&1; then
    PREV_SHA="$(git -c "safe.directory=${APP_DIR}" rev-parse HEAD)"
fi

log_info "Fetching ${GIT_REMOTE}/${DEPLOY_BRANCH}..."
git -c "safe.directory=${APP_DIR}" fetch --prune "${GIT_REMOTE}" "${DEPLOY_BRANCH}"
REV_TO_CHECKOUT="${TARGET_REV:-${GIT_REMOTE}/${DEPLOY_BRANCH}}"
git -c "safe.directory=${APP_DIR}" reset --hard "${REV_TO_CHECKOUT}"
NEW_SHA="$(git -c "safe.directory=${APP_DIR}" rev-parse HEAD)"
log_info "Checked out revision: ${NEW_SHA} (previous: ${PREV_SHA:-none})"

if [[ ! -x "${UV_BIN}" ]]; then
    log_error "uv binary not found at ${UV_BIN}. Run sudo bash deploy/bootstrap-baremetal.sh first."
    exit 1
fi

if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
    log_info "Creating virtual environment at ${VENV_DIR}..."
    "${UV_BIN}" venv "${VENV_DIR}" --python 3.12
fi

log_info "Installing toolbox24-mcp[hosted] into ${VENV_DIR}..."
"${UV_BIN}" pip install --python "${VENV_DIR}/bin/python" --upgrade ".[hosted]"

log_info "Restarting systemd service ${SERVICE_NAME}..."
if [[ "$(id -u)" -eq 0 ]]; then
    systemctl restart "${SERVICE_NAME}"
else
    sudo -n systemctl restart "${SERVICE_NAME}"
fi

if [[ -f "${SCRIPT_DIR}/healthcheck.sh" ]]; then
    if ! bash "${SCRIPT_DIR}/healthcheck.sh"; then
        log_error "Post-deploy healthcheck failed!"
        if [[ "${AUTO_ROLLBACK_ON_FAIL}" == "1" && -n "${PREV_SHA}" && "${PREV_SHA}" != "${NEW_SHA}" ]]; then
            log_warn "Initiating automatic rollback to ${PREV_SHA}..."
            bash "${SCRIPT_DIR}/rollback.sh" "${PREV_SHA}"
        fi
        exit 1
    fi
fi

if [[ -n "${PREV_SHA}" && "${PREV_SHA}" != "${NEW_SHA}" ]]; then
    printf '%s\n' "${PREV_SHA}" > "${LAST_GOOD_FILE}"
fi

printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "${NEW_SHA}" >> "${HISTORY_FILE}"
tail -n "${KEEP_DEPLOY_HISTORY}" "${HISTORY_FILE}" > "${HISTORY_FILE}.tmp" && mv "${HISTORY_FILE}.tmp" "${HISTORY_FILE}"

log_info "=== toolbox24-mcp deployment completed cleanly at ${NEW_SHA} ==="

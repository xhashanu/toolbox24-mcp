#!/usr/bin/env bash
# One-Time Idempotent Bare-Metal Provisioner for toolbox24-mcp (uv + systemd)
# Run as root on the VPS: sudo bash /opt/toolbox24-mcp/deploy/bootstrap-baremetal.sh

set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
    echo "ERROR: Please run as root: sudo bash deploy/bootstrap-baremetal.sh" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${MCP_APP_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
DIR_OWNER="$(stat -c '%U' "${APP_DIR}")"
DIR_GROUP="$(stat -c '%G' "${APP_DIR}")"
if [[ "${APP_DIR}" == /home/* && "${DIR_OWNER}" != "root" ]]; then
    DEFAULT_USER="${DIR_OWNER}"
    DEFAULT_GROUP="${DIR_GROUP}"
else
    DEFAULT_USER="deploy"
    DEFAULT_GROUP="www-data"
fi
DEPLOY_USER="${MCP_DEPLOY_USER:-${DEFAULT_USER}}"
WEB_USER="${MCP_WEB_USER:-${DEFAULT_USER}}"
WEB_GROUP="${MCP_WEB_GROUP:-${DEFAULT_GROUP}}"
VENV_DIR="${APP_DIR}/.venv"

echo "[INFO] Bootstrapping toolbox24-mcp bare-metal service in ${APP_DIR}..."

# 1. Install uv globally if missing
if ! command -v uv >/dev/null 2>&1 && [[ ! -x /usr/local/bin/uv ]]; then
    echo "[INFO] Installing uv into /usr/local/bin..."
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
fi
UV_BIN="$(command -v uv || echo /usr/local/bin/uv)"

# 2. Ensure deploy user exists
if ! id -u "${DEPLOY_USER}" >/dev/null 2>&1; then
    useradd --system --create-home --shell /bin/bash "${DEPLOY_USER}"
    echo "[INFO] Created deploy user: ${DEPLOY_USER}"
fi
usermod -aG "${WEB_GROUP}" "${DEPLOY_USER}" || true

# 3. Prepare directory, permissions, and git safe.directory
mkdir -p "${SCRIPT_DIR}/logs"
chmod +x "${SCRIPT_DIR}/"*.sh
git config --system --add safe.directory "${APP_DIR}" || true

# 4. Create isolated uv virtualenv and install hosted extras
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
    "${UV_BIN}" venv "${VENV_DIR}" --python 3.12
fi
"${UV_BIN}" pip install --python "${VENV_DIR}/bin/python" --upgrade "${APP_DIR}[hosted]"

chown -R "${DEPLOY_USER}:${WEB_GROUP}" "${APP_DIR}"
chmod -R g+rX "${APP_DIR}"

# 5. Install systemd unit
sed -e "s|/opt/toolbox24-mcp|${APP_DIR}|g" \
    -e "s|User=www-data|User=${WEB_USER}|g" \
    -e "s|Group=www-data|Group=${WEB_GROUP}|g" \
    "${SCRIPT_DIR}/systemd/toolbox24-mcp.service" > /etc/systemd/system/toolbox24-mcp.service

# 6. Install least-privilege sudoers rule for deploy user
sed -e "s|^deploy |${DEPLOY_USER} |g" \
    "${SCRIPT_DIR}/sudoers/toolbox24-mcp-deploy" > /etc/sudoers.d/toolbox24-mcp-deploy
chmod 0440 /etc/sudoers.d/toolbox24-mcp-deploy
visudo -cf /etc/sudoers.d/toolbox24-mcp-deploy

# 7. Enable, start, and verify
systemctl daemon-reload
systemctl enable --now toolbox24-mcp
systemctl restart toolbox24-mcp

bash "${SCRIPT_DIR}/healthcheck.sh"
echo "[INFO] toolbox24-mcp bare-metal bootstrap complete!"

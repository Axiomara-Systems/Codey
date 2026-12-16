#!/usr/bin/env bash
# Start Codey HTTP server as the codey user
# This ensures proper isolation from the main system
#
# Usage: sudo ./start_codey_secure.sh [port]

set -e

PORT="${1:-8000}"
HOST="${2:-0.0.0.0}"
CODEY_USER="codey"
CODEY_HOME="/home/codey"
CODEY_WORKSPACES_DIR="${CODEY_HOME}/workspaces"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "============================================"
echo "Codey Secure Startup"
echo "============================================"
echo ""
echo "Configuration:"
echo "  User:              ${CODEY_USER}"
echo "  Home:              ${CODEY_HOME}"
echo "  Workspaces:        ${CODEY_WORKSPACES_DIR}"
echo "  Project Root:      ${PROJECT_ROOT}"
echo "  Listen:            ${HOST}:${PORT}"
echo ""

# Must run as root to switch users
if [ "$(id -u)" != "0" ]; then
    echo "ERROR: This script must be run as root (sudo)"
    echo "Usage: sudo ./start_codey_secure.sh"
    exit 1
fi

# Ensure codey user exists
if ! id "${CODEY_USER}" &>/dev/null; then
    echo "Creating ${CODEY_USER} user..."
    useradd -m -s /bin/bash -d "${CODEY_HOME}" "${CODEY_USER}"
fi

# Create workspaces directory
echo "Setting up workspace directory..."
mkdir -p "${CODEY_WORKSPACES_DIR}"
chown "${CODEY_USER}:${CODEY_USER}" "${CODEY_WORKSPACES_DIR}"
chmod 700 "${CODEY_WORKSPACES_DIR}"

# Ensure codey user can read project files (for imports)
# Codey will clone repos into his own workspace, but needs to read source code
echo "Setting up project access..."
if [ -d "${PROJECT_ROOT}" ]; then
    # Give codey user read access to project
    chmod -R a+rX "${PROJECT_ROOT}" 2>/dev/null || true
fi

# Check Docker access for codey user
echo "Checking Docker access..."
if [ -S /var/run/docker.sock ]; then
    # Add codey to docker group if socket exists
    DOCKER_GID=$(stat -c '%g' /var/run/docker.sock 2>/dev/null || echo "999")
    if ! groups "${CODEY_USER}" | grep -q docker; then
        usermod -aG docker "${CODEY_USER}" 2>/dev/null || true
        echo "  Added ${CODEY_USER} to docker group (GID ${DOCKER_GID})"
    else
        echo "  ${CODEY_USER} already in docker group"
    fi
else
    echo "  WARNING: Docker socket not found - sandbox execution disabled"
fi

# Set up environment
cat > "${CODEY_HOME}/.codey_env" << EOF
# Codey environment
export CODEY_USER=${CODEY_USER}
export CODEY_HOME=${CODEY_HOME}
export CODEY_WORKSPACES_DIR=${CODEY_WORKSPACES_DIR}
export PYTHONPATH=${PROJECT_ROOT}/src
export PATH=${CODEY_HOME}/.local/bin:\$PATH
EOF

chown "${CODEY_USER}:${CODEY_USER}" "${CODEY_HOME}/.codey_env"
chmod 600 "${CODEY_HOME}/.codey_env"

echo ""
echo "Starting Codey server as ${CODEY_USER}..."
echo "============================================"
echo ""

# Run Codey as the codey user
sudo -u "${CODEY_USER}" bash -c "
    set -e
    source ${CODEY_HOME}/.codey_env
    cd ${PROJECT_ROOT}
    
    echo 'Environment:'
    echo '  WORKSPACES_DIR: \${CODEY_WORKSPACES_DIR}'
    echo '  PYTHONPATH: \${PYTHONPATH}'
    echo ''
    
    # Install dependencies if needed
    if ! python3 -c 'import fastapi' 2>/dev/null; then
        echo 'Installing Python dependencies...'
        pip3 install --user fastapi uvicorn python-multipart
    fi
    
    # Start the server
    echo 'Starting Codey HTTP server...'
    exec python3 -m uvicorn codey.api_ui:app --host ${HOST} --port ${PORT}
" &

CODEY_PID=$!
echo ""
echo "Codey started with PID ${CODEY_PID}"
echo ""
echo "Server will be available at:"
echo "  - Health:    http://${HOST}:${PORT}/health"
echo "  - Dashboard: http://${HOST}:${PORT}/dashboard"
echo "  - Tasks API: http://${HOST}:${PORT}/tasks"
echo ""
echo "Workspaces will be cloned to:"
echo "  ${CODEY_WORKSPACES_DIR}/"
echo ""
echo "Press Ctrl+C to stop all Codey processes"
echo "============================================"

# Wait for Codey to start
sleep 3

# Check if running
if kill -0 ${CODEY_PID} 2>/dev/null; then
    echo "✓ Codey is running"
else
    echo "✗ Codey failed to start"
    exit 1
fi

# Keep script running
wait ${CODEY_PID}

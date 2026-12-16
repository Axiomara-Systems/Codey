#!/usr/bin/env bash
# Start Codey HTTP server for Orty integration
# Usage: ./start_codey_server.sh [port]

set -e

PORT="${1:-8000}"
HOST="${2:-0.0.0.0}"

echo "Starting Codey HTTP server on ${HOST}:${PORT}"
echo "================================================"

# Add src/ to Python path so codey/cody modules can be found
export PYTHONPATH="$(pwd)/src:${PYTHONPATH:-}"

# Check if virtual environment exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
elif [ -d "../.venv" ]; then
    source ../.venv/bin/activate
fi

# Check if dependencies are installed
if ! python -c "import fastapi" 2>/dev/null; then
    echo "Installing dependencies..."
    pip install -q fastapi uvicorn
fi

# Start the server
echo ""
echo "Codey API will be available at:"
echo "  - Health check: http://${HOST}:${PORT}/health"
echo "  - Dashboard:    http://${HOST}:${PORT}/dashboard"
echo "  - Tasks API:    http://${HOST}:${PORT}/tasks"
echo ""
echo "Press Ctrl+C to stop"
echo "================================================"
echo ""

python -m uvicorn codey.api_ui:app --host "${HOST}" --port "${PORT}" --reload

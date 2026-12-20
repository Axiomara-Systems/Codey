#!/usr/bin/env bash
# Run the Codey API as the codey user on localhost only. Orty reaches it at http://127.0.0.1:8000.
set -euo pipefail
cd /home/codey/workspaces/Codey
export PATH=/home/codey/venv/bin:$PATH
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
export CODY_OLLAMA_PRIMARY_TIMEOUT_SECONDS="${CODY_OLLAMA_PRIMARY_TIMEOUT_SECONDS:-180}"
exec python -m uvicorn cody.api_ui:app --host 127.0.0.1 --port 8000

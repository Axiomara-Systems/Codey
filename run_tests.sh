#!/usr/bin/env bash
# Run all unit tests for Codey

set -e

echo "========================================"
echo "  Codey Unit Tests"
echo "========================================"
echo ""

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cd "$REPO_ROOT"
pytest -q

echo ""
echo "========================================"
echo "  All tests completed!"
echo "========================================"

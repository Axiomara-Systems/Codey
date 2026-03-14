#!/usr/bin/env python
import os
import sys

ROOT = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ROOT, "src"))

# Try imports
print("Testing imports...")
try:
    from codey import api_ui, tcp_server, llm, config, memory, sandbox, status
    print("  codey.* imports: OK")
except Exception as e:
    print(f"  codey.* imports: FAILED - {e}")

try:
    from cody import api_ui as legacy_api_ui
    print("  cody.* compatibility imports: OK")
except Exception as e:
    print(f"  cody.* compatibility imports: FAILED - {e}")

# Run tests
print("\nRunning tests...")
import pytest

result_code = pytest.main(["-q"])

# Summary
print(f"\n{'='*60}")
print(f"Success: {result_code == 0}")
raise SystemExit(result_code)

"""Pytest path bootstrap for fresh-clone development."""

from pathlib import Path
import os
import sys
import tempfile


SRC_PATH = Path(__file__).resolve().parent / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))


# Keep tests off the real workspace folders: per-task clones and reference repos go to a temp dir.
_TEST_ROOT = tempfile.mkdtemp(prefix="codey-tests-")
os.environ.setdefault("CODEY_SOURCES_DIR", _TEST_ROOT)
os.environ.setdefault("CODEY_WORKSPACES_DIR", os.path.join(_TEST_ROOT, "tasks"))
os.environ.setdefault("CODEY_EPISODES_PATH", os.path.join(_TEST_ROOT, "episodes.db"))

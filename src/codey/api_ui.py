"""Canonical Codey web/API entrypoint with backward-compatible implementation."""

from cody.api_ui import *  # noqa: F401,F403
from cody.api_ui import main as main


if __name__ == "__main__":
    main()

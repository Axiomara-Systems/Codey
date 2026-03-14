"""Canonical Codey TCP entrypoint with backward-compatible implementation."""

from cody.tcp_server import *  # noqa: F401,F403
from cody.tcp_server import main as main


if __name__ == "__main__":
    main()

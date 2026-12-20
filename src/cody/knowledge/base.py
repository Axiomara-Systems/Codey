"""The set of repositories Codey keeps knowledge about (one index database each)."""

from __future__ import annotations

import os
from pathlib import Path

from .index import RepoIndex


def repos_from_env(env=os.environ) -> dict[str, str]:
    """CODEY_KNOWLEDGE_REPOS="alfred=/path/a,orty=/path/o" -> {"alfred": "/path/a", ...}"""
    out: dict[str, str] = {}
    for part in str(env.get("CODEY_KNOWLEDGE_REPOS", "")).split(","):
        name, sep, path = part.partition("=")
        if sep and name.strip() and path.strip():
            out[name.strip()] = path.strip()
    return out


class KnowledgeBase:
    def __init__(self, repos: dict[str, str], base_dir: Path | str):
        self.repos = dict(repos)
        self.base_dir = Path(base_dir)
        self._open: dict[str, RepoIndex] = {}

    def names(self) -> list[str]:
        return sorted(self.repos)

    def index(self, name: str) -> RepoIndex:
        if name not in self.repos:
            raise KeyError(name)
        if name not in self._open:
            self._open[name] = RepoIndex(self.repos[name], self.base_dir / f"{name}.db")
        return self._open[name]

    def refresh_all(self) -> dict:
        report: dict = {"repos": len(self.repos)}
        for name in self.names():
            try:
                report[name] = self.index(name).refresh().to_dict()
            except Exception as exc:  # one broken repo must not stop the others
                report[name] = {"error": f"{type(exc).__name__}: {exc}"}
        return report

    def stats(self) -> dict:
        return {name: self.index(name).stats() for name in self.names()}

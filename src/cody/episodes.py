"""Codey's episodic memory: what happened on each attempt, and what it taught.

Every patch-agent attempt, whether it succeeds, gives up or runs out of steps, leaves an episode: the report, what
the agent looked at and changed, how it ended, and a few lines of lessons in the agent's own words.  When
verification later judges the patch, the verdict is added to the same episode, so a near miss (a patch that
compiled but proved nothing) is remembered as a near miss.  A new attempt on a similar report is shown the
closest earlier episodes before it starts.

One SQLite file with full-text search, outside any repository.  Nothing here can fail an attempt: every public
call swallows its own errors and returns an empty result.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Optional

from .config import DEFAULT_SETTINGS

logger = logging.getLogger(__name__)

WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]{3,}")
STOP = {"this", "that", "with", "from", "have", "does", "when", "what", "then", "there", "their", "alfred", "bug",
        "report", "title", "button", "never", "about", "tap", "app"}
LESSON_CHARS = 700
RECALL_CHARS = 2600


def default_path() -> Path:
    override = os.environ.get("CODEY_EPISODES_PATH")
    return Path(override) if override else Path(DEFAULT_SETTINGS.task_store_path).parent / "episodes.db"


def kind_of(outcome: str, verdict: str = "") -> str:
    """success | near miss | failure, from how the attempt ended and how verification judged it."""
    if verdict == "verified":
        return "success"
    if verdict in ("no_regression", "unproven"):
        return "near miss"
    if verdict in ("regressed", "error"):
        return "failure"
    if outcome == "patches":
        return "near miss"          # a patch was written; verification has not spoken yet
    return "failure"


class EpisodeStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else default_path()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY, ts REAL, repo TEXT, task_id TEXT, title TEXT, report TEXT, outcome TEXT,
            verdict TEXT DEFAULT '', reason TEXT DEFAULT '', steps INTEGER, files_read TEXT, files_edited TEXT,
            lessons TEXT)""")
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(title, report, lessons, files)")
        return db

    def save(self, *, repo: str, task_id: str = "", title: str, report: str, outcome: str, steps: int,
             files_read: list[str], files_edited: list[str], lessons: str) -> Optional[int]:
        try:
            with self._connect() as db:
                cursor = db.execute(
                    "INSERT INTO episodes (ts, repo, task_id, title, report, outcome, steps, files_read, files_edited, lessons)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (time.time(), repo, task_id, title, report[:4000], outcome, steps,
                     "\n".join(files_read), "\n".join(files_edited), lessons))
                db.execute("INSERT INTO episodes_fts (rowid, title, report, lessons, files) VALUES (?,?,?,?,?)",
                           (cursor.lastrowid, title, report[:4000], lessons, "\n".join(files_read + files_edited)))
                return cursor.lastrowid
        except Exception as exc:
            logger.warning(f"Could not save the episode: {exc}")
            return None

    def set_verdict(self, task_id: str, verdict: str, reason: str = "") -> int:
        """Attach the verification verdict to the latest episode of a task.  Returns how many rows changed."""
        if not task_id:
            return 0
        try:
            with self._connect() as db:
                row = db.execute("SELECT id FROM episodes WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
                if not row:
                    return 0
                db.execute("UPDATE episodes SET verdict=?, reason=? WHERE id=?", (verdict, reason[:500], row["id"]))
                return 1
        except Exception as exc:
            logger.warning(f"Could not record the verdict: {exc}")
            return 0

    def recall(self, repo: str, title: str, report: str, limit: int = 3) -> list[dict]:
        """The closest earlier episodes in this repository for a report, best first."""
        words = []
        for word in WORD.findall(f"{title} {report}"):
            if word.lower() not in STOP and word.lower() not in words:
                words.append(word.lower())
        if not words:
            return []
        query = " OR ".join(f'"{w}"' for w in words[:30])
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT e.* FROM episodes_fts f JOIN episodes e ON e.id = f.rowid "
                    "WHERE episodes_fts MATCH ? AND e.repo = ? ORDER BY bm25(episodes_fts) LIMIT ?",
                    (query, repo, limit)).fetchall()
                return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning(f"Could not recall episodes: {exc}")
            return []


def render(episodes: list[dict]) -> str:
    """The text shown to the agent before a new attempt."""
    lines = []
    for e in episodes:
        kind = kind_of(e.get("outcome", ""), e.get("verdict", ""))
        verdict = f", verification: {e['verdict']}" if e.get("verdict") else ""
        edited = e["files_edited"].replace("\n", ", ") if e.get("files_edited") else "none"
        lines.append(f"- {e['title']!r} ({kind}; {e['outcome']}{verdict}; files changed: {edited})\n  "
                     + (e.get("lessons") or "").strip().replace("\n", "\n  ")[:LESSON_CHARS])
    return "\n".join(lines)[:RECALL_CHARS]

"""Codey's own repository index: files, symbols, import edges, durable notes.

Design follows the same ideas as other deterministic indexers (incremental
refresh, stale detection, per-file caps, fail-quiet parsing, import edges with
resolution status) but is self-contained: SQLite plus tree-sitter, nothing from
any other program.  One database per repository.

Notes are durable: they live in their own table and are never touched by a
refresh or a rebuild of the symbol tables.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from . import languages

SCHEMA_VERSION = 2
MAX_FILE_BYTES = 1_000_000

EXCLUDED_DIRS = frozenset({
    ".git", ".hg", ".svn", "__pycache__", ".venv", "venv", "node_modules",
    "build", "dist", ".gradle", ".idea", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".tox", ".cxx", ".glm-index", ".cody-index", "data",
})

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, language TEXT NOT NULL, size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL, sha1 TEXT NOT NULL, package TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', indexed_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, name TEXT NOT NULL,
    kind TEXT NOT NULL, scope TEXT NOT NULL, start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL, signature TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_path ON symbols(path);
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, target TEXT NOT NULL,
    line INTEGER NOT NULL, quoted INTEGER NOT NULL DEFAULT 0,
    resolved_path TEXT, status TEXT NOT NULL DEFAULT 'unresolved');
CREATE INDEX IF NOT EXISTS idx_imports_path ON imports(path);
CREATE INDEX IF NOT EXISTS idx_imports_resolved ON imports(resolved_path);
CREATE TABLE IF NOT EXISTS supertypes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, name TEXT NOT NULL, supertype TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_supertypes_super ON supertypes(supertype);
CREATE INDEX IF NOT EXISTS idx_supertypes_path ON supertypes(path);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, body TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '', symbol TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_notes_path ON notes(path);
"""


class _Locked:
    """One connection shared by the API threads and the loop thread; calls are serialised."""

    def __init__(self, conn):
        self._conn = conn
        self._lock = threading.RLock()

    def execute(self, *a, **k):
        with self._lock:
            return self._materialise(self._conn.execute(*a, **k))

    @staticmethod
    def _materialise(cur):
        rows = cur.fetchall() if cur.description else []
        return _Rows(rows, cur.rowcount, cur.lastrowid)

    def executemany(self, *a, **k):
        with self._lock:
            self._conn.executemany(*a, **k)

    def executescript(self, *a, **k):
        with self._lock:
            self._conn.executescript(*a, **k)

    def commit(self):
        with self._lock:
            self._conn.commit()

    def close(self):
        with self._lock:
            self._conn.close()

    def __getattr__(self, name):
        return getattr(self._conn, name)

    @property
    def row_factory(self):
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._conn.row_factory = value


class _Rows(list):
    def __init__(self, rows, rowcount, lastrowid):
        super().__init__(rows)
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


@dataclass
class RefreshResult:
    added: int = 0
    changed: int = 0
    removed: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"added": self.added, "changed": self.changed, "removed": self.removed,
                "unchanged": self.unchanged, "skipped": self.skipped, "errors": self.errors}


class RepoIndex:
    def __init__(self, root: Path | str, db_path: Path | str, *, read_only: bool = False):
        self.root = Path(root).resolve()
        self.db_path = Path(db_path)
        self.read_only = read_only
        if read_only:
            self._db = _Locked(sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, check_same_thread=False))
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._db = _Locked(sqlite3.connect(self.db_path, check_same_thread=False))
            self._db.executescript(_SCHEMA)
            stored = self._db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if stored is not None and int(stored[0]) < SCHEMA_VERSION:
                # an older index lacks what this version extracts: make every file look changed once
                self._db.execute("UPDATE files SET sha1='', mtime_ns=-1")
            self._db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)",
                             (str(SCHEMA_VERSION),))
            self._db.commit()
        self._db.row_factory = sqlite3.Row

    def close(self) -> None:
        self._db.close()

    # ------------------------------------------------------------ scanning

    def _scan(self) -> dict[str, os.stat_result]:
        found: dict[str, os.stat_result] = {}
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
            for name in filenames:
                rel = os.path.relpath(os.path.join(dirpath, name), self.root).replace(os.sep, "/")
                if languages.spec_for(rel) is None:
                    continue
                try:
                    found[rel] = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
        return found

    def stale_paths(self) -> list[str]:
        """Paths whose on-disk size/mtime differ from the index, plus new and removed ones."""
        known = {r["path"]: (r["size"], r["mtime_ns"]) for r in
                 self._db.execute("SELECT path,size,mtime_ns FROM files")}
        disk = self._scan()
        stale = [p for p, st in disk.items() if known.get(p) != (st.st_size, st.st_mtime_ns)]
        stale += [p for p in known if p not in disk]
        return sorted(stale)

    def is_stale(self) -> bool:
        return bool(self.stale_paths())

    # ------------------------------------------------------------- refresh

    def refresh(self) -> RefreshResult:
        if self.read_only:
            raise PermissionError("index opened read-only")
        result = RefreshResult()
        disk = self._scan()
        known = {r["path"]: r for r in self._db.execute("SELECT * FROM files")}

        for path in [p for p in known if p not in disk]:
            self._drop_file(path)
            result.removed += 1

        for path, st in disk.items():
            row = known.get(path)
            if row is not None and (row["size"], row["mtime_ns"]) == (st.st_size, st.st_mtime_ns):
                result.unchanged += 1
                continue
            outcome = self._index_file(path, st, row)
            if outcome == "unchanged":
                result.unchanged += 1
            elif outcome == "skipped":
                result.skipped += 1
            elif row is None:
                result.added += 1
            else:
                result.changed += 1
            if outcome == "error":
                result.errors.append(path)

        self._resolve_imports(set(disk))
        self._db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('last_refresh',?)",
                         (str(time.time()),))
        self._db.commit()
        return result

    def _drop_file(self, path: str) -> None:
        for table in ("symbols", "imports", "supertypes", "files"):
            self._db.execute(f"DELETE FROM {table} WHERE path=?", (path,))

    def _index_file(self, path: str, st: os.stat_result, row) -> str:
        spec = languages.spec_for(path)
        now = time.time()

        def record(status: str, reason: str, sha1: str = "", package: str = "") -> None:
            self._db.execute(
                "INSERT OR REPLACE INTO files(path,language,size,mtime_ns,sha1,package,status,reason,indexed_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (path, spec.name, st.st_size, st.st_mtime_ns, sha1, package, status, reason, now))

        if st.st_size > MAX_FILE_BYTES:
            self._drop_file(path)
            record("skipped", "file too large")
            return "skipped"
        try:
            source = (self.root / path).read_bytes()
        except OSError as exc:
            self._drop_file(path)
            record("skipped", f"unreadable: {exc.__class__.__name__}")
            return "error"
        sha1 = hashlib.sha1(source).hexdigest()
        if row is not None and row["sha1"] == sha1 and row["status"] == "ok":
            # touched but identical: refresh the stat so it is not stale again
            record("ok", row["reason"], sha1, row["package"])
            return "unchanged"
        try:
            extraction = languages.extract(spec, source)
        except Exception as exc:  # a parser bug must never break a refresh
            self._drop_file(path)
            record("skipped", f"parse failed: {exc.__class__.__name__}", sha1)
            return "error"
        self._db.execute("DELETE FROM symbols WHERE path=?", (path,))
        self._db.execute("DELETE FROM imports WHERE path=?", (path,))
        self._db.execute("DELETE FROM supertypes WHERE path=?", (path,))
        if extraction is None:
            record("skipped", f"no {spec.name} grammar installed", sha1)
            return "skipped"
        self._db.executemany(
            "INSERT INTO symbols(path,name,kind,scope,start_line,end_line,signature) VALUES(?,?,?,?,?,?,?)",
            [(path, s.name, s.kind, s.scope, s.start_line, s.end_line, s.signature)
             for s in extraction.symbols])
        self._db.executemany(
            "INSERT INTO imports(path,target,line,quoted) VALUES(?,?,?,?)",
            [(path, i.target, i.line, int(i.quoted)) for i in extraction.imports])
        try:
            pairs = languages.supertypes(spec.name, source.decode("utf-8", errors="replace"), extraction.symbols)
        except Exception:  # the relation is a bonus; never fail a file for it
            pairs = []
        self._db.executemany("INSERT INTO supertypes(path,name,supertype) VALUES(?,?,?)",
                             [(path, child, parent) for child, parent in pairs])
        reason = ""
        if extraction.truncated:
            reason = "truncated (node cap)"
        elif extraction.had_errors:
            reason = "parsed with syntax errors"
        record("ok", reason, sha1, extraction.package)
        return "indexed"

    # ---------------------------------------------------- import resolution

    def _resolve_imports(self, known_paths: set[str]) -> None:
        files = {r["path"]: r for r in self._db.execute("SELECT path,language,package FROM files")}
        by_suffix: dict[str, list[str]] = {}
        for p in known_paths:
            by_suffix.setdefault(p.rsplit("/", 1)[-1], []).append(p)
        rows = self._db.execute("SELECT id,path,target,quoted FROM imports").fetchall()
        updates = []
        for row in rows:
            frow = files.get(row["path"])
            lang = frow["language"] if frow is not None else ""
            resolved, status = self._resolve_one(lang, row["path"], row["target"], bool(row["quoted"]),
                                                 known_paths, by_suffix)
            updates.append((resolved, status, row["id"]))
        self._db.executemany("UPDATE imports SET resolved_path=?, status=? WHERE id=?", updates)

    @staticmethod
    def _resolve_one(lang, src, target, quoted, known, by_name) -> tuple[Optional[str], str]:
        if lang == "python":
            leading = len(target) - len(target.lstrip("."))
            dotted = target.lstrip(".").replace(".", "/")
            bases = []
            if leading:
                base = src.rsplit("/", 1)[0] if "/" in src else ""
                for _ in range(leading - 1):
                    base = base.rsplit("/", 1)[0] if "/" in base else ""
                bases = [base]
            else:
                bases = ["", "src"]
            hits = []
            for base in bases:
                prefix = f"{base}/" if base else ""
                for cand in (f"{prefix}{dotted}.py", f"{prefix}{dotted}/__init__.py"):
                    if cand in known:
                        hits.append(cand)
            if len(hits) == 1:
                return hits[0], "resolved"
            if len(hits) > 1:
                return None, "ambiguous"
            return None, "unresolved" if leading else "external"
        if lang == "kotlin":
            tail = target.replace(".", "/")
            hits = [p for p in known if p.endswith(".kt") and (p[:-3].endswith("/" + tail) or p[:-3] == tail)]
            if not hits:  # import of a member: drop the last segment
                parent = tail.rsplit("/", 1)[0] if "/" in tail else ""
                hits = [p for p in known if parent and p.endswith(".kt") and p[:-3].endswith("/" + parent)]
            if len(hits) == 1:
                return hits[0], "resolved"
            return (None, "ambiguous") if hits else (None, "external")
        if lang == "cpp":
            if not quoted:
                return None, "external"
            local = f"{src.rsplit('/', 1)[0]}/{target}" if "/" in src else target
            if local in known:
                return local, "resolved"
            hits = [p for p in by_name.get(target.rsplit("/", 1)[-1], []) if p.endswith(target)]
            if len(hits) == 1:
                return hits[0], "resolved"
            return (None, "ambiguous") if hits else (None, "unresolved")
        return None, "external"

    # -------------------------------------------------------------- queries

    def find_symbol(self, name: str, kind: str = "") -> list[dict]:
        sql = "SELECT * FROM symbols WHERE name=?"
        args: list = [name]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        return [dict(r) for r in self._db.execute(sql + " ORDER BY path,start_line", args)]

    def search_symbols(self, text: str, limit: int = 50) -> list[dict]:
        like = f"%{text}%"
        return [dict(r) for r in self._db.execute(
            "SELECT * FROM symbols WHERE name LIKE ? ORDER BY length(name), path LIMIT ?", (like, limit))]

    def supertypes_of(self, name: str) -> list[str]:
        return [r["supertype"] for r in self._db.execute(
            "SELECT DISTINCT supertype FROM supertypes WHERE name=? ORDER BY supertype", (name,))]

    def implementers(self, name: str) -> list[dict]:
        """Classes that name this type as a supertype: [{name, path, kind}], source files first."""
        rows = self._db.execute(
            "SELECT DISTINCT s.name AS name, s.path AS path, y.kind AS kind FROM supertypes s "
            "LEFT JOIN symbols y ON y.path=s.path AND y.name=s.name AND y.kind IN ('class','interface','object') "
            "WHERE s.supertype=? ORDER BY s.path", (name,))
        return [dict(r) for r in rows]

    def symbols_for_file(self, path: str) -> list[dict]:
        return [dict(r) for r in self._db.execute(
            "SELECT * FROM symbols WHERE path=? ORDER BY start_line", (path,))]

    def symbol_at(self, path: str, line: int) -> list[dict]:
        """Symbols enclosing a line, innermost first."""
        return [dict(r) for r in self._db.execute(
            "SELECT * FROM symbols WHERE path=? AND start_line<=? AND end_line>=? "
            "ORDER BY (end_line-start_line) ASC", (path, line, line))]

    def imports_of(self, path: str) -> list[dict]:
        return [dict(r) for r in self._db.execute(
            "SELECT target,line,resolved_path,status FROM imports WHERE path=? ORDER BY line", (path,))]

    def importers_of(self, path: str) -> list[str]:
        return [r["path"] for r in self._db.execute(
            "SELECT DISTINCT path FROM imports WHERE resolved_path=? ORDER BY path", (path,))]

    def blast_radius(self, path: str, depth: int = 3) -> list[str]:
        """Files that (transitively) import this one: what a change here can affect."""
        seen: set[str] = set()
        frontier = [path]
        for _ in range(depth):
            nxt = []
            for p in frontier:
                for importer in self.importers_of(p):
                    if importer not in seen and importer != path:
                        seen.add(importer)
                        nxt.append(importer)
            frontier = nxt
        return sorted(seen)

    def file_info(self, path: str) -> Optional[dict]:
        row = self._db.execute("SELECT * FROM files WHERE path=?", (path,)).fetchone()
        return dict(row) if row else None

    def stats(self) -> dict:
        def one(sql):
            return self._db.execute(sql).fetchone()[0]
        by_status = {r[0]: r[1] for r in self._db.execute("SELECT status,count(*) FROM files GROUP BY status")}
        by_lang = {r[0]: r[1] for r in self._db.execute("SELECT language,count(*) FROM files GROUP BY language")}
        last = self._db.execute("SELECT value FROM meta WHERE key='last_refresh'").fetchone()
        return {"files": one("SELECT count(*) FROM files"), "symbols": one("SELECT count(*) FROM symbols"),
                "imports": one("SELECT count(*) FROM imports"), "notes": one("SELECT count(*) FROM notes"),
                "by_status": by_status, "by_language": by_lang,
                "last_refresh": float(last[0]) if last else None}

    # ---------------------------------------------------------------- notes

    def add_note(self, topic: str, body: str, *, path: str = "", symbol: str = "", source: str = "") -> int:
        if self.read_only:
            raise PermissionError("index opened read-only")
        if not topic.strip() or not body.strip():
            raise ValueError("note needs a topic and a body")
        cur = self._db.execute(
            "INSERT INTO notes(topic,body,path,symbol,source,created_at) VALUES(?,?,?,?,?,?)",
            (topic.strip(), body.strip(), path, symbol, source, time.time()))
        self._db.commit()
        return int(cur.lastrowid)

    def notes_for(self, *, path: str = "", symbol: str = "", topic: str = "", limit: int = 50) -> list[dict]:
        clauses, args = [], []
        if path:
            clauses.append("path=?"); args.append(path)
        if symbol:
            clauses.append("symbol=?"); args.append(symbol)
        if topic:
            clauses.append("topic LIKE ?"); args.append(f"%{topic}%")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return [dict(r) for r in self._db.execute(
            f"SELECT * FROM notes {where} ORDER BY created_at DESC LIMIT ?", (*args, limit))]

    def context_for(self, paths: Iterable[str]) -> dict:
        """Everything Codey should know before touching these files."""
        paths = list(paths)
        out = {"files": {}, "blast_radius": [], "notes": []}
        affected: set[str] = set()
        for p in paths:
            out["files"][p] = {"info": self.file_info(p), "symbols": self.symbols_for_file(p),
                               "imports": self.imports_of(p)}
            affected.update(self.blast_radius(p))
            out["notes"].extend(self.notes_for(path=p, limit=10))
        out["blast_radius"] = sorted(affected - set(paths))
        return out

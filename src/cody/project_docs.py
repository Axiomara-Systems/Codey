"""What a project says about how to work on it.

A repository often carries its own rules (AGENTS.md), a development plan and conventions.  Codey reads the rules in
full and is told which other documents exist, so the agent can open the ones that matter with `read_file`.  Nothing
is guessed: only files that are in the repository are used, and an absent file is simply left out.
"""
from __future__ import annotations

import re
from pathlib import Path

RULE_FILES = ("AGENTS.md", "CLAUDE.md")
RULES_CHARS = 14_000
MAX_DOCS = 30
DOC_NAME = re.compile(r"[\w./-]+\.md")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines()[:12]:
        if line.startswith("#"):
            return line.lstrip("# ").strip() or fallback
    return fallback


def load_rules(workspace: Path) -> str:
    """The project's rule files, in full up to a cap, or ''."""
    parts = []
    for name in RULE_FILES:
        text = _read(Path(workspace) / name).strip()
        if text:
            if len(text) > RULES_CHARS:
                text = text[:RULES_CHARS] + f"\n[{name} continues: read it with read_file]"
            parts.append(f"--- {name} ---\n{text}")
    return "\n\n".join(parts)


def list_documents(workspace: Path) -> str:
    """One line per top-level Markdown document (and docs/), required reading first."""
    root = Path(workspace)
    required: set[str] = {"AGENTS_READ_ME_FIRST.md"}
    for name in ("AGENTS_READ_ME_FIRST.md",) + RULE_FILES:
        required.update(m for m in DOC_NAME.findall(_read(root / name)))
    found = sorted(p for p in root.glob("*.md") if p.is_file())
    found += sorted(p for p in (root / "docs").glob("*.md") if p.is_file())
    rows = []
    for path in found:
        rel = path.relative_to(root).as_posix()
        if rel in RULE_FILES:
            continue
        text = _read(path)
        rows.append((rel not in required and path.name not in required, rel, _title(text, rel), len(text)))
    rows.sort(key=lambda r: (r[0], r[1]))
    lines = [f"- {rel}: {title}{'' if optional else ' (required reading)'}" for optional, rel, title, _ in rows[:MAX_DOCS]]
    return "\n".join(lines)


def project_context(workspace: Path) -> str:
    """The text added to the agent's prompt, or '' when the project has no documents."""
    rules = load_rules(workspace)
    docs = list_documents(workspace)
    out = []
    if rules:
        out.append("These are the rules of this repository. Follow them.\n\n" + rules)
    if docs:
        out.append("Documents in this repository (open them with read_file when they matter, for example the "
                   "development plan, the conventions and the change log you are asked to update):\n" + docs)
    return "\n\n".join(out)


CHANGELOG_NAME = re.compile(r"[\w./-]*change[_-]?log[\w./-]*\.md", re.IGNORECASE)


def required_changelog(workspace: Path) -> str:
    """The change log the project's rules tell contributors to update, or ''.

    The first change log file named in the rule files that exists in the repository.  A project whose rules say
    nothing about a change log is not asked for one.
    """
    root = Path(workspace)
    for name in RULE_FILES:
        for match in CHANGELOG_NAME.findall(_read(root / name)):
            if (root / match).is_file():
                return match
    return ""

"""Delivery: the last step of a verified fix.

A fix that Codey has verified is offered to the project as a branch in the project's canonical repository,
``codey/fix-<task>``, so it goes into the next build.  Nothing is merged: the branch is the pull request, and the
commit message carries the verification evidence.  Codey never pushes to an existing branch of the project.

If the push cannot be made (no write access, remote unreachable) nothing is lost: the fix is saved as a git bundle
next to the task's other artifacts and the failure is reported, so a person can import it with ``git fetch``.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

BRANCH_PREFIX = "codey/fix-"


def _git(path: Path, *args: str, check: bool = True, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True,
                          check=check, timeout=timeout)


def branch_name(task_id: str, title: str = "") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    base = f"{BRANCH_PREFIX}{task_id[:8]}"
    return f"{base}-{slug}" if slug else base


def evidence_trailer(task_id: str, result: dict, message: str = "") -> str:
    lines = [""]
    if f"Codey task: {task_id}" not in message:
        lines.append(f"Codey task: {task_id}")
    lines += [f"Verification: {result.get('verdict', 'verified')} - {result.get('reason', '')}".rstrip(" -")]
    fixed = result.get("fixed_tests") or []
    if fixed:
        lines.append("Fixed tests: " + ", ".join(fixed[:10]) + (" ..." if len(fixed) > 10 else ""))
    if result.get("changed_files"):
        lines.append("Changed files: " + ", ".join(result["changed_files"][:15]))
    return "\n".join(lines)


def canonical_remote(source_repo: Path) -> str:
    """Where the project's canonical repository lives: the `origin` of Codey's reference clone."""
    return _git(source_repo, "remote", "get-url", "origin").stdout.strip()


def _base_ref(workspace: Path) -> str:
    probe = _git(workspace, "rev-parse", "--verify", "-q", "origin/HEAD", check=False)
    return "origin/HEAD" if probe.returncode == 0 else "HEAD~1"


def deliver(workspace: Path | str, source_repo: Path | str, *, task_id: str, title: str, result: dict,
            bundle_dir: Path | str, remote: str = "") -> dict:
    """Offer the verified fix in `workspace` as a branch in the canonical repo. Never raises."""
    workspace, source_repo, bundle_dir = Path(workspace), Path(source_repo), Path(bundle_dir)
    out: dict = {"ok": False, "branch": branch_name(task_id, title), "remote": remote, "commit": "", "bundle": "", "error": ""}
    try:
        if not remote:
            out["remote"] = remote = canonical_remote(source_repo)
        current = _git(workspace, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if current == "HEAD" or not current:
            out["error"] = "workspace is not on a branch"
            return out
        base = _base_ref(workspace)
        if int(_git(workspace, "rev-list", "--count", f"{base}..HEAD").stdout.strip() or 0) == 0:
            out["error"] = "the fix branch has no commits to deliver"
            return out
        message = _git(workspace, "log", "-1", "--format=%B").stdout.rstrip()
        trailer = evidence_trailer(task_id, result, message)
        if "Verification:" not in message:
            _git(workspace, "commit", "--amend", "-q", "-m", message + "\n" + trailer)
        out["commit"] = _git(workspace, "rev-parse", "HEAD").stdout.strip()
        push = _git(workspace, "push", remote, f"HEAD:refs/heads/{out['branch']}", check=False)
        if push.returncode == 0:
            out["ok"] = True
            return out
        out["error"] = (push.stderr or push.stdout).strip().splitlines()[-1][:300] if (push.stderr or push.stdout).strip() else "push failed"
        # Nothing is lost: keep the fix as a bundle a person can fetch from.
        bundle_dir.mkdir(parents=True, exist_ok=True)
        bundle = bundle_dir / f"{out['branch'].replace('/', '-')}.bundle"
        made = _git(workspace, "bundle", "create", str(bundle), f"{base}..HEAD", "HEAD", check=False)
        if made.returncode == 0:
            out["bundle"] = str(bundle)
    except Exception as exc:  # delivery must never break verification
        out["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return out

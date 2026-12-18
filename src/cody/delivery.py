"""Delivery: the last step of a verified fix.

A fix that Codey has verified is offered to the project as a branch in the project's canonical repository (GitHub),
``codey/fix-<task>``, and a pull request is opened for it, so it goes into the next build.  Nothing is merged, and the
commit message and PR body carry the verification evidence.  Codey never pushes to an existing branch of the project.

Credentials: Codey uses his own GitHub token, read from the file named by ``CODEY_GITHUB_TOKEN_FILE`` (default
``~/.config/codey/github.token``).  It is handed to git through an askpass helper and to ``gh`` through the
environment, never on a command line.  Where the canonical repository lives comes from ``CODEY_DELIVERY_REMOTES``
(JSON, ``{"alfred": "git@github.com:org/Alfred.git"}``) and otherwise from the ``origin`` of Codey's reference clone.

If the push cannot be made (no token, no write access, remote unreachable) nothing is lost: the fix is saved as a git
bundle next to the task's other artifacts and the failure is reported, so a person can import it with ``git fetch``.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

BRANCH_PREFIX = "codey/fix-"


def _git(path: Path, *args: str, check: bool = True, timeout: int = 120, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True,
                          check=check, timeout=timeout, env=env)


def token_file() -> Path:
    """CODEY_GITHUB_TOKEN_FILE, else ~/.config/codey/github.token (or github-token) if present."""
    configured = os.environ.get("CODEY_GITHUB_TOKEN_FILE")
    if configured:
        return Path(configured)
    folder = Path.home() / ".config" / "codey"
    for name in ("github.token", "github-token"):
        if (folder / name).is_file():
            return folder / name
    return folder / "github.token"


def github_slug(url: str) -> str:
    """`owner/repo` for a GitHub remote URL (ssh or https), or "" for anything else."""
    m = re.match(r"^(?:git@github\.com:|https?://(?:[^@/]+@)?github\.com/|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$", url.strip())
    return m.group(1) if m else ""


def to_https(url: str) -> str:
    slug = github_slug(url)
    return f"https://github.com/{slug}.git" if slug else url


def configured_remote(source_repo: Path) -> str:
    """The canonical remote for a reference clone: CODEY_DELIVERY_REMOTES by clone name, else its origin."""
    try:
        mapping = json.loads(os.environ.get("CODEY_DELIVERY_REMOTES", "") or "{}")
    except ValueError:
        mapping = {}
    for key, url in mapping.items():
        if key.lower() == Path(source_repo).name.lower():
            return str(url)
    return canonical_remote(Path(source_repo))


class _Credentials:
    """Token plumbing: an askpass helper for git and GH_TOKEN for gh. The token never appears in argv."""

    def __init__(self):
        self.token_path = token_file()
        self.available = self.token_path.is_file() and bool(self.token_path.read_text().strip())
        self._helper: str = ""

    def git_env(self) -> dict | None:
        if not self.available:
            return None
        fd, helper = tempfile.mkstemp(prefix="codey-askpass-", suffix=".sh")
        with os.fdopen(fd, "w") as fh:
            fh.write(f'#!/bin/sh\ncase "$1" in Username*) echo x-access-token;; *) cat "{self.token_path}";; esac\n')
        os.chmod(helper, stat.S_IRWXU)
        self._helper = helper
        return {**os.environ, "GIT_ASKPASS": helper, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}

    def gh_env(self) -> dict:
        env = dict(os.environ)
        if self.available:
            env["GH_TOKEN"] = self.token_path.read_text().strip()
        return env

    def cleanup(self) -> None:
        if self._helper:
            try:
                os.unlink(self._helper)
            except OSError:
                pass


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


def _base_branch(workspace: Path) -> str:
    """Name of the branch the fix was forked from (what a pull request targets), or ""."""
    probe = _git(workspace, "rev-parse", "--abbrev-ref", "origin/HEAD", check=False)
    name = probe.stdout.strip()
    return name.removeprefix("origin/") if probe.returncode == 0 and name != "origin/HEAD" else ""


def _base_ref(workspace: Path) -> str:
    probe = _git(workspace, "rev-parse", "--verify", "-q", "origin/HEAD", check=False)
    return "origin/HEAD" if probe.returncode == 0 else "HEAD~1"


def deliver(workspace: Path | str, source_repo: Path | str, *, task_id: str, title: str, result: dict,
            bundle_dir: Path | str, remote: str = "") -> dict:
    """Offer the verified fix in `workspace` as a branch in the canonical repo. Never raises."""
    workspace, source_repo, bundle_dir = Path(workspace), Path(source_repo), Path(bundle_dir)
    out: dict = {"ok": False, "branch": branch_name(task_id, title), "remote": remote, "commit": "", "bundle": "", "error": "",
                 "pr_url": "", "pr_error": ""}
    try:
        if not remote:
            out["remote"] = remote = configured_remote(source_repo)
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
        creds = _Credentials()
        slug = github_slug(remote)
        target = to_https(remote) if (slug and creds.available) else remote
        try:
            push = _git(workspace, "push", target, f"HEAD:refs/heads/{out['branch']}", check=False, env=creds.git_env())
        finally:
            creds.cleanup()
        if push.returncode == 0:
            out["ok"] = True
            if slug:
                out.update(open_pull_request(workspace, slug, out["branch"], _base_branch(workspace), task_id, title, result, creds))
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


def open_pull_request(workspace: Path, slug: str, branch: str, base_ref: str, task_id: str, title: str,
                      result: dict, creds: "_Credentials") -> dict:
    """Open a PR for the pushed branch.  The branch is already delivered, so any failure here is only reported."""
    if not creds.available:
        return {"pr_error": "no GitHub token for Codey, so no pull request was opened"}
    base = base_ref
    if not base:
        return {"pr_error": "could not tell which branch the fix was made from"}
    body = (f"Verified fix from Codey (task `{task_id}`).\n\n"
            f"**Verification:** {result.get('verdict', 'verified')} - {result.get('reason', '')}\n\n"
            + ("**Fixed tests:** " + ", ".join(result.get("fixed_tests", [])[:10]) + "\n\n" if result.get("fixed_tests") else "")
            + ("**Changed files:** " + ", ".join(result.get("changed_files", [])[:15]) + "\n\n" if result.get("changed_files") else "")
            + "Opened automatically; nothing is merged until a person does it.")
    try:
        made = subprocess.run(
            ["gh", "pr", "create", "--repo", slug, "--head", branch, "--base", base,
             "--title", f"Fix: {title}"[:200], "--body", body],
            capture_output=True, text=True, timeout=120, env=creds.gh_env())
    except Exception as exc:
        return {"pr_error": f"{type(exc).__name__}: {exc}"[:300]}
    if made.returncode == 0:
        return {"pr_url": made.stdout.strip().splitlines()[-1] if made.stdout.strip() else ""}
    return {"pr_error": ((made.stderr or made.stdout).strip().splitlines() or ["gh failed"])[-1][:300]}

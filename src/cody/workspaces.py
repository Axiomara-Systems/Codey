"""Read-only workspace inspection helpers with path-boundary enforcement."""

from pathlib import Path
import os
import subprocess


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKIP_DIR_NAMES = {".git", ".idea", ".pytest_cache", ".venv", "__pycache__", "node_modules", "build", ".cxx", ".gradle"}
TEST_FILE_SUFFIXES = (
    "_test.py",
    "_spec.py",
    ".test.js",
    ".spec.js",
    ".test.ts",
    ".spec.ts",
    ".test.tsx",
    ".spec.tsx",
)


class WorkspaceBoundaryError(PermissionError):
    """Raised when a workspace request attempts to escape its allowed boundary."""


def inspect_workspace(workspace_ref: str, allowed_roots: list[str | Path] | None = None) -> dict:
    """Inspect a workspace root and return basic repo metadata."""

    workspace_path, allowed_root = resolve_workspace_ref(
        workspace_ref,
        allowed_roots=allowed_roots,
    )
    git = _git_metadata(workspace_path)
    return {
        "workspace_ref": workspace_ref,
        "workspace_path": str(workspace_path),
        "allowed_root": str(allowed_root),
        "git": git,
    }


def list_workspace_tree(
    workspace_ref: str,
    relative_path: str = "",
    *,
    max_depth: int = 3,
    limit: int = 200,
    allowed_roots: list[str | Path] | None = None,
) -> dict:
    """List a bounded tree view of a workspace path."""

    workspace_path, _ = resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    target = _resolve_relative_target(workspace_path, relative_path)
    if not target.is_dir():
        raise NotADirectoryError(f"'{target}' is not a directory")

    entries: list[dict] = []
    base_depth = len(target.relative_to(workspace_path).parts)

    for current in _iter_workspace_paths(target):
        rel_path = current.relative_to(workspace_path)
        depth = len(rel_path.parts)
        if current != target and depth > base_depth + max_depth:
            continue
        entries.append(
            {
                "path": str(rel_path).replace("\\", "/") or ".",
                "type": "directory" if current.is_dir() else "file",
            }
        )
        if len(entries) >= limit:
            break

    return {
        "workspace_path": str(workspace_path),
        "target_path": str(target),
        "entries": entries,
        "truncated": len(entries) >= limit,
    }


def search_workspace(
    workspace_ref: str,
    pattern: str,
    *,
    limit: int = 50,
    allowed_roots: list[str | Path] | None = None,
) -> dict:
    """Search text files in a workspace for a simple substring pattern."""

    query = pattern.strip()
    if not query:
        raise ValueError("pattern is required")

    workspace_path, _ = resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    matches: list[dict] = []

    for file_path in _iter_workspace_files(workspace_path):
        text = _read_text_file(file_path)
        if text is None:
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if query in line:
                matches.append(
                    {
                        "path": str(file_path.relative_to(workspace_path)).replace("\\", "/"),
                        "line_number": line_number,
                        "line": line.strip(),
                    }
                )
                if len(matches) >= limit:
                    return {
                        "workspace_path": str(workspace_path),
                        "pattern": query,
                        "matches": matches,
                        "truncated": True,
                    }

    return {
        "workspace_path": str(workspace_path),
        "pattern": query,
        "matches": matches,
        "truncated": False,
    }


def read_workspace_file(
    workspace_ref: str,
    relative_path: str,
    *,
    max_bytes: int = 65536,
    allowed_roots: list[str | Path] | None = None,
) -> dict:
    """Read a text file from a workspace without allowing path escape."""

    if not relative_path.strip():
        raise ValueError("path is required")

    workspace_path, _ = resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    target = _resolve_relative_target(workspace_path, relative_path)
    if not target.is_file():
        raise FileNotFoundError(f"workspace file '{target}' not found")

    content = target.read_text(encoding="utf-8")
    truncated = len(content.encode("utf-8")) > max_bytes
    if truncated:
        content = content.encode("utf-8")[:max_bytes].decode("utf-8", "ignore")

    return {
        "workspace_path": str(workspace_path),
        "path": str(target.relative_to(workspace_path)).replace("\\", "/"),
        "content": content,
        "truncated": truncated,
    }


def discover_workspace_tests(
    workspace_ref: str,
    *,
    limit: int = 100,
    allowed_roots: list[str | Path] | None = None,
) -> dict:
    """Discover likely test files in a workspace."""

    workspace_path, _ = resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    matches: list[str] = []

    for file_path in _iter_workspace_files(workspace_path):
        rel_path = str(file_path.relative_to(workspace_path)).replace("\\", "/")
        name = file_path.name
        if (
            name.startswith("test_")
            or name.endswith(TEST_FILE_SUFFIXES)
            or rel_path.startswith("tests/")
        ):
            matches.append(rel_path)
            if len(matches) >= limit:
                return {
                    "workspace_path": str(workspace_path),
                    "tests": matches,
                    "truncated": True,
                }

    return {
        "workspace_path": str(workspace_path),
        "tests": matches,
        "truncated": False,
    }


def resolve_workspace_ref(
    workspace_ref: str,
    *,
    allowed_roots: list[str | Path] | None = None,
) -> tuple[Path, Path]:
    """Resolve a workspace path and enforce allowed root boundaries."""

    ref = workspace_ref.strip()
    if not ref:
        raise ValueError("workspace_ref is required")

    roots = _resolve_allowed_roots(allowed_roots)
    candidate = Path(ref).expanduser()
    if not candidate.is_absolute():
        candidate = roots[0] / candidate
    resolved = candidate.resolve(strict=False)
    allowed_root = _match_allowed_root(resolved, roots)
    if allowed_root is None:
        raise WorkspaceBoundaryError(
            f"workspace '{resolved}' is outside the allowed roots"
        )
    if not resolved.exists():
        raise FileNotFoundError(f"workspace '{resolved}' not found")
    if not resolved.is_dir():
        raise NotADirectoryError(f"workspace '{resolved}' is not a directory")
    return resolved, allowed_root


def _resolve_allowed_roots(allowed_roots: list[str | Path] | None = None) -> list[Path]:
    if allowed_roots:
        return [Path(root).expanduser().resolve() for root in allowed_roots]

    raw = os.environ.get("CODY_ALLOWED_WORKSPACE_ROOTS", "").strip()
    if raw:
        return [Path(part.strip()).expanduser().resolve() for part in raw.split(",") if part.strip()]

    return [PROJECT_ROOT.parent.resolve()]


def _match_allowed_root(candidate: Path, roots: list[Path]) -> Path | None:
    for root in roots:
        if candidate == root or root in candidate.parents:
            return root
    return None


def _resolve_relative_target(workspace_path: Path, relative_path: str) -> Path:
    target = (workspace_path / relative_path).resolve(strict=False)
    if target != workspace_path and workspace_path not in target.parents:
        raise WorkspaceBoundaryError(
            f"path '{relative_path}' escapes the workspace boundary"
        )
    return target


def _iter_workspace_paths(target: Path):
    yield target
    if not target.is_dir():
        return

    for child in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        if child.name in SKIP_DIR_NAMES:
            continue
        if child.is_dir():
            yield from _iter_workspace_paths(child)
        else:
            yield child


def _iter_workspace_files(workspace_path: Path):
    for root, dirnames, filenames in os.walk(workspace_path):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIR_NAMES)
        for filename in sorted(filenames):
            yield Path(root) / filename


def _read_text_file(file_path: Path) -> str | None:
    try:
        data = file_path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _git_metadata(workspace_path: Path) -> dict | None:
    try:
        top_level = _run_git(workspace_path, "rev-parse", "--show-toplevel").strip()
    except RuntimeError:
        return None

    status_output = _run_git(Path(top_level), "status", "--short", "--branch")
    branch = ""
    if status_output.startswith("## "):
        branch = status_output.splitlines()[0][3:].strip()
    origin = _git_origin(Path(top_level))

    return {
        "top_level": str(Path(top_level).resolve()),
        "branch": branch,
        "dirty": any(
            line.strip() and not line.startswith("## ")
            for line in status_output.splitlines()
        ),
        "origin": origin,
        "status_summary": [line for line in status_output.splitlines() if line.strip()][:20],
    }


def _git_origin(repo_root: Path) -> str:
    try:
        return _run_git(repo_root, "remote", "get-url", "origin").strip()
    except RuntimeError:
        return ""


def _run_git(repo_root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or "git failed")
    return completed.stdout

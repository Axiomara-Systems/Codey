"""Git workspace isolation for Codey - the coding arm of the Orty ecosystem.

This module provides:
- Clone ANY repo into Codey's isolated home directory
- Create isolated branches for each task
- Commit changes with task references
- Generate diff/PR for review
- Safe rollback on failure
- Support for new project initialization

Security model:
- Codey runs as 'codey' user in /home/codey/
- Workspaces cloned to /home/codey/workspaces/{workspace_name}
- Never edits original repos directly
- Docker sandbox for code execution

Codey's Role:
- Bug fixes (alfred, orty, codey, any project)
- Feature development
- Code refactoring
- Test writing
- Documentation updates
- New project scaffolding
- General coding tasks

Supported workspace types:
- alfred: Android app (reference clone in CODEY_SOURCES_DIR, default ~/workspaces/alfred)
- codey: Codey's own codebase (~/workspaces/Codey)
- orty: Orty server (~/workspaces/orty)
- github:user/repo: Clone from GitHub
- gitlab:user/repo: Clone from GitLab
- https://...: Any git URL
- /path/to/repo: Local path
- new:project-name: Initialize new project
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path
import logging
import os
import re
import shutil


logger = logging.getLogger(__name__)

# Where Codey keeps its reference clones of the products it works on (read-only sources for tasks).
# Default: <home of the user running Codey>/workspaces, e.g. /home/codey/workspaces.
CODEY_SOURCES_DIR = Path(os.environ.get("CODEY_SOURCES_DIR", str(Path.home() / "workspaces")))

# Where each task gets its own isolated clone and fix branch.
CODEY_WORKSPACES_DIR = Path(os.environ.get("CODEY_WORKSPACES_DIR", str(CODEY_SOURCES_DIR / "tasks")))


def _load_known_repos() -> dict[str, str]:
    """Known product repositories, by lower-case name.

    Defaults to the reference clones in CODEY_SOURCES_DIR. Override or extend with
    CODEY_KNOWN_REPOS, a JSON object such as {"alfred": "/path/to/alfred"}.
    """
    repos = {
        "alfred": str(CODEY_SOURCES_DIR / "alfred"),
        "codey": str(CODEY_SOURCES_DIR / "Codey"),
        "orty": str(CODEY_SOURCES_DIR / "orty"),
    }
    raw = os.environ.get("CODEY_KNOWN_REPOS", "").strip()
    if raw:
        import json
        extra = json.loads(raw)
        repos.update({str(k).lower(): str(v) for k, v in extra.items()})
    return repos


# Known local repository mappings
KNOWN_REPOS = _load_known_repos()

# Remote repository prefixes
REMOTE_PREFIXES = {
    "github:": "https://github.com/",
    "gitlab:": "https://gitlab.com/",
    "gh:": "https://github.com/",
    "gl:": "https://gitlab.com/",
}


def _is_git_repository(path: Path) -> bool:
    return (path / ".git").exists()


@dataclass
class GitBranchResult:
    """Result of git branch operations."""
    ok: bool
    branch_name: str | None = None
    error: str | None = None
    commits_created: int = 0
    diff_summary: str = ""
    workspace_path: Path | None = None
    repo_name: str = ""


@dataclass
class GitWorkspace:
    """Git-managed workspace for bug fixes.
    
    Workspaces are cloned into Codey's home directory for isolation:
    /home/codey/workspaces/{workspace_name}/
    
    Supports multiple repository types:
    - alfred: Android app bug fixes
    - codey: Self-improvement tasks
    - orty: Server-side fixes
    - custom: Any other git repository
    """
    
    workspace_path: Path
    workspace_name: str
    base_branch: str = "main"
    bug_id: str = ""
    task_id: str = ""
    source_repo: Path | None = None
    repo_type: str = "custom"  # alfred, codey, orty, custom
    
    @classmethod
    def resolve_repo_source(cls, workspace_ref: str) -> tuple[Path | str, str, str]:
        """Resolve workspace_ref to source repo path/URL and name.
        
        Args:
            workspace_ref: Could be:
                - Repo name: "alfred", "codey", "orty"
                - Full path: "/home/ortluk/..."
                - Product name: "alfred-android", "orty-server"
                - Remote: "github:user/repo", "gh:user/repo"
                - URL: "https://github.com/user/repo.git"
                - New project: "new:my-project"
        
        Returns:
            Tuple of (source_path_or_url, workspace_name, repo_type)
            source can be Path (local) or str (URL)
        """
        workspace_ref = workspace_ref.strip()
        repo_name_lower = workspace_ref.lower()
        
        # 1. Check for new project initialization
        if repo_name_lower.startswith("new:"):
            project_name = workspace_ref[4:].strip()
            return None, project_name, "new"
        
        # 2. Check for remote repository shortcuts
        for prefix, base_url in REMOTE_PREFIXES.items():
            if repo_name_lower.startswith(prefix):
                repo_path = workspace_ref[len(prefix):]
                full_url = f"{base_url}{repo_path}"
                # Remove .git suffix from name if present
                workspace_name = repo_path.replace(".git", "").replace("/", "-")
                return full_url, workspace_name, "remote"
        
        # 3. Check for direct git URLs
        if repo_name_lower.startswith("https://") or repo_name_lower.startswith("git@"):
            # Extract repo name from URL
            workspace_name = workspace_ref.rstrip("/").split("/")[-1].replace(".git", "")
            return workspace_ref, workspace_name, "remote"
        
        # 4. Direct known repo match (exact)
        if repo_name_lower in KNOWN_REPOS:
            source_path = Path(KNOWN_REPOS[repo_name_lower])
            return source_path, repo_name_lower, repo_name_lower
        
        # 5. Check if it's an absolute path to a known repo
        workspace_ref_path = Path(workspace_ref)
        if workspace_ref_path.is_absolute():
            workspace_ref_path = workspace_ref_path.resolve()
            for repo_name, repo_path in KNOWN_REPOS.items():
                repo_path_resolved = Path(repo_path).resolve()
                # Exact path match or is a subpath
                if workspace_ref_path == repo_path_resolved or repo_path_resolved in workspace_ref_path.parents:
                    source_path = repo_path_resolved
                    # Extract subdirectory name if applicable
                    try:
                        subpath = workspace_ref_path.relative_to(repo_path_resolved)
                        workspace_name = str(subpath).replace('/', '-') if str(subpath) != '.' else repo_name
                    except ValueError:
                        workspace_name = repo_name
                    return source_path, workspace_name, repo_name
        
        # 6. Check if workspace_ref contains a known repo name as word boundary
        # e.g., "alfred-android" → "alfred", "orty-server" → "orty"
        # Use hyphen and underscore as word boundaries too
        for known_name in sorted(KNOWN_REPOS.keys(), key=len, reverse=True):  # Longest match first
            # Match with hyphens/underscores as boundaries
            # "alfred" matches "alfred-android", "alfred_android", "my-alfred-app"
            if known_name in repo_name_lower.split('-') or known_name in repo_name_lower.split('_'):
                source_path = Path(KNOWN_REPOS[known_name])
                return source_path, workspace_ref, known_name
            # Also check if it starts with the known name
            if repo_name_lower.startswith(known_name + '-') or repo_name_lower.startswith(known_name + '_'):
                source_path = Path(KNOWN_REPOS[known_name])
                return source_path, workspace_ref, known_name
        
        # 7. Treat as custom local path
        source_path = workspace_ref_path.resolve()
        workspace_name = source_path.name or "workspace"
        return source_path, workspace_name, "custom"
    
    @classmethod
    def create_from_source(
        cls,
        source_repo: str | Path,
        workspace_name: str | None = None,
        bug_id: str = "",
        task_id: str = "",
        base_branch: str = "main",
    ) -> "GitWorkspace":
        """Clone/create workspace in Codey's isolated directory.
        
        Supports:
        - Local repos: Clone from path
        - Remote repos: Clone from URL
        - New projects: Initialize empty project

        Args:
            source_repo: Path/URL to source repository or known repo name
            workspace_name: Optional name override (auto-derived from repo if not provided)
            bug_id: Original bug report ID (or task description for features)
            task_id: Codey task ID
            base_branch: Base branch to checkout
            
        Returns:
            GitWorkspace with cloned/created repository
        """
        # Resolve source repo and determine repo type
        source, resolved_name, repo_type = cls.resolve_repo_source(str(source_repo))
        
        # Use provided workspace_name or auto-derived
        if workspace_name is None:
            workspace_name = resolved_name
        
        workspace_dir = CODEY_WORKSPACES_DIR / workspace_name
        
        if repo_type == "new":
            # Initialize new project
            logger.info(f"Creating new project: {workspace_dir}")
            workspace_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "init", "-b", base_branch],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
            cls._configure_git_identity(workspace_dir)
            # Create initial commit
            (workspace_dir / "README.md").write_text(f"# {workspace_name}\n\nNew project created by Codey.\n")
            subprocess.run(
                ["git", "add", "."],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "commit", "-m", "Initial commit"],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
        elif isinstance(source, Path) and source.exists() and not _is_git_repository(source):
            logger.info(f"Copying non-git workspace {source} to {workspace_dir}")
            if workspace_dir.exists():
                shutil.rmtree(workspace_dir)
            shutil.copytree(source, workspace_dir)
            subprocess.run(
                ["git", "init", "-b", base_branch],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
            cls._configure_git_identity(workspace_dir)
            subprocess.run(
                ["git", "add", "."],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "commit", "--allow-empty", "-m", "Initial workspace snapshot"],
                cwd=workspace_dir,
                check=True,
                capture_output=True,
            )
        elif not workspace_dir.exists():
            # Clone remote or local repo
            logger.info(f"Cloning {source} to {workspace_dir}")
            subprocess.run(
                ["git", "clone", str(source), str(workspace_dir)],
                check=True,
                capture_output=True,
            )
            cls._configure_git_identity(workspace_dir)
        else:
            # Pull latest changes
            logger.info(f"Pulling latest changes in {workspace_dir}")
            if _is_git_repository(workspace_dir):
                subprocess.run(
                    ["git", "pull", "--rebase"],
                    cwd=workspace_dir,
                    check=False,  # Don't fail if already up to date
                )
                cls._configure_git_identity(workspace_dir)
        
        base_branch = cls._effective_base_branch(workspace_dir, base_branch)

        return cls(
            workspace_path=workspace_dir,
            workspace_name=workspace_name,
            base_branch=base_branch,
            bug_id=bug_id,
            task_id=task_id,
            source_repo=source if isinstance(source, Path) else None,
            repo_type=repo_type,
        )

    @staticmethod
    def _effective_base_branch(workspace_dir: Path, requested: str) -> str:
        """Return `requested` if the workspace has it; otherwise the branch the clone is on.

        Product repos are often on a feature branch (not `main`); forking fixes from the
        branch the source is on keeps the fix aligned with the code that was cloned.
        """
        def run(*args):
            return subprocess.run(["git", *args], cwd=workspace_dir, capture_output=True, text=True)

        if run("rev-parse", "--verify", "--quiet", f"refs/heads/{requested}").returncode == 0:
            return requested
        current = run("symbolic-ref", "--short", "HEAD")
        if current.returncode == 0 and current.stdout.strip():
            logger.info("Base branch %s not found in %s; using %s", requested, workspace_dir, current.stdout.strip())
            return current.stdout.strip()
        return requested

    @staticmethod
    def _configure_git_identity(workspace_dir: Path) -> None:
        """Commit as Codey's own GitHub identity.

        The address is deployment configuration, never code: CODEY_GIT_EMAIL / CODEY_GIT_NAME, else the user's global git
        config (so GitHub credits the commits to his account), else a harmless local placeholder.
        """
        def global_value(key: str) -> str:
            probe = subprocess.run(["git", "config", "--global", "--get", key], capture_output=True, text=True, check=False)
            return probe.stdout.strip()

        email = os.environ.get("CODEY_GIT_EMAIL") or global_value("user.email") or "codey@local"
        name = os.environ.get("CODEY_GIT_NAME") or global_value("user.name") or "Codey"
        for key, value in (("user.email", email), ("user.name", name)):
            subprocess.run(["git", "config", key, value], cwd=workspace_dir, check=False, capture_output=True)

    def create_fix_branch(self) -> GitBranchResult:
        """Create an isolated branch for this bug fix.

        Branch naming: fix/{bug_id}-{task_id[:8]}
        
        If the branch already exists (from a previous failed attempt), it will be deleted first.

        Returns:
            GitBranchResult with branch name or error
        """
        branch_name = f"fix/{self.bug_id}-{self.task_id[:8]}"

        try:
            # Ensure we're on the base branch
            self._run_git(["checkout", self.base_branch])

            # Pull latest changes
            self._run_git(["pull", "--rebase"], check=False)

            # Delete existing branch if it exists (from previous failed attempt)
            self._run_git(["branch", "-D", branch_name], check=False)

            # Create and checkout new branch
            self._run_git(["checkout", "-b", branch_name])

            logger.info(f"Created fix branch: {branch_name}")
            return GitBranchResult(ok=True, branch_name=branch_name)

        except subprocess.CalledProcessError as e:
            error_msg = f"Failed to create branch: {e.stderr or str(e)}"
            logger.error(error_msg)
            return GitBranchResult(ok=False, error=error_msg)
        except Exception as e:
            error_msg = f"Git error: {str(e)}"
            logger.error(error_msg)
            return GitBranchResult(ok=False, error=error_msg)

    def clean(self) -> None:
        """Clean the workspace by resetting all changes and removing untracked files.
        
        This is used to reset the workspace before retrying after a failed patch application.
        """
        try:
            # First, try to checkout base branch to ensure we're on a clean state
            self._run_git(["checkout", self.base_branch], check=False)
            
            # Reset all staged and unstaged changes
            self._run_git(["reset", "--hard"], check=False)
            
            # Remove untracked files and directories
            self._run_git(["clean", "-fd"], check=False)
            
            # Pull latest changes
            self._run_git(["pull", "--rebase"], check=False)
            
            logger.info(f"Cleaned workspace: {self.workspace_path}")
        except Exception as e:
            logger.warning(f"Failed to clean workspace: {e}")
    
    def commit_changes(self, message: str) -> GitBranchResult:
        """Stage and commit all changes.
        
        Args:
            message: Commit message (should include bug ID)
            
        Returns:
            GitBranchResult with commit count
        """
        try:
            # Stage all changes
            self._run_git(["add", "-A"])
            
            # Check if there are changes to commit
            status_result = self._run_git(["status", "--porcelain"], capture=True)
            if not status_result.stdout.strip():
                return GitBranchResult(ok=True, branch_name=self._get_current_branch(), commits_created=0)
            
            # Commit with message
            self._run_git(["commit", "-m", message])
            
            commits_created = 1
            logger.info(f"Committed changes: {message[:50]}...")
            return GitBranchResult(
                ok=True,
                branch_name=self._get_current_branch(),
                commits_created=commits_created
            )
            
        except subprocess.CalledProcessError as e:
            error_msg = f"Failed to commit: {e.stderr or str(e)}"
            logger.error(error_msg)
            return GitBranchResult(ok=False, error=error_msg)
        except Exception as e:
            error_msg = f"Git error: {str(e)}"
            logger.error(error_msg)
            return GitBranchResult(ok=False, error=error_msg)
    
    def get_diff(self) -> str:
        """Get diff of changes in current branch vs base.
        
        Returns:
            Unified diff string
        """
        try:
            result = self._run_git(["diff", self.base_branch], capture=True)
            return result.stdout
        except Exception as e:
            logger.error(f"Failed to get diff: {e}")
            return ""
    
    def get_diff_summary(self) -> str:
        """Get short stat summary of changes.
        
        Returns:
            Short summary like "3 files changed, 15 insertions(+), 5 deletions(-)"
        """
        try:
            result = self._run_git(["diff", "--stat", self.base_branch], capture=True)
            return result.stdout.strip()
        except Exception as e:
            logger.error(f"Failed to get diff summary: {e}")
            return ""
    
    def rollback(self) -> GitBranchResult:
        """Rollback to base branch, deleting fix branch.
        
        Returns:
            GitBranchResult indicating success
        """
        try:
            # Go back to base branch
            self._run_git(["checkout", self.base_branch])
            
            # Delete the fix branch
            branch_name = self._get_current_branch()
            if branch_name and branch_name.startswith("fix/"):
                self._run_git(["branch", "-D", branch_name], check=False)
                logger.info(f"Rolled back and deleted branch: {branch_name}")
            
            return GitBranchResult(ok=True)
            
        except Exception as e:
            error_msg = f"Rollback failed: {str(e)}"
            logger.error(error_msg)
            return GitBranchResult(ok=False, error=error_msg)
    
    def _get_current_branch(self) -> str | None:
        """Get current git branch name."""
        try:
            result = self._run_git(["rev-parse", "--abbrev-ref", "HEAD"], capture=True)
            return result.stdout.strip()
        except Exception:
            return None
    
    def _run_git(
        self,
        args: list[str],
        check: bool = True,
        capture: bool = False,
    ) -> subprocess.CompletedProcess:
        """Run git command in workspace directory.
        
        Args:
            args: Git arguments (without 'git')
            check: Raise on non-zero exit
            capture: Capture stdout/stderr
            
        Returns:
            CompletedProcess result
        """
        cmd = ["git"] + args
        logger.debug(f"Running: {' '.join(cmd)}")
        
        if capture:
            return subprocess.run(
                cmd,
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                check=check,
            )
        else:
            return subprocess.run(
                cmd,
                cwd=self.workspace_path,
                check=check,
            )


def create_git_workspace(
    workspace_path: str | Path,
    bug_id: str,
    task_id: str,
    base_branch: str = "main",
) -> GitWorkspace:
    """Create a GitWorkspace for bug fix isolation.
    
    Args:
        workspace_path: Path to workspace root
        bug_id: Original bug report ID
        task_id: Codey task ID
        base_branch: Base branch to fork from
        
    Returns:
        GitWorkspace ready for fix branch creation
    """
    return GitWorkspace(
        workspace_path=Path(workspace_path),
        base_branch=base_branch,
        bug_id=bug_id,
        task_id=task_id,
    )


__all__ = [
    "GitWorkspace",
    "GitBranchResult",
    "create_git_workspace",
]

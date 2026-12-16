"""Git evidence collector for finding introducing commits."""

from dataclasses import dataclass, field
from pathlib import Path
import subprocess
from typing import Optional


@dataclass(frozen=True)
class CommitEvidence:
    """Evidence from git commit analysis."""
    commit_hash: str
    short_hash: str
    author: str
    date: str
    message: str
    files_changed: list[str]
    relevance_score: float
    reason: str = ""
    
    def to_dict(self) -> dict:
        return {
            "commit_hash": self.commit_hash,
            "short_hash": self.short_hash,
            "author": self.author,
            "date": self.date,
            "message": self.message[:200],
            "files_changed": self.files_changed[:10],
            "relevance_score": self.relevance_score,
            "reason": self.reason,
        }


class GitEvidenceCollector:
    """Collects evidence from git history.
    
    Usage:
        collector = GitEvidenceCollector("/path/to/codebase")
        commits = collector.find_introducing_commits("offline_handler.py")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.git_dir = self.workspace_path / ".git"
        self.is_git_repo = self.git_dir.exists()
    
    def find_introducing_commits(
        self,
        file_path: str,
        limit: int = 20,
    ) -> list[CommitEvidence]:
        """Find recent commits that modified a file.
        
        Args:
            file_path: Path to the file
            limit: Maximum commits to return
            
        Returns:
            List of CommitEvidence objects
        """
        if not self.is_git_repo:
            return []
        
        commits = []
        
        try:
            # Get git log for the file
            result = subprocess.run(
                ["git", "log", "--oneline", f"--follow", "-n", str(limit), "--", file_path],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            
            if result.returncode != 0:
                return []
            
            # Parse commit hashes
            for line in result.stdout.strip().split("\n"):
                if line:
                    parts = line.split(maxsplit=1)
                    if len(parts) >= 2:
                        short_hash = parts[0]
                        message = parts[1]
                        
                        # Get full commit details
                        commit = self._get_commit_details(short_hash, file_path)
                        if commit:
                            commits.append(commit)
        
        except Exception:
            pass
        
        return commits
    
    def _get_commit_details(
        self,
        short_hash: str,
        file_path: str,
    ) -> Optional[CommitEvidence]:
        """Get detailed information about a commit.
        
        Args:
            short_hash: Short commit hash
            file_path: File to check
            
        Returns:
            CommitEvidence or None
        """
        try:
            # Get full hash
            result = subprocess.run(
                ["git", "rev-parse", short_hash],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=10,
            )
            full_hash = result.stdout.strip()
            
            # Get commit details
            result = subprocess.run(
                ["git", "show", "-s", "--format=%an|%ai|%s", full_hash],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=10,
            )
            
            if result.returncode != 0:
                return None
            
            parts = result.stdout.strip().split("|")
            author = parts[0] if len(parts) >= 1 else "unknown"
            date = parts[1] if len(parts) >= 2 else "unknown"
            message = parts[2] if len(parts) >= 3 else ""
            
            # Get files changed
            result = subprocess.run(
                ["git", "show", "--name-only", "--format=", full_hash],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=10,
            )
            files_changed = [f.strip() for f in result.stdout.strip().split("\n") if f.strip()]
            
            # Calculate relevance
            relevance = 0.5
            reason = "Recent commit"
            
            if file_path in files_changed:
                relevance = 0.8
                reason = f"Modified {file_path}"
            
            # Check for keywords in message
            error_keywords = ["fix", "bug", "crash", "error", "issue", "offline"]
            for kw in error_keywords:
                if kw in message.lower():
                    relevance = min(relevance + 0.1, 1.0)
                    reason = f"{reason}; Contains '{kw}'"
            
            return CommitEvidence(
                commit_hash=full_hash,
                short_hash=short_hash,
                author=author,
                date=date,
                message=message,
                files_changed=files_changed,
                relevance_score=relevance,
                reason=reason,
            )
        
        except Exception:
            return None
    
    def find_recent_changes(
        self,
        days: int = 30,
        limit: int = 50,
    ) -> list[CommitEvidence]:
        """Find recent changes in the repository.
        
        Args:
            days: Number of days to look back
            limit: Maximum commits to return
            
        Returns:
            List of CommitEvidence objects
        """
        if not self.is_git_repo:
            return []
        
        commits = []
        
        try:
            result = subprocess.run(
                ["git", "log", "--oneline", f"--since={days} days ago", "-n", str(limit)],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            
            if result.returncode != 0:
                return []
            
            for line in result.stdout.strip().split("\n"):
                if line:
                    parts = line.split(maxsplit=1)
                    if len(parts) >= 2:
                        short_hash = parts[0]
                        commit = self._get_commit_details(short_hash, "")
                        if commit:
                            commits.append(commit)
        
        except Exception:
            pass
        
        return commits
    
    def get_blame(
        self,
        file_path: str,
        line_number: int,
    ) -> Optional[CommitEvidence]:
        """Get blame for a specific line.
        
        Args:
            file_path: File to blame
            line_number: Line number
            
        Returns:
            CommitEvidence for the line or None
        """
        if not self.is_git_repo:
            return None
        
        try:
            result = subprocess.run(
                ["git", "blame", "-L", f"{line_number},{line_number}", file_path],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            
            if result.returncode != 0:
                return None
            
            # Parse blame output
            blame_line = result.stdout.strip()
            if blame_line:
                # Format: hash (author date line) content
                import re
                match = re.match(r'^([a-f0-9]+)\s+\(([^)]+)\)', blame_line)
                if match:
                    short_hash = match.group(1)[:8]
                    author_info = match.group(2)
                    
                    return CommitEvidence(
                        commit_hash=short_hash,
                        short_hash=short_hash,
                        author=author_info.split()[0],
                        date="unknown",
                        message=f"Line {line_number} of {file_path}",
                        files_changed=[file_path],
                        relevance_score=0.9,
                        reason=f"Introduced line {line_number}",
                    )
        
        except Exception:
            pass
        
        return None
    
    def get_diff_between(
        self,
        commit1: str,
        commit2: str,
    ) -> str:
        """Get diff between two commits.
        
        Args:
            commit1: First commit
            commit2: Second commit
            
        Returns:
            Diff string
        """
        if not self.is_git_repo:
            return ""
        
        try:
            result = subprocess.run(
                ["git", "diff", f"{commit1}..{commit2}"],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            
            if result.returncode != 0:
                return ""
            
            return result.stdout
        
        except Exception:
            return ""
    
    def get_evidence_summary(self, commits: list[CommitEvidence]) -> dict:
        """Get summary of git evidence.
        
        Args:
            commits: List of commits
            
        Returns:
            Summary dictionary
        """
        if not commits:
            return {"total_commits": 0}
        
        return {
            "total_commits": len(commits),
            "avg_relevance": sum(c.relevance_score for c in commits) / len(commits),
            "authors": list(set(c.author for c in commits)),
            "top_commits": [c.to_dict() for c in commits[:5]],
        }

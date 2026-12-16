"""Patch generation and execution.

Slice 7: Controlled write operations with safety checks.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import difflib
import json


@dataclass(frozen=True)
class PatchOperation:
    """A single patch operation."""
    operation_type: str  # "create", "modify", "delete"
    file_path: str
    new_content: str | None = None
    old_content: str | None = None
    description: str = ""
    
    def to_dict(self) -> dict:
        return {
            "operation_type": self.operation_type,
            "file_path": self.file_path,
            "new_content": self.new_content,
            "old_content": self.old_content,
            "description": self.description,
        }


@dataclass(frozen=True)
class PatchResult:
    """Result of a patch operation."""
    ok: bool
    operation_type: str
    file_path: str
    error: str | None = None
    diff: str = ""
    
    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "operation_type": self.operation_type,
            "file_path": self.file_path,
            "error": self.error,
            "diff": self.diff[:500] if self.diff else "",
        }


class PatchGenerator:
    """Generates patches from fix plans.
    
    Slice 7: Converts high-level plans into specific code changes.
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
    
    def generate_patches_from_plan(
        self,
        plan: dict,
        workspace_context: dict | None = None,
    ) -> list[PatchOperation]:
        """Generate patch operations from a fix plan.
        
        Args:
            plan: Fix plan from Codey planning
            workspace_context: Optional workspace inspection results
            
        Returns:
            List of PatchOperation objects
        """
        # Extract plan information
        steps = plan.get("ordered_steps", [])
        likely_files = plan.get("likely_files", [])
        confidence = plan.get("confidence", 0)
        
        # For Slice 7, we generate patches based on the plan steps
        # In a full implementation, this would use LLM to generate actual code
        patches = []
        
        for step in steps:
            if step.get("action") == "implement_fix":
                # Generate patch for the fix
                patch = self._generate_fix_patch(step, likely_files)
                if patch:
                    patches.append(patch)
        
        return patches
    
    def _generate_fix_patch(
        self,
        step: dict,
        likely_files: list[str],
    ) -> PatchOperation | None:
        """Generate a patch for a fix step.
        
        Args:
            step: Fix step from plan
            likely_files: Files likely to be modified
            
        Returns:
            PatchOperation or None
        """
        # For Slice 7 initial implementation, we create a placeholder patch
        # In production, this would use LLM to generate actual code changes
        
        target_files = step.get("target_files", likely_files[:3])
        
        if not target_files:
            return None
        
        return PatchOperation(
            operation_type="modify",
            file_path=target_files[0],
            new_content="// TODO: Generate actual fix code\n",
            old_content=None,
            description=step.get("description", "Fix implementation"),
        )
    
    def generate_unified_diff(
        self,
        old_content: str,
        new_content: str,
        from_file: str = "a/file.py",
        to_file: str = "b/file.py",
    ) -> str:
        """Generate unified diff format.
        
        Args:
            old_content: Original file content
            new_content: New file content
            from_file: Original file path
            to_file: New file path
            
        Returns:
            Unified diff string
        """
        diff = difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=from_file,
            tofile=to_file,
        )
        return "".join(diff)


class PatchExecutor:
    """Executes patches with safety checks.
    
    Slice 7: Applies patches in controlled workspace with boundary enforcement.
    """
    
    def __init__(
        self,
        workspace_path: str | Path,
        allowed_roots: list[Path] | None = None,
    ):
        self.workspace_path = Path(workspace_path).resolve()
        self.allowed_roots = allowed_roots or [self.workspace_path]
    
    def execute_patches(
        self,
        patches: list[PatchOperation],
    ) -> list[PatchResult]:
        """Execute a list of patch operations.
        
        Args:
            patches: List of patch operations to execute
            
        Returns:
            List of PatchResult objects
        """
        results = []
        
        for patch in patches:
            result = self._execute_patch(patch)
            results.append(result)
        
        return results
    
    def _execute_patch(self, patch: PatchOperation) -> PatchResult:
        """Execute a single patch operation.
        
        Args:
            patch: Patch operation to execute
            
        Returns:
            PatchResult with success/failure
        """
        try:
            # Validate file path is within workspace boundary
            file_path = self._validate_path(patch.file_path)
            
            if patch.operation_type == "create":
                return self._create_file(file_path, patch.new_content)
            elif patch.operation_type == "modify":
                return self._modify_file(file_path, patch.new_content, patch.old_content)
            elif patch.operation_type == "delete":
                return self._delete_file(file_path)
            else:
                return PatchResult(
                    ok=False,
                    operation_type=patch.operation_type,
                    file_path=patch.file_path,
                    error=f"Unknown operation type: {patch.operation_type}",
                )
        
        except Exception as e:
            return PatchResult(
                ok=False,
                operation_type=patch.operation_type,
                file_path=patch.file_path,
                error=str(e),
            )
    
    def _validate_path(self, file_path: str) -> Path:
        """Validate file path is within allowed workspace boundaries.
        
        Args:
            file_path: Path to validate
            
        Returns:
            Validated Path object
            
        Raises:
            ValueError: If path is outside allowed boundaries
        """
        # Resolve to absolute path
        target = (self.workspace_path / file_path).resolve()
        
        # Check if within any allowed root
        for root in self.allowed_roots:
            root_resolved = root.resolve()
            if target == root_resolved or root_resolved in target.parents:
                return target
        
        raise ValueError(
            f"File path '{file_path}' escapes workspace boundary. "
            f"Allowed roots: {self.allowed_roots}"
        )
    
    def _create_file(self, file_path: Path, content: str | None) -> PatchResult:
        """Create a new file.
        
        Args:
            file_path: Path to create
            content: File content
            
        Returns:
            PatchResult
        """
        if content is None:
            return PatchResult(
                ok=False,
                operation_type="create",
                file_path=str(file_path),
                error="Cannot create file without content",
            )
        
        # Create parent directories
        file_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write file
        file_path.write_text(content, encoding="utf-8")
        
        return PatchResult(
            ok=True,
            operation_type="create",
            file_path=str(file_path),
            diff=f"Created file: {file_path}",
        )
    
    def _modify_file(
        self,
        file_path: Path,
        new_content: str | None,
        old_content: str | None = None,
    ) -> PatchResult:
        """Modify an existing file.
        
        Args:
            file_path: Path to modify
            new_content: New file content
            old_content: Expected old content (for validation)
            
        Returns:
            PatchResult
        """
        if not file_path.exists():
            return PatchResult(
                ok=False,
                operation_type="modify",
                file_path=str(file_path),
                error=f"File does not exist: {file_path}",
            )
        
        if new_content is None:
            return PatchResult(
                ok=False,
                operation_type="modify",
                file_path=str(file_path),
                error="Cannot modify file without new content",
            )
        
        # Read old content
        actual_old = file_path.read_text(encoding="utf-8")
        
        # Validate old content if provided
        if old_content is not None and actual_old != old_content:
            return PatchResult(
                ok=False,
                operation_type="modify",
                file_path=str(file_path),
                error="File content has changed since planning",
            )
        
        # Generate diff
        diff = PatchGenerator(self.workspace_path).generate_unified_diff(
            actual_old,
            new_content,
            f"a/{file_path.name}",
            f"b/{file_path.name}",
        )
        
        # Write new content
        file_path.write_text(new_content, encoding="utf-8")
        
        return PatchResult(
            ok=True,
            operation_type="modify",
            file_path=str(file_path),
            diff=diff,
        )
    
    def _delete_file(self, file_path: Path) -> PatchResult:
        """Delete a file.
        
        Args:
            file_path: Path to delete
            
        Returns:
            PatchResult
        """
        if not file_path.exists():
            return PatchResult(
                ok=False,
                operation_type="delete",
                file_path=str(file_path),
                error=f"File does not exist: {file_path}",
            )
        
        # Read content for diff
        old_content = file_path.read_text(encoding="utf-8")
        
        # Delete file
        file_path.unlink()
        
        return PatchResult(
            ok=True,
            operation_type="delete",
            file_path=str(file_path),
            diff=f"Deleted file: {file_path}\n\n-{old_content}",
        )

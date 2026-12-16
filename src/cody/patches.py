"""Controlled patch and verification tools for Slice 7 supervised execution."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

from . import workspaces


@dataclass(frozen=True)
class PatchOperation:
    """A single file patch operation."""

    operation_id: str
    operation_type: str  # "create", "modify", "delete"
    file_path: str
    old_content: str | None
    new_content: str | None
    diff: str | None
    description: str


@dataclass(frozen=True)
class VerificationCommand:
    """A verification command to run after patching."""

    command_id: str
    command_type: str  # "test", "lint", "custom"
    command: str
    cwd: str
    timeout_seconds: int
    description: str


@dataclass(frozen=True)
class PatchExecution:
    """Result of executing a patch operation."""

    ok: bool
    operation_id: str
    file_path: str
    operation_type: str
    exit_code: int | None
    stdout: str
    stderr: str
    diff: str | None = None
    error: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class VerificationResult:
    """Result of running a verification command."""

    ok: bool
    command_id: str
    command_type: str
    command: str
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    error: str | None = None
    detail: str | None = None


class PatchExecutor:
    """Executes controlled file patches with path boundary enforcement."""

    def __init__(
        self,
        workspace_path: Path,
        allowed_roots: list[Path] | None = None,
    ):
        self.workspace_path = workspace_path
        self.allowed_roots = allowed_roots

    def apply_patch(
        self,
        operation_type: str,
        file_path: str,
        new_content: str,
        old_content: str | None = None,
        description: str = "",
    ) -> PatchExecution:
        """Apply a single file patch with boundary enforcement."""
        operation_id = uuid.uuid4().hex[:12]

        # Validate operation type
        if operation_type not in ("create", "modify", "delete"):
            return PatchExecution(
                ok=False,
                operation_id=operation_id,
                file_path=file_path,
                operation_type=operation_type,
                exit_code=None,
                stdout="",
                stderr="",
                error="invalid_operation_type",
                detail=f"operation_type must be 'create', 'modify', or 'delete', got '{operation_type}'",
            )

        # Resolve and validate target path
        try:
            target_path = self._resolve_target_path(file_path)
        except (ValueError, workspaces.WorkspaceBoundaryError) as exc:
            return PatchExecution(
                ok=False,
                operation_id=operation_id,
                file_path=file_path,
                operation_type=operation_type,
                exit_code=None,
                stdout="",
                stderr="",
                error="path_validation_failed",
                detail=str(exc),
            )

        # For modify/delete, verify file exists
        if operation_type in ("modify", "delete"):
            if not target_path.exists():
                return PatchExecution(
                    ok=False,
                    operation_id=operation_id,
                    file_path=file_path,
                    operation_type=operation_type,
                    exit_code=None,
                    stdout="",
                    stderr="",
                    error="file_not_found",
                    detail=f"File '{file_path}' does not exist.",
                )
            existing_content = target_path.read_text(encoding="utf-8")
            if operation_type == "modify" and old_content:
                # old_content names the part of the file to replace. A whole-file
                # old_content works the same way; one that does not match is refused
                # rather than overwriting the file.
                if old_content not in existing_content:
                    return PatchExecution(
                        ok=False,
                        operation_id=operation_id,
                        file_path=file_path,
                        operation_type=operation_type,
                        exit_code=None,
                        stdout="",
                        stderr="",
                        error="old_content_not_found",
                        detail=f"The text to replace was not found in '{file_path}'.",
                    )
                replacement = new_content if new_content is not None else ""
                new_content = existing_content.replace(old_content, replacement, 1)
            old_content = existing_content

        # For create, verify file doesn't exist
        if operation_type == "create":
            if target_path.exists():
                return PatchExecution(
                    ok=False,
                    operation_id=operation_id,
                    file_path=file_path,
                    operation_type=operation_type,
                    exit_code=None,
                    stdout="",
                    stderr="",
                    error="file_already_exists",
                    detail=f"File '{file_path}' already exists.",
                )

        # Generate diff
        diff = self._generate_diff(file_path, old_content, new_content) if old_content else None

        # Apply the patch
        try:
            if operation_type == "delete":
                target_path.unlink()
                stdout = f"Deleted: {file_path}"
                stderr = ""
                exit_code = 0
            else:
                # Create parent directories if needed
                target_path.parent.mkdir(parents=True, exist_ok=True)
                # Write new content (handle None as empty string for pure deletions)
                content_to_write = new_content if new_content is not None else ""
                target_path.write_text(content_to_write, encoding="utf-8")
                stdout = f"{'Created' if operation_type == 'create' else 'Modified'}: {file_path}"
                stderr = ""
                exit_code = 0

            return PatchExecution(
                ok=True,
                operation_id=operation_id,
                file_path=file_path,
                operation_type=operation_type,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                diff=diff,
            )
        except OSError as exc:
            return PatchExecution(
                ok=False,
                operation_id=operation_id,
                file_path=file_path,
                operation_type=operation_type,
                exit_code=None,
                stdout="",
                stderr="",
                error="file_write_failed",
                detail=str(exc),
            )

    def _resolve_target_path(self, file_path: str) -> Path:
        """Resolve file path and enforce workspace boundary."""
        if not file_path.strip():
            raise ValueError("file_path is required")

        # Normalize path
        normalized = file_path.replace("\\", "/")
        target = (self.workspace_path / normalized).resolve(strict=False)

        # Check boundary
        if target != self.workspace_path and self.workspace_path not in target.parents:
            raise workspaces.WorkspaceBoundaryError(
                f"File path '{file_path}' escapes workspace boundary."
            )

        return target

    def _generate_diff(
        self,
        file_path: str,
        old_content: str | None,
        new_content: str | None,
    ) -> str:
        """Generate a unified diff between old and new content."""
        import difflib

        old_lines = old_content.splitlines(keepends=True) if old_content else []
        new_lines = new_content.splitlines(keepends=True) if new_content else []

        diff = difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
        )
        return "".join(diff)


class VerificationRunner:
    """Runs verification commands in a controlled environment."""

    def __init__(
        self,
        workspace_path: Path,
        timeout_seconds: int = 60,
    ):
        self.workspace_path = workspace_path
        self.timeout_seconds = timeout_seconds

    def run_command(
        self,
        command_type: str,
        command: str,
        cwd: str = "",
        timeout_seconds: int | None = None,
        description: str = "",
    ) -> VerificationResult:
        """Run a verification command and capture results."""
        command_id = uuid.uuid4().hex[:12]
        timeout = timeout_seconds or self.timeout_seconds
        start_time = time.time()

        # Validate command type
        if command_type not in ("test", "lint", "custom"):
            return VerificationResult(
                ok=False,
                command_id=command_id,
                command_type=command_type,
                command=command,
                exit_code=None,
                stdout="",
                stderr="",
                duration_ms=0,
                error="invalid_command_type",
                detail=f"command_type must be 'test', 'lint', or 'custom', got '{command_type}'",
            )

        # Resolve working directory
        if cwd:
            try:
                run_cwd = self._resolve_cwd(cwd)
            except (ValueError, workspaces.WorkspaceBoundaryError) as exc:
                return VerificationResult(
                    ok=False,
                    command_id=command_id,
                    command_type=command_type,
                    command=command,
                    exit_code=None,
                    stdout="",
                    stderr="",
                    duration_ms=0,
                    error="cwd_validation_failed",
                    detail=str(exc),
                )
        else:
            run_cwd = self.workspace_path

        # Run the command
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=run_cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            duration_ms = int((time.time() - start_time) * 1000)

            return VerificationResult(
                ok=completed.returncode == 0,
                command_id=command_id,
                command_type=command_type,
                command=command,
                exit_code=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
                duration_ms=duration_ms,
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((time.time() - start_time) * 1000)
            return VerificationResult(
                ok=False,
                command_id=command_id,
                command_type=command_type,
                command=command,
                exit_code=None,
                stdout=exc.stdout or "" if exc.stdout else "",
                stderr=exc.stderr or "" if exc.stderr else "",
                duration_ms=duration_ms,
                error="command_timeout",
                detail=f"Command timed out after {timeout} seconds.",
            )
        except OSError as exc:
            duration_ms = int((time.time() - start_time) * 1000)
            return VerificationResult(
                ok=False,
                command_id=command_id,
                command_type=command_type,
                command=command,
                exit_code=None,
                stdout="",
                stderr="",
                duration_ms=duration_ms,
                error="command_execution_failed",
                detail=str(exc),
            )

    def _resolve_cwd(self, cwd: str) -> Path:
        """Resolve cwd and enforce workspace boundary."""
        target = (self.workspace_path / cwd).resolve(strict=False)
        if target != self.workspace_path and self.workspace_path not in target.parents:
            raise workspaces.WorkspaceBoundaryError(
                f"Working directory '{cwd}' escapes workspace boundary."
            )
        if not target.exists():
            raise FileNotFoundError(f"Working directory '{cwd}' does not exist.")
        if not target.is_dir():
            raise NotADirectoryError(f"Working directory '{cwd}' is not a directory.")
        return target


def apply_patches(
    workspace_ref: str,
    patches: list[dict],
    allowed_roots: list[Path] | None = None,
) -> dict:
    """Apply multiple patches to a workspace.

    Args:
        workspace_ref: Path to workspace root.
        patches: List of patch operations with keys:
            - operation_type: "create", "modify", or "delete"
            - file_path: Relative path to file
            - new_content: New file content (for create/modify)
            - description: Optional description of the change
        allowed_roots: Optional list of allowed workspace roots.

    Returns:
        Dictionary with:
            - ok: True if all patches succeeded
            - results: List of PatchExecution results
            - summary: Summary of changes
    """
    workspace_path, _ = workspaces.resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    executor = PatchExecutor(workspace_path, allowed_roots=allowed_roots)

    results: list[PatchExecution] = []
    success_count = 0

    for patch in patches:
        operation_type = str(patch.get("operation_type", "")).strip()
        file_path = str(patch.get("file_path", "")).strip()
        new_content = patch.get("new_content")
        old_content = patch.get("old_content")
        description = str(patch.get("description", "")).strip()

        result = executor.apply_patch(
            operation_type=operation_type,
            file_path=file_path,
            new_content=new_content,
            old_content=old_content,
            description=description,
        )
        results.append(result)
        if result.ok:
            success_count += 1

    return {
        "ok": all(r.ok for r in results),
        "results": [
            {
                "ok": r.ok,
                "operation_id": r.operation_id,
                "file_path": r.file_path,
                "operation_type": r.operation_type,
                "exit_code": r.exit_code,
                "stdout": r.stdout,
                "stderr": r.stderr,
                "error": r.error,
                "detail": r.detail,
            }
            for r in results
        ],
        "summary": {
            "total": len(patches),
            "success": success_count,
            "failed": len(patches) - success_count,
        },
    }


def run_verification(
    workspace_ref: str,
    command_type: str,
    command: str,
    cwd: str = "",
    timeout_seconds: int = 60,
    allowed_roots: list[Path] | None = None,
) -> dict:
    """Run a verification command in a workspace.

    Args:
        workspace_ref: Path to workspace root.
        command_type: "test", "lint", or "custom".
        command: Shell command to execute.
        cwd: Optional working directory relative to workspace.
        timeout_seconds: Command timeout in seconds.
        allowed_roots: Optional list of allowed workspace roots.

    Returns:
        Dictionary with verification result.
    """
    workspace_path, _ = workspaces.resolve_workspace_ref(workspace_ref, allowed_roots=allowed_roots)
    runner = VerificationRunner(workspace_path, timeout_seconds=timeout_seconds)

    result = runner.run_command(
        command_type=command_type,
        command=command,
        cwd=cwd,
        timeout_seconds=timeout_seconds,
    )

    return {
        "ok": result.ok,
        "command_id": result.command_id,
        "command_type": result.command_type,
        "command": result.command,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "duration_ms": result.duration_ms,
        "error": result.error,
        "detail": result.detail,
    }

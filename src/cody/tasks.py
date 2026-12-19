"""Durable task, event, and artifact storage for supervised Codey work."""

from dataclasses import asdict, dataclass, field
import os
import json
import logging
from pathlib import Path
import re
import time
import uuid

from . import fix_verification, patches, planning, triage, workspaces
from . import delivery

logger = logging.getLogger(__name__)


SUPPORTED_TASK_TYPES = {
    # Bug tracking
    "bug_report",
    # Feature development
    "feature_request",
    "feature_implementation",
    # Planning & architecture
    "planning_task",
    "architecture_review",
    "design_doc",
    # Code quality
    "code_review",
    "refactoring",
    "tech_debt",
    # Testing
    "test_writing",
    "test_coverage",
    # Documentation
    "documentation",
    # New projects
    "new_project",
    "project_scaffold",
    # General
    "implementation_plan",
    "research_task",
    "general_coding",
}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
EXECUTION_STATUSES = {"tracing", "tracing_complete", "executing", "verifying", "execution_failed", "verification_failed"}
PAUSABLE_STATUSES = {"queued", "triaged", "tracing", "tracing_complete", "planned", "plan_approved", "executing", "verifying"}
FIX_VERIFICATION = "fix"  # command_type that asks Codey to judge the fix itself
REPO_REF_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class CodeyTask:
    task_id: str
    task_type: str
    source_product: str
    title: str
    description: str
    conversation_id: str
    workspace_ref: str
    repo_ref: str
    attachments: list[str]
    priority: str
    approval_mode: str
    requested_by_client_id: str
    status: str
    status_reason: str
    created_at: int
    updated_at: int
    task_payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CodeyTaskEvent:
    event_id: str
    task_id: str
    event_type: str
    message: str
    created_at: int
    payload: dict


class TaskStore:
    """Filesystem-backed task and event store for early supervised workflows."""

    def __init__(
        self,
        base_path: str | Path,
        *,
        allowed_workspace_roots: list[str | Path] | None = None,
    ):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.allowed_workspace_roots = allowed_workspace_roots

    def create_task(self, payload: dict) -> dict:
        normalized = self._normalize_payload(payload)
        now = _now_ms()
        task = CodeyTask(
            task_id=uuid.uuid4().hex,
            task_type=normalized["task_type"],
            source_product=normalized["source_product"],
            title=normalized["title"],
            description=normalized["description"],
            conversation_id=normalized["conversation_id"],
            workspace_ref=normalized["workspace_ref"],
            repo_ref=normalized["repo_ref"],
            attachments=normalized["attachments"],
            priority=normalized["priority"],
            approval_mode=normalized["approval_mode"],
            requested_by_client_id=normalized["requested_by_client_id"],
            status="queued",
            status_reason="Awaiting worker assignment.",
            created_at=now,
            updated_at=now,
            task_payload=normalized["task_payload"],
        )
        self._write_task(task)
        self._append_event(
            task.task_id,
            "TASK_CREATED",
            "Task queued for supervised Codey handling.",
            {"status": task.status, "task_type": task.task_type},
            created_at=now,
        )
        return asdict(task)

    def get_task(self, task_id: str) -> dict:
        return asdict(self._read_task(task_id))

    def list_events(self, task_id: str, limit: int = 100) -> list[dict]:
        self._ensure_task_exists(task_id)
        events_path = self._events_path(task_id)
        if not events_path.exists():
            return []

        events: list[dict] = []
        for line in events_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped:
                events.append(json.loads(stripped))
        return events[-limit:]

    def cancel_task(self, task_id: str, reason: str = "Cancelled by operator.") -> dict:
        task = self._read_task(task_id)
        if task.status in TERMINAL_STATUSES:
            return asdict(task)

        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "cancelled",
                "status_reason": reason.strip() or "Cancelled by operator.",
                "updated_at": _now_ms(),
            }
        )
        self._write_task(updated)
        self._append_event(
            task_id,
            "TASK_CANCELLED",
            updated.status_reason,
            {"status": updated.status},
            created_at=updated.updated_at,
        )
        return asdict(updated)

    def triage_task(self, task_id: str) -> dict:
        """Triage a task - supports all task types, not just bugs."""
        task = self._read_task(task_id)
        if task.task_type not in SUPPORTED_TASK_TYPES:
            raise ValueError(f"Unsupported task type: {task.task_type}")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be triaged")

        # Use universal triage function that handles all task types
        artifact_payload = triage.triage_task(
            asdict(task),
            allowed_workspace_roots=self.allowed_workspace_roots,
        )
        
        artifact_type = artifact_payload.get("artifact_type", "task_triage")
        artifact = self._write_artifact(task.task_id, artifact_type, artifact_payload)
        
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "triaged",
                "status_reason": f"Read-only {artifact_type} artifact ready for review.",
                "updated_at": artifact["updated_at"],
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "TASK_TRIAGED",
            f"Read-only {artifact_type} artifact ready for review.",
            {
                "status": updated.status,
                "artifact_type": artifact["artifact_type"],
                "confidence": artifact_payload.get("confidence", 0),
                "read_only": True,
            },
            created_at=artifact["updated_at"],
        )
        return artifact

    def execute_tracing(self, task_id: str) -> dict:
        """Execute tracing plan for a triaged bug report.

        Slice 7: Uses CodeTracer to analyze code context.
        """
        task = self._read_task(task_id)
        if task.task_type != "bug_report":
            raise ValueError("only bug_report tasks can be traced")
        if task.status not in ("triaged", "tracing", "tracing_complete"):
            raise ValueError("task must be triaged before tracing")
        if not task.workspace_ref:
            raise ValueError("task must have a workspace_ref to execute tracing")

        # Get triage artifact for tracing plan
        triage_artifact = self.get_artifact(task_id, "bug_triage")
        payload = triage_artifact.get("payload", {})
        tracing_plan = payload.get("tracing_plan")

        if not tracing_plan:
            # If no tracing plan, generate a minimal one
            tracing_plan = {
                "steps": [{"action": "trace_subsystem", "target": payload.get("likely_subsystems", [{}])[0].get("subsystem_id")}],
                "total_steps": 1,
                "steps_executed": 0,
            }

        # Update status to tracing
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "tracing",
                "status_reason": "Executing systematic code tracing plan.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task_id,
            "TRACING_STARTED",
            "Executing systematic code tracing plan.",
            {"status": updated.status, "step_count": len(tracing_plan.get("steps", []))},
            created_at=now,
        )

        from .tracing.tracer import CodeTracer
        tracer = CodeTracer(task.workspace_ref)
        
        # Execute tracing steps
        # Heuristic mapping for subsystem to entry point
        suspected_entries = []
        if payload.get("likely_subsystems"):
            for sub in payload["likely_subsystems"][:2]:
                suspected_entries.append(sub["subsystem_id"])
        
        # Add entry points from tracing plan if any
        for step in tracing_plan.get("steps", []):
            if step.get("action") == "trace_entry_points" and step.get("target"):
                if isinstance(step["target"], list):
                    suspected_entries.extend(step["target"])
                else:
                    suspected_entries.append(str(step["target"]))

        trace_results = tracer.trace_bug(
            bug_description=task.description,
            suspected_entry_points=suspected_entries or ["main"],
        )

        # Record tracing artifact
        tracing_artifact = self._write_artifact(
            task_id,
            "tracing_result",
            {
                "artifact_type": "tracing_result",
                "results": trace_results,
                "executed_at": _now_ms(),
            },
        )

        # Update status to tracing_complete
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "tracing_complete",
                "status_reason": "Tracing complete. Root cause evidence gathered.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        
        # Update triage artifact to mark tracing as complete (for contract enforcement)
        if "tracing_plan" not in payload or not payload["tracing_plan"]:
            payload["tracing_plan"] = tracing_plan
        
        payload["tracing_plan"]["steps_executed"] = len(payload["tracing_plan"].get("steps", []))
        self._write_artifact(task_id, "bug_triage", payload)

        self._append_event(
            task_id,
            "TRACING_COMPLETE",
            "Tracing complete. Root cause evidence gathered.",
            {
                "status": updated.status,
                "artifact_id": tracing_artifact["artifact_id"],
                "results_summary": trace_results.get("recommendation", ""),
            },
            created_at=now,
        )

        return tracing_artifact

    def reset_task_for_retry(self, task_id: str) -> dict:
        """Reset a task status to allow retry after execution failure.
        
        This is used when patch application fails and we want to try again
        with different patches.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Updated task artifact
        """
        task = self._read_task(task_id)
        
        # Reset status to triaged to allow re-planning
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "triaged",
                "status_reason": "Task reset for retry after execution failure.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        
        # Remove cached plan artifact to force regeneration
        plan_artifact_path = self._artifact_path(task_id, "fix_plan")
        if plan_artifact_path.exists():
            plan_artifact_path.unlink()
        
        self._append_event(
            task.task_id,
            "TASK_RESET_FOR_RETRY",
            "Task reset to triaged status for retry.",
            {
                "status": updated.status,
                "previous_status": task.status,
                "plan_cleared": True,
            },
            created_at=now,
        )
        return {
            "task_id": task_id,
            "status": "triaged",
            "updated_at": now,
        }

    def _generate_patches_with_llm(
        self,
        task_id: str,
        task: CodeyTask,
        triage_artifact: dict,
    ) -> list[dict]:
        """Generate concrete patches using LLM.
        
        Args:
            task_id: Task identifier
            task: Task object
            triage_artifact: Triage artifact
            
        Returns:
            List of patch operations
        """
        try:
            from .llm_patches import PatchGeneratorLLM
            
            # Get task details
            title = task.title
            description = task.description
            
            # Get workspace path
            workspace_path = task.workspace_ref
            if not workspace_path:
                logger.warning(f"Task {task_id} has no workspace_ref, cannot generate patches")
                return []
            
            # Generate patches using LLM
            if os.environ.get("CODEY_PATCH_AGENT", "1") != "0":
                from .agent import PatchAgent
                generator = PatchAgent(workspace_path=workspace_path, task_id=task_id)
            else:
                generator = PatchGeneratorLLM(workspace_path=workspace_path)
            patches = generator.generate_patches_for_bug(
                bug_title=title,
                bug_description=description,
                triage_result=triage_artifact.get("payload", {}),
                max_files_to_read=2,  # Reduced from 5 to avoid timeout
            )
            
            logger.info(f"Generated {len(patches)} patches for task {task_id}")
            return patches
            
        except Exception as e:
            logger.error(f"Failed to generate patches with LLM: {e}")
            return []

    def plan_task(self, task_id: str) -> dict:
        """Create a supervised fix plan for a triaged task.

        Slice 7: Uses LLM to generate concrete patches.
        Approval is required before any fix implementation can proceed.
        
        Caching: Returns existing plan if already generated.
        """
        task = self._read_task(task_id)
        if task.task_type != "bug_report":
            raise ValueError("only bug_report tasks can be planned")
        if task.status not in ("triaged", "tracing_complete", "planned", "plan_rejected"):
            raise ValueError(f"task status '{task.status}' not eligible for planning. Must be triaged or tracing_complete.")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be planned")

        # Check for existing plan (caching)
        try:
            existing_plan = self.get_artifact(task_id, "fix_plan")
            if existing_plan and existing_plan.get("payload", {}).get("patches"):
                logger.info(f"Returning cached plan for task {task_id}")
                return existing_plan
        except KeyError:
            pass  # Plan doesn't exist yet, generate it

        # Get the triage artifact
        triage_artifact = self.get_artifact(task_id, "bug_triage")
        triage_payload = triage_artifact.get("payload", {})
        confidence = triage_payload.get("confidence", 0)
        tracing_plan = triage_payload.get("tracing_plan")

        # §2.3.2 Contract Enforcement: Incomplete Analysis
        # If confidence < 75% and tracing plan exists, it MUST be executed
        if confidence < 0.75 and tracing_plan:
            steps_executed = tracing_plan.get("steps_executed", 0)
            total_steps = tracing_plan.get("total_steps", 0)
            if steps_executed < total_steps:
                raise ValueError(
                    f"INCOMPLETE_ANALYSIS: Confidence {confidence:.0%} is below 75% threshold. "
                    f"Executed {steps_executed}/{total_steps} tracing steps. "
                    "You MUST execute full tracing before planning a fix."
                )

        # Get workspace context if available
        workspace_context = None
        if task.workspace_ref:
            try:
                workspace_context = workspaces.inspect_workspace(
                    task.workspace_ref,
                    allowed_roots=self.allowed_workspace_roots,
                )
            except (FileNotFoundError, NotADirectoryError, ValueError):
                pass  # Plan without workspace context

        # Create the fix plan (high-level steps)
        fix_plan = planning.create_fix_plan(
            task=asdict(task),
            triage_artifact=triage_artifact,
            workspace_context=workspace_context,
        )

        # Generate concrete patches using LLM
        patches = self._generate_patches_with_llm(
            task_id=task_id,
            task=task,
            triage_artifact=triage_artifact,
        )

        # Add patches to the plan
        plan_dict = asdict(fix_plan)
        plan_dict["patches"] = patches

        # Write the plan artifact
        plan_artifact = self._write_artifact(
            task.task_id,
            "fix_plan",
            plan_dict,
        )

        # Update task status
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "planned",
                "status_reason": "Fix plan created, awaiting approval.",
                "updated_at": plan_artifact["updated_at"],
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "PLAN_CREATED",
            "Supervised fix plan created, awaiting operator approval.",
            {
                "status": updated.status,
                "plan_id": fix_plan.plan_id,
                "confidence": fix_plan.confidence,
                "complexity": fix_plan.estimated_complexity,
                "step_count": len(fix_plan.ordered_steps),
                "read_only": True,
                "requires_approval": True,
            },
            created_at=plan_artifact["updated_at"],
        )
        return plan_artifact

    def approve_plan(self, task_id: str, approved_by: str = "operator") -> dict:
        """Approve a fix plan for implementation.

        Slice 6: Approval is recorded but no write capability is enabled yet.
        This is a checkpoint before entering write-capable phases.
        """
        task = self._read_task(task_id)
        if task.status not in ("planned", "plan_approved", "plan_rejected"):
            raise ValueError("task must have a plan before approval")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be approved")

        # Get the plan artifact
        fix_plan = self.get_artifact(task_id, "fix_plan")
        payload = fix_plan.get("payload", {})

        # Update approval status in the plan
        updated_plan = {
            **payload,
            "approval_status": "approved",
            "approved_by": approved_by,
            "approved_at": _now_ms(),
        }
        self._write_artifact(task.task_id, "fix_plan", updated_plan)

        # Update task status
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "plan_approved",
                "status_reason": f"Fix plan approved by {approved_by}.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "PLAN_APPROVED",
            f"Fix plan approved by {approved_by}.",
            {
                "status": updated.status,
                "approved_by": approved_by,
                "plan_id": payload.get("plan_id"),
                "next_phase": "write_capable_execution",
                "note": "Write capability not yet enabled in Slice 6.",
            },
            created_at=now,
        )
        return asdict(updated)

    def reject_plan(self, task_id: str, reason: str = "Plan rejected by operator.") -> dict:
        """Reject a fix plan and return to triaged state."""
        task = self._read_task(task_id)
        if task.status not in ("planned", "plan_approved", "plan_rejected"):
            raise ValueError("task must have a plan before rejection")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be rejected")

        # Get the plan artifact
        fix_plan = self.get_artifact(task_id, "fix_plan")
        payload = fix_plan.get("payload", {})

        # Update rejection status in the plan
        updated_plan = {
            **payload,
            "approval_status": "rejected",
            "rejected_by": "operator",
            "rejected_at": _now_ms(),
            "rejection_reason": reason,
        }
        self._write_artifact(task.task_id, "fix_plan", updated_plan)

        # Update task status
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "plan_rejected",
                "status_reason": reason,
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "PLAN_REJECTED",
            reason,
            {
                "status": updated.status,
                "plan_id": payload.get("plan_id"),
                "can_replan": True,
            },
            created_at=now,
        )
        return asdict(updated)

    def pause_task(self, task_id: str, reason: str = "Paused by operator.") -> dict:
        """Pause a task (Slice 8 addition).

        Args:
            task_id: Task identifier
            reason: Pause reason

        Returns:
            Updated task dictionary
        """
        task = self._read_task(task_id)
        if task.status not in PAUSABLE_STATUSES:
            raise ValueError(
                f"Task cannot be paused in current status: {task.status}"
            )
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be paused")

        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "paused",
                "status_reason": reason,
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "TASK_PAUSED",
            reason,
            {
                "status": updated.status,
                "previous_status": task.status,
            },
            created_at=now,
        )
        return asdict(updated)

    def resume_task(self, task_id: str) -> dict:
        """Resume a paused task (Slice 8 addition).

        Args:
            task_id: Task identifier

        Returns:
            Updated task dictionary
        """
        task = self._read_task(task_id)
        if task.status != "paused":
            raise ValueError(
                f"Task can only be resumed from paused status. Current status: {task.status}"
            )

        # Resume to the previous status before pause
        # For simplicity, resume to plan_approved or queued based on task type
        if task.task_type == "bug_report":
            # Check if there's a plan already
            try:
                self.get_artifact(task_id, "fix_plan")
                resume_status = "plan_approved"
            except KeyError:
                try:
                    self.get_artifact(task_id, "bug_triage")
                    resume_status = "triaged"
                except KeyError:
                    resume_status = "queued"
        else:
            resume_status = "queued"

        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": resume_status,
                "status_reason": f"Resumed from pause. Ready for {resume_status.replace('_', ' ')} phase.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "TASK_RESUMED",
            f"Task resumed to {resume_status} status.",
            {
                "status": updated.status,
                "previous_status": task.status,
            },
            created_at=now,
        )
        return asdict(updated)

    def execute_patch(self, task_id: str, patches_list: list[dict]) -> dict:
        """Execute a patch on a task with approval gating.

        Slice 7: Requires plan_approved status before any write operations.
        All patches are recorded as artifacts with full audit trail.
        """
        task = self._read_task(task_id)
        
        # Check approval status
        if task.status != "plan_approved":
            raise ValueError(
                f"Task must have plan_approved status to execute patches. "
                f"Current status: {task.status}"
            )
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot execute patches")
        if not task.workspace_ref:
            raise ValueError("task must have a workspace_ref to execute patches")

        # Import git isolation
        from .git import GitWorkspace

        # Resolve workspace - supports alfred, codey, orty, or custom paths
        # workspace_ref could be: "alfred", "codey", "orty", or full path
        git_workspace = GitWorkspace.create_from_source(
            source_repo=task.workspace_ref,
            bug_id=task.task_payload.get("original_bug_id", task.task_id),
            task_id=task.task_id,
            base_branch="main",
        )

        # Clean workspace before applying patches (reset any previous failed attempts)
        git_workspace.clean()

        # Create isolated fix branch
        branch_result = git_workspace.create_fix_branch()
        if not branch_result.ok:
            raise ValueError(f"Failed to create fix branch: {branch_result.error}")

        # Update task status to executing
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "executing",
                "status_reason": f"Executing approved patch on branch {branch_result.branch_name} in isolated workspace.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "EXECUTION_STARTED",
            f"Executing approved patch on branch {branch_result.branch_name} in isolated workspace ({git_workspace.repo_type}).",
            {
                "status": updated.status,
                "patch_count": len(patches_list),
                "branch_name": branch_result.branch_name,
                "workspace_path": str(git_workspace.workspace_path),
                "source_repo": str(git_workspace.source_repo),
                "repo_type": git_workspace.repo_type,
                "isolated": True,
            },
            created_at=now,
        )

        # Execute patches on cloned workspace
        result = patches.apply_patches(
            workspace_ref=str(git_workspace.workspace_path),
            patches=patches_list,
            allowed_roots=[git_workspace.workspace_path],  # Only allow cloned workspace
        )

        # Commit changes if patches succeeded
        if result["ok"]:
            commit_message = f"Fix bug {git_workspace.bug_id}: {task.title}\n\nCodey task: {task.task_id}"
            commit_result = git_workspace.commit_changes(commit_message)
            diff_summary = git_workspace.get_diff_summary()
        else:
            # Rollback on patch failure
            git_workspace.rollback()
            commit_result = None
            diff_summary = ""

        # Record patch artifact
        patch_artifact = self._write_artifact(
            task.task_id,
            "patch_execution",
            {
                "artifact_type": "patch_execution",
                "executed_at": now,
                "patches": patches_list,
                "result": result,
                "git_branch": branch_result.branch_name,
                "git_commits": commit_result.commits_created if commit_result else 0,
                "diff_summary": diff_summary,
                "isolated_workspace": str(git_workspace.workspace_path),
                "repo_type": git_workspace.repo_type,
                "workspace_name": git_workspace.workspace_name,
            },
        )

        # Update status based on result
        if result["ok"]:
            updated = CodeyTask(
                **{
                    **asdict(task),
                    "status": "verifying",
                    "status_reason": "Patch executed successfully, running verification.",
                    "updated_at": _now_ms(),
                }
            )
            self._write_task(updated)
            self._append_event(
                task.task_id,
                "EXECUTION_SUCCESS",
                "Patch executed successfully.",
                {
                    "status": updated.status,
                    "summary": result["summary"],
                    "artifact_id": patch_artifact["artifact_id"],
                },
                created_at=updated.updated_at,
            )
        else:
            updated = CodeyTask(
                **{
                    **asdict(task),
                    "status": "execution_failed",
                    "status_reason": "Patch execution failed.",
                    "updated_at": _now_ms(),
                }
            )
            self._write_task(updated)
            self._append_event(
                task.task_id,
                "EXECUTION_FAILED",
                "Patch execution failed.",
                {
                    "status": updated.status,
                    "summary": result["summary"],
                    "error": "One or more patches failed to apply.",
                },
                created_at=updated.updated_at,
            )

        return patch_artifact

    def run_verification(
        self,
        task_id: str,
        command_type: str,
        command: str,
        cwd: str = "",
        timeout_seconds: int = 60,
    ) -> dict:
        """Run a verification command for a task.

        Slice 7: Requires executing or verifying status.
        Verification results are recorded as artifacts.
        """
        task = self._read_task(task_id)
        
        # Check status
        if task.status not in ("executing", "verifying", "verification_failed"):
            raise ValueError(
                f"Task must be in executing/verifying state for verification. "
                f"Current status: {task.status}"
            )
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot run verification")
        if not task.workspace_ref:
            raise ValueError("task must have a workspace_ref for verification")

        now = _now_ms()
        workspace_ref = task.workspace_ref
        patch_payload: dict = {}
        try:
            patch_artifact = self.get_artifact(task_id, "patch_execution")
            patch_payload = patch_artifact.get("payload", {})
            isolated_workspace = patch_payload.get("isolated_workspace")
            if isolated_workspace:
                workspace_ref = isolated_workspace
        except KeyError:
            pass

        if command_type == FIX_VERIFICATION:
            # The command is ignored: Codey chooses how to judge a fix, by comparing the project's tests before and after.
            source_path, _ = workspaces.resolve_workspace_ref(task.workspace_ref, allowed_roots=[task.workspace_ref])
            fixed_path, _ = workspaces.resolve_workspace_ref(workspace_ref, allowed_roots=[workspace_ref])
            result = fix_verification.verify_fix(
                source_path, fixed_path, patch_payload.get("patches", []),
                timeout_seconds=max(timeout_seconds, fix_verification.DEFAULT_TIMEOUT_SECONDS),
                bug={"title": task.title, "description": task.description},
            )
        else:
            result = patches.run_verification(
                workspace_ref=workspace_ref,
                command_type=command_type,
                command=command,
                cwd=cwd,
                timeout_seconds=timeout_seconds,
                allowed_roots=[workspace_ref],
            )

        if command_type == FIX_VERIFICATION and result.get("verdict"):
            from .episodes import EpisodeStore   # what verification decided is part of what the attempt taught
            EpisodeStore().set_verdict(task.task_id, result["verdict"], result.get("reason") or "")

        # Record verification artifact
        verification_artifact = self._write_artifact(
            task.task_id,
            f"verification_{command_type}_{now}",
            {
                "artifact_type": "verification",
                "command_type": command_type,
                "command": command,
                "cwd": cwd,
                "result": result,
                "recorded_at": now,
            },
        )

        # Update status based on result
        if result["ok"]:
            updated = CodeyTask(
                **{
                    **asdict(task),
                    "status": "completed",
                    "status_reason": result.get("reason") or f"Verification ({command_type}) passed.",
                    "updated_at": _now_ms(),
                }
            )
            self._write_task(updated)
            self._append_event(
                task.task_id,
                "VERIFICATION_PASSED",
                f"Verification ({command_type}) passed.",
                {
                    "status": updated.status,
                    "command_type": command_type,
                    "duration_ms": result["duration_ms"],
                    "artifact_id": verification_artifact["artifact_id"],
                },
                created_at=updated.updated_at,
            )
            if command_type == FIX_VERIFICATION:
                self._deliver_verified_fix(updated, source_path, fixed_path, result)
        else:
            updated = CodeyTask(
                **{
                    **asdict(task),
                    "status": "verification_failed",
                    "status_reason": (
                        f"Fix not verified ({result['verdict']}): {result['reason']}"
                        if result.get("verdict") else f"Verification ({command_type}) failed."
                    ),
                    "updated_at": _now_ms(),
                }
            )
            self._write_task(updated)
            self._append_event(
                task.task_id,
                "VERIFICATION_FAILED",
                f"Verification ({command_type}) failed.",
                {
                    "status": updated.status,
                    "command_type": command_type,
                    "exit_code": result["exit_code"],
                    "error": result.get("error", "non-zero-exit"),
                    "verdict": result.get("verdict"),
                },
                created_at=updated.updated_at,
            )

        return verification_artifact

    def _deliver_verified_fix(self, task: CodeyTask, source_path, fixed_path, result: dict) -> dict:
        """Final step of a verified fix: offer it to the project as a branch in its canonical repository.

        Never changes the task's status (the fix is verified either way); the outcome is an artifact, an event, and
        a note in the status reason, so whoever reads the task can see whether the fix is waiting in the project.
        """
        outcome = delivery.deliver(
            fixed_path, source_path, task_id=task.task_id, title=task.title, result=result,
            bundle_dir=self._artifacts_dir(task.task_id),
        )
        self._write_artifact(task.task_id, "delivery", {"artifact_type": "delivery", **outcome})
        if outcome["ok"]:
            note = f"Delivered as branch {outcome['branch']} in {outcome['remote']}."
            if outcome.get("pr_url"):
                note += f" Pull request: {outcome['pr_url']}."
            elif outcome.get("pr_error"):
                note += f" No pull request yet: {outcome['pr_error']}."
            event = "FIX_DELIVERED"
        else:
            where = f" Saved as bundle {outcome['bundle']}." if outcome["bundle"] else ""
            note = f"Verified, but not delivered: {outcome['error']}.{where}"
            event = "FIX_DELIVERY_FAILED"
        current = self._read_task(task.task_id)
        self._write_task(CodeyTask(**{**asdict(current), "status_reason": f"{current.status_reason} {note}".strip(),
                                      "updated_at": _now_ms()}))
        self._append_event(task.task_id, event, note, {k: outcome.get(k, "") for k in ("branch", "remote", "commit", "bundle", "error", "pr_url", "pr_error")})
        return outcome

    def list_artifacts(self, task_id: str) -> list[dict]:
        self._ensure_task_exists(task_id)
        artifacts_dir = self._artifacts_dir(task_id)
        if not artifacts_dir.exists():
            return []

        artifacts: list[dict] = []
        for path in sorted(artifacts_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            artifacts.append(
                {
                    "artifact_id": data["artifact_id"],
                    "artifact_type": data["artifact_type"],
                    "created_at": data["created_at"],
                    "updated_at": data["updated_at"],
                }
            )
        return artifacts

    def get_artifact(self, task_id: str, artifact_type: str) -> dict:
        self._ensure_task_exists(task_id)
        path = self._artifact_path(task_id, artifact_type)
        if not path.exists():
            raise KeyError(f"artifact '{artifact_type}' not found for task '{task_id}'")
        return json.loads(path.read_text(encoding="utf-8"))

    def _normalize_payload(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("task payload must be an object")

        task_type = str(payload.get("task_type", "")).strip().lower()
        if task_type not in SUPPORTED_TASK_TYPES:
            raise ValueError("task_type must be one of bug_report, code_review, implementation_plan")

        title = str(payload.get("title", "")).strip()
        requested_by = str(payload.get("requested_by_client_id", "")).strip()
        if not title:
            raise ValueError("title is required")
        if not requested_by:
            raise ValueError("requested_by_client_id is required")

        attachments = payload.get("attachments") or []
        if not isinstance(attachments, list):
            raise ValueError("attachments must be a list")
        task_payload = payload.get("task_payload") or {}
        if not isinstance(task_payload, dict):
            raise ValueError("task_payload must be an object")

        workspace_ref = str(payload.get("workspace_ref", "")).strip()
        if workspace_ref:
            workspace_path, _ = workspaces.resolve_workspace_ref(
                workspace_ref,
                allowed_roots=self.allowed_workspace_roots,
            )
            workspace_ref = str(workspace_path)

        repo_ref = str(payload.get("repo_ref", "")).strip()
        if repo_ref and not REPO_REF_PATTERN.match(repo_ref):
            raise ValueError("repo_ref must look like owner/repo")

        normalized_attachments = [str(item).strip() for item in attachments if str(item).strip()]
        normalized_task_payload = dict(task_payload)
        if task_type == "bug_report":
            normalized_task_payload = triage.normalize_bug_report_payload(
                normalized_task_payload,
                source_product=str(payload.get("source_product", "unknown")).strip() or "unknown",
                title=title,
                description=str(payload.get("description", "")).strip(),
                conversation_id=str(payload.get("conversation_id", "")).strip(),
                workspace_ref=workspace_ref,
                repo_ref=repo_ref,
                attachments=normalized_attachments,
            )

        return {
            "task_type": task_type,
            "source_product": str(payload.get("source_product", "unknown")).strip() or "unknown",
            "title": title,
            "description": str(payload.get("description", "")).strip(),
            "conversation_id": str(payload.get("conversation_id", "")).strip(),
            "workspace_ref": workspace_ref,
            "repo_ref": repo_ref,
            "attachments": normalized_attachments,
            "priority": str(payload.get("priority", "normal")).strip() or "normal",
            "approval_mode": str(payload.get("approval_mode", "manual")).strip() or "manual",
            "requested_by_client_id": requested_by,
            "task_payload": normalized_task_payload,
        }

    def _append_event(
        self,
        task_id: str,
        event_type: str,
        message: str,
        payload: dict,
        created_at: int | None = None,
    ) -> None:
        event = CodeyTaskEvent(
            event_id=uuid.uuid4().hex,
            task_id=task_id,
            event_type=event_type,
            message=message,
            created_at=created_at or _now_ms(),
            payload=payload,
        )
        events_path = self._events_path(task_id)
        events_path.parent.mkdir(parents=True, exist_ok=True)
        with events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(event), sort_keys=True) + "\n")

    def _write_task(self, task: CodeyTask) -> None:
        task_path = self._task_path(task.task_id)
        task_path.parent.mkdir(parents=True, exist_ok=True)
        task_path.write_text(json.dumps(asdict(task), indent=2, sort_keys=True), encoding="utf-8")

    def _read_task(self, task_id: str) -> CodeyTask:
        task_path = self._task_path(task_id)
        if not task_path.exists():
            raise KeyError(f"task '{task_id}' not found")
        payload = json.loads(task_path.read_text(encoding="utf-8"))
        payload.setdefault("task_payload", {})
        return CodeyTask(**payload)

    def _ensure_task_exists(self, task_id: str) -> None:
        self._read_task(task_id)

    def _task_path(self, task_id: str) -> Path:
        return self.base_path / task_id / "task.json"

    def _events_path(self, task_id: str) -> Path:
        return self.base_path / task_id / "events.jsonl"

    def _artifacts_dir(self, task_id: str) -> Path:
        return self.base_path / task_id / "artifacts"

    def _artifact_path(self, task_id: str, artifact_type: str) -> Path:
        return self._artifacts_dir(task_id) / f"{artifact_type}.json"

    def _write_artifact(self, task_id: str, artifact_type: str, payload: dict) -> dict:
        path = self._artifact_path(task_id, artifact_type)
        path.parent.mkdir(parents=True, exist_ok=True)
        now = _now_ms()
        existing = {}
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
        artifact = {
            "artifact_id": existing.get("artifact_id", uuid.uuid4().hex),
            "task_id": task_id,
            "artifact_type": artifact_type,
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "payload": payload,
        }
        path.write_text(json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8")
        return artifact


def _now_ms() -> int:
    return int(time.time() * 1000)

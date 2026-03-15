"""Durable task, event, and artifact storage for supervised Codey work."""

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
import time
import uuid

from . import patches, planning, triage, workspaces


SUPPORTED_TASK_TYPES = {
    "bug_report",
    "code_review",
    "implementation_plan",
}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
EXECUTION_STATUSES = {"executing", "verifying", "execution_failed", "verification_failed"}
PAUSABLE_STATUSES = {"queued", "triaged", "planned", "plan_approved", "executing", "verifying"}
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
        task = self._read_task(task_id)
        if task.task_type != "bug_report":
            raise ValueError("only bug_report tasks can be triaged")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be triaged")

        artifact_payload = triage.triage_bug_report(
            asdict(task),
            allowed_workspace_roots=self.allowed_workspace_roots,
        )
        artifact = self._write_artifact(task.task_id, "bug_triage", artifact_payload)
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "triaged",
                "status_reason": "Read-only bug triage artifact ready for review.",
                "updated_at": artifact["updated_at"],
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "TASK_TRIAGED",
            "Read-only bug triage artifact ready for review.",
            {
                "status": updated.status,
                "artifact_type": artifact["artifact_type"],
                "confidence": artifact_payload["confidence"],
                "read_only": True,
            },
            created_at=artifact["updated_at"],
        )
        return artifact

    def plan_task(self, task_id: str) -> dict:
        """Create a supervised fix plan for a triaged task.

        Slice 6: This is read-only planning. No write capability is used.
        Approval is required before any fix implementation can proceed.
        """
        task = self._read_task(task_id)
        if task.task_type != "bug_report":
            raise ValueError("only bug_report tasks can be planned")
        if task.status not in ("triaged", "planned", "plan_rejected"):
            raise ValueError("task must be triaged before planning")
        if task.status == "cancelled":
            raise ValueError("cancelled tasks cannot be planned")

        # Get the triage artifact
        triage_artifact = self.get_artifact(task_id, "bug_triage")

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

        # Create the fix plan
        fix_plan = planning.create_fix_plan(
            task=asdict(task),
            triage_artifact=triage_artifact,
            workspace_context=workspace_context,
        )

        # Write the plan artifact
        plan_artifact = self._write_artifact(
            task.task_id,
            "fix_plan",
            asdict(fix_plan),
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

        # Update task status to executing
        now = _now_ms()
        updated = CodeyTask(
            **{
                **asdict(task),
                "status": "executing",
                "status_reason": "Executing approved patch.",
                "updated_at": now,
            }
        )
        self._write_task(updated)
        self._append_event(
            task.task_id,
            "EXECUTION_STARTED",
            "Executing approved patch.",
            {
                "status": updated.status,
                "patch_count": len(patches_list),
            },
            created_at=now,
        )

        # Execute patches
        result = patches.apply_patches(
            workspace_ref=task.workspace_ref,
            patches=patches_list,
            allowed_roots=self.allowed_workspace_roots,
        )

        # Record patch artifact
        patch_artifact = self._write_artifact(
            task.task_id,
            "patch_execution",
            {
                "artifact_type": "patch_execution",
                "executed_at": now,
                "patches": patches_list,
                "result": result,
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

        # Run verification
        result = patches.run_verification(
            workspace_ref=task.workspace_ref,
            command_type=command_type,
            command=command,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            allowed_roots=self.allowed_workspace_roots,
        )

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
                    "status_reason": f"Verification ({command_type}) passed.",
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
        else:
            updated = CodeyTask(
                **{
                    **asdict(task),
                    "status": "verification_failed",
                    "status_reason": f"Verification ({command_type}) failed.",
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
                },
                created_at=updated.updated_at,
            )

        return verification_artifact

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

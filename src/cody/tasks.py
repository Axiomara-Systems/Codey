"""Durable task and event storage for supervised Codey work."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import time
import uuid

from . import workspaces


SUPPORTED_TASK_TYPES = {
    "bug_report",
    "code_review",
    "implementation_plan",
}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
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

        return {
            "task_type": task_type,
            "source_product": str(payload.get("source_product", "unknown")).strip() or "unknown",
            "title": title,
            "description": str(payload.get("description", "")).strip(),
            "conversation_id": str(payload.get("conversation_id", "")).strip(),
            "workspace_ref": workspace_ref,
            "repo_ref": repo_ref,
            "attachments": [str(item).strip() for item in attachments if str(item).strip()],
            "priority": str(payload.get("priority", "normal")).strip() or "normal",
            "approval_mode": str(payload.get("approval_mode", "manual")).strip() or "manual",
            "requested_by_client_id": requested_by,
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
        return CodeyTask(**json.loads(task_path.read_text(encoding="utf-8")))

    def _ensure_task_exists(self, task_id: str) -> None:
        self._read_task(task_id)

    def _task_path(self, task_id: str) -> Path:
        return self.base_path / task_id / "task.json"

    def _events_path(self, task_id: str) -> Path:
        return self.base_path / task_id / "events.jsonl"


def _now_ms() -> int:
    return int(time.time() * 1000)

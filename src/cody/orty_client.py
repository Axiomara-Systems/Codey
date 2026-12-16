"""Orty client for Codey task API integration.

Slice 8: Service-to-service client for Orty bot-runner integration.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
import json
import time
from typing import Any
from urllib import error, request


@dataclass(frozen=True)
class TaskSummary:
    """Structured task summary for Orty consumption."""

    task_id: str
    task_type: str
    title: str
    status: str
    status_reason: str
    source_product: str
    workspace_ref: str
    created_at: int
    updated_at: int
    artifact_count: int
    event_count: int


@dataclass(frozen=True)
class TaskEvent:
    """Task event for streaming to Orty."""

    event_id: str
    task_id: str
    event_type: str
    message: str
    created_at: int
    payload: dict


@dataclass(frozen=True)
class OrtyTaskResponse:
    """Response from Orty task operations."""

    ok: bool
    task: dict | None = None
    events: list[dict] | None = None
    error: str | None = None
    detail: str | None = None


class OrtyClient:
    """Client for Orty to interact with Codey task API.

    Slice 8: Provides service-to-service integration between Orty and Codey.
    Supports task creation, observation, pause, cancel, and review.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
    ):
        """Initialize Orty client.

        Args:
            base_url: Codey API base URL (e.g., "http://localhost:8000")
            api_key: Optional API key for authentication
            timeout_seconds: Request timeout in seconds
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def create_task(
        self,
        task_type: str,
        title: str,
        source_product: str,
        requested_by_client_id: str,
        description: str = "",
        conversation_id: str = "",
        workspace_ref: str = "",
        repo_ref: str = "",
        attachments: list[str] | None = None,
        task_payload: dict | None = None,
        priority: str = "normal",
        approval_mode: str = "manual",
    ) -> OrtyTaskResponse:
        """Create a new task in Codey.

        Args:
            task_type: "bug_report", "code_review", or "implementation_plan"
            title: Task title
            source_product: Source product name (e.g., "alfred", "orty")
            requested_by_client_id: Client identifier (e.g., Orty bot ID)
            description: Task description
            conversation_id: Optional conversation ID for tracking
            workspace_ref: Optional workspace path for code inspection
            repo_ref: Optional GitHub repo reference (owner/repo)
            attachments: Optional list of attachment paths
            task_payload: Optional task-specific payload
            priority: Task priority ("low", "normal", "high")
            approval_mode: Approval mode ("manual", "auto")

        Returns:
            OrtyTaskResponse with task details or error
        """
        payload = {
            "task_type": task_type,
            "source_product": source_product,
            "title": title,
            "description": description,
            "conversation_id": conversation_id,
            "workspace_ref": workspace_ref,
            "repo_ref": repo_ref,
            "attachments": attachments or [],
            "task_payload": task_payload or {},
            "priority": priority,
            "approval_mode": approval_mode,
            "requested_by_client_id": requested_by_client_id,
        }

        return self._post("/tasks", payload)

    def get_task(self, task_id: str) -> OrtyTaskResponse:
        """Get task details by ID.

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with task details or error
        """
        return self._get(f"/tasks/{task_id}")

    def list_events(self, task_id: str, limit: int = 100) -> OrtyTaskResponse:
        """List task events for streaming to Orty.

        Args:
            task_id: Task identifier
            limit: Maximum events to return

        Returns:
            OrtyTaskResponse with events list or error
        """
        return self._get(f"/tasks/{task_id}/events?limit={limit}")

    def cancel_task(self, task_id: str, reason: str = "Cancelled by operator.") -> OrtyTaskResponse:
        """Cancel a task.

        Args:
            task_id: Task identifier
            reason: Cancellation reason

        Returns:
            OrtyTaskResponse with updated task or error
        """
        return self._post(f"/tasks/{task_id}/cancel", {"reason": reason})

    def pause_task(self, task_id: str, reason: str = "Paused by operator.") -> OrtyTaskResponse:
        """Pause a task (Slice 8 addition).

        Args:
            task_id: Task identifier
            reason: Pause reason

        Returns:
            OrtyTaskResponse with updated task or error
        """
        return self._post(f"/tasks/{task_id}/pause", {"reason": reason})

    def resume_task(self, task_id: str) -> OrtyTaskResponse:
        """Resume a paused task (Slice 8 addition).

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with updated task or error
        """
        return self._post(f"/tasks/{task_id}/resume", {})

    def triage_task(self, task_id: str) -> OrtyTaskResponse:
        """Trigger bug triage for a task.

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with triage artifact or error
        """
        return self._post(f"/tasks/{task_id}/triage", {})

    def trace_task(self, task_id: str) -> OrtyTaskResponse:
        """Trigger bug tracing for a triaged task.

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with tracing results or error
        """
        return self._post(f"/tasks/{task_id}/trace", {})

    def plan_task(self, task_id: str) -> OrtyTaskResponse:
        """Trigger fix plan creation for a task.

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with plan artifact or error
        """
        return self._post(f"/tasks/{task_id}/plan", {})

    def approve_plan(self, task_id: str, approved_by: str = "orty") -> OrtyTaskResponse:
        """Approve a fix plan.

        Args:
            task_id: Task identifier
            approved_by: Approver identifier

        Returns:
            OrtyTaskResponse with updated task or error
        """
        return self._post(f"/tasks/{task_id}/approve", {"approved_by": approved_by})

    def reject_plan(self, task_id: str, reason: str = "Plan rejected.") -> OrtyTaskResponse:
        """Reject a fix plan.

        Args:
            task_id: Task identifier
            reason: Rejection reason

        Returns:
            OrtyTaskResponse with updated task or error
        """
        return self._post(f"/tasks/{task_id}/reject", {"reason": reason})

    def list_artifacts(self, task_id: str) -> OrtyTaskResponse:
        """List task artifacts.

        Args:
            task_id: Task identifier

        Returns:
            OrtyTaskResponse with artifacts list or error
        """
        return self._get(f"/tasks/{task_id}/artifacts")

    def get_artifact(self, task_id: str, artifact_type: str) -> OrtyTaskResponse:
        """Get a specific artifact.

        Args:
            task_id: Task identifier
            artifact_type: Artifact type (e.g., "bug_triage", "fix_plan")

        Returns:
            OrtyTaskResponse with artifact or error
        """
        return self._get(f"/tasks/{task_id}/artifacts/{artifact_type}")

    def poll_for_completion(
        self,
        task_id: str,
        interval_seconds: float = 1.0,
        timeout_seconds: float = 300.0,
    ) -> OrtyTaskResponse:
        """Poll task until completion or timeout.

        Args:
            task_id: Task identifier
            interval_seconds: Polling interval
            timeout_seconds: Maximum wait time

        Returns:
            OrtyTaskResponse with final task state or timeout error
        """
        start_time = time.time()
        terminal_statuses = {"completed", "failed", "cancelled", "execution_failed", "verification_failed"}

        while time.time() - start_time < timeout_seconds:
            response = self.get_task(task_id)
            if not response.ok:
                return response

            task = response.task
            if task and task.get("status") in terminal_statuses:
                return response

            time.sleep(interval_seconds)

        return OrtyTaskResponse(
            ok=False,
            error="timeout",
            detail=f"Task {task_id} did not complete within {timeout_seconds} seconds",
        )

    def get_task_summary(self, task_id: str) -> TaskSummary | None:
        """Get a structured task summary for Orty display.

        Args:
            task_id: Task identifier

        Returns:
            TaskSummary or None if task not found
        """
        response = self.get_task(task_id)
        if not response.ok or not response.task:
            return None

        task = response.task
        artifacts_response = self.list_artifacts(task_id)
        events_response = self.list_events(task_id)

        return TaskSummary(
            task_id=task["task_id"],
            task_type=task["task_type"],
            title=task["title"],
            status=task["status"],
            status_reason=task["status_reason"],
            source_product=task["source_product"],
            workspace_ref=task.get("workspace_ref", ""),
            created_at=task["created_at"],
            updated_at=task["updated_at"],
            artifact_count=len(artifacts_response.events or []) if artifacts_response.ok else 0,
            event_count=len(events_response.events or []) if events_response.ok else 0,
        )

    def _get(self, path: str) -> OrtyTaskResponse:
        """Make GET request to Codey API."""
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = request.Request(url, headers=headers, method="GET")
        return self._request(req)

    def _post(self, path: str, data: dict) -> OrtyTaskResponse:
        """Make POST request to Codey API."""
        url = f"{self.base_url}{path}"
        body = json.dumps(data).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = request.Request(url, data=body, headers=headers, method="POST")
        return self._request(req)

    def _request(self, req: request.Request) -> OrtyTaskResponse:
        """Execute HTTP request and parse response."""
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                return OrtyTaskResponse(ok=True, task=data if isinstance(data, dict) else None, events=data.get("events") if isinstance(data, dict) else None)
        except error.HTTPError as exc:
            try:
                error_body = exc.read().decode("utf-8")
                error_data = json.loads(error_body)
                detail = error_data.get("detail", str(exc))
            except Exception:
                detail = str(exc)
            return OrtyTaskResponse(
                ok=False,
                error="http_error",
                detail=f"HTTP {exc.code}: {detail}",
            )
        except TimeoutError:
            return OrtyTaskResponse(
                ok=False,
                error="timeout",
                detail="Request timed out",
            )
        except error.URLError as exc:
            return OrtyTaskResponse(
                ok=False,
                error="connection_error",
                detail=f"Connection failed: {exc.reason}",
            )
        except json.JSONDecodeError as exc:
            return OrtyTaskResponse(
                ok=False,
                error="invalid_response",
                detail=f"Invalid JSON response: {exc}",
            )


@dataclass
class OrtyBotRunner:
    """Orty bot runner that integrates with Codey task API.

    Slice 8: Replaces the planning stub with real Codey task execution.
    """

    client: OrtyClient
    bot_id: str
    event_handlers: dict[str, Callable] = field(default_factory=dict)

    def submit_bug_report(
        self,
        title: str,
        description: str,
        source_product: str,
        workspace_ref: str = "",
        conversation_id: str = "",
        task_payload: dict | None = None,
    ) -> OrtyTaskResponse:
        """Submit a bug report to Codey.

        Args:
            title: Bug report title
            description: Bug description
            source_product: Product name (e.g., "alfred")
            workspace_ref: Optional workspace path
            conversation_id: Optional conversation ID
            task_payload: Optional bug-specific payload

        Returns:
            OrtyTaskResponse with task details
        """
        return self.client.create_task(
            task_type="bug_report",
            title=title,
            description=description,
            source_product=source_product,
            requested_by_client_id=self.bot_id,
            conversation_id=conversation_id,
            workspace_ref=workspace_ref,
            task_payload=task_payload,
        )

    def track_task(self, task_id: str, emit_event: Callable | None = None) -> dict:
        """Track a task and emit events to Orty.

        Args:
            task_id: Task to track
            emit_event: Callback to emit events to Orty bot

        Returns:
            Final task state
        """
        last_event_id = ""
        terminal_statuses = {"completed", "failed", "cancelled", "execution_failed", "verification_failed"}

        while True:
            # Get task state
            task_response = self.client.get_task(task_id)
            if not task_response.ok:
                return {"error": task_response.error, "detail": task_response.detail}

            task = task_response.task
            if not task:
                return {"error": "task_not_found"}

            # Get new events
            events_response = self.client.list_events(task_id, limit=100)
            if events_response.ok and events_response.events:
                for event in events_response.events:
                    if event["event_id"] != last_event_id:
                        last_event_id = event["event_id"]
                        if emit_event:
                            emit_event(event)
                        self._handle_event(event, task_id)

            # Check for completion
            if task.get("status") in terminal_statuses:
                return dict(task)

            time.sleep(1.0)

    def _handle_event(self, event: dict, task_id: str) -> None:
        """Handle task event with registered handlers."""
        event_type = event.get("event_type", "")
        handler = self.event_handlers.get(event_type)
        if handler:
            handler(event, task_id)

    def register_handler(self, event_type: str, handler: Callable) -> None:
        """Register an event handler for a specific event type.

        Args:
            event_type: Event type to handle
            handler: Callback function(event, task_id)
        """
        self.event_handlers[event_type] = handler

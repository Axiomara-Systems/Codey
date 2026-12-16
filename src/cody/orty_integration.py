"""Orty-Codey integration module for automatic bug report processing.

This module provides:
- BugReportScanner: Scan Orty's bug report tables
- CodeyTaskManager: Submit bugs to Codey and track progress
- AutoApprovalEngine: Rules for automatic plan approval
- BacklogProcessor: End-to-end backlog processing pipeline

Usage:
    from cody.orty_integration import BacklogProcessor, AutoApprovalConfig
    
    config = AutoApprovalConfig(
        auto_approve_confidence_threshold=0.75,
        auto_approve_max_risk="low",
    )
    
    processor = BacklogProcessor(
        codey_url="http://codey:8000",
        api_key="orty-service-key",
        auto_approval_config=config,
    )
    
    results = processor.process_backlog(
        bug_reports=bug_reports,
        workspace_ref="/path/to/Alfred",
    )
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import json
import logging
from typing import Any, Callable

from .orty_client import OrtyClient, OrtyBotRunner, OrtyTaskResponse


logger = logging.getLogger(__name__)


class BugPriority(Enum):
    """Bug priority levels."""
    CRITICAL = "critical"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class BugStatus(Enum):
    """Bug status in Orty's tracking."""
    NEW = "new"
    TRIAGED = "triaged"
    IN_PROGRESS = "in_progress"
    WAITING_APPROVAL = "waiting_approval"
    FIXED = "fixed"
    CANNOT_REPRODUCE = "cannot_reproduce"
    WONT_FIX = "wont_fix"


@dataclass
class BugReport:
    """Bug report from Orty's bug report table."""
    
    bug_id: str
    title: str
    description: str
    source_product: str
    priority: BugPriority = BugPriority.NORMAL
    status: BugStatus = BugStatus.NEW
    reported_at: int = 0
    conversation_id: str = ""
    logs: str = ""
    reproduction_notes: str = ""
    expected_behavior: str = ""
    actual_behavior: str = ""
    build_version: str = ""
    environment: dict = field(default_factory=dict)
    attachments: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    
    def to_codey_task_payload(self) -> dict:
        """Convert bug report to Codey task payload."""
        # Extract build version and environment from metadata if available
        build_version = self.build_version
        environment = self.environment or {}
        
        if self.metadata:
            # Alfred metadata format
            if not build_version and "app_version" in self.metadata:
                build_version = self.metadata["app_version"]
            if not environment:
                environment = {
                    "device": self.metadata.get("device", ""),
                    "android_release": self.metadata.get("android_release", ""),
                    "android_sdk": self.metadata.get("android_sdk", ""),
                    "app_version": self.metadata.get("app_version", ""),
                    "assistant_name": self.metadata.get("assistant_name", ""),
                }
        
        return {
            "build_version": build_version,
            "environment": environment,
            "reproduction_notes": self.reproduction_notes,
            "expected_behavior": self.expected_behavior,
            "actual_behavior": self.actual_behavior,
            "logs": self.logs,
            "attachments": self.attachments,
            "original_bug_id": self.bug_id,
            "original_priority": self.priority.value,
            "original_reported_at": self.reported_at,
            "metadata": self.metadata,
        }


@dataclass
class AutoApprovalConfig:
    """Configuration for automatic plan approval."""
    
    # Auto-approve if confidence >= this threshold
    auto_approve_confidence_threshold: float = 0.75
    
    # Auto-approve if max risk level is at or below this
    # Options: "low", "medium", "high"
    auto_approve_max_risk: str = "low"
    
    # Auto-approve if complexity is at or below this
    # Options: "trivial", "small", "medium", "large"
    auto_approve_max_complexity: str = "small"
    
    # Auto-approve only for these products
    auto_approve_products: list[str] = field(default_factory=lambda: ["alfred"])
    
    # Never auto-approve these products
    never_auto_approve_products: list[str] = field(default_factory=list)
    
    # Custom approval function (if provided, overrides other rules)
    custom_approval_fn: Callable | None = None


@dataclass
class ProcessingResult:
    """Result of processing a single bug report."""
    
    bug_id: str
    success: bool
    codey_task_id: str | None = None
    codey_task_status: str | None = None
    error: str | None = None
    was_auto_approved: bool = False
    triage_confidence: float | None = None
    plan_confidence: float | None = None
    final_artifacts: list[str] = field(default_factory=list)
    processing_time_ms: int = 0


@dataclass
class BacklogSummary:
    """Summary of backlog processing."""
    
    total_bugs: int
    successful: int
    failed: int
    auto_approved: int
    manual_review_required: int
    completed: int
    in_progress: int
    queued: int
    results: list[ProcessingResult] = field(default_factory=list)
    processing_time_ms: int = 0


class BugReportScanner:
    """Scan and parse bug reports from Orty's memory tables."""
    
    def __init__(self, bug_table: list[dict] | None = None):
        """Initialize scanner.
        
        Args:
            bug_table: List of bug report dicts from Orty's memory.
                      If None, expects scan_from_table() to be called later.
        """
        self.bug_table = bug_table or []
    
    def scan_from_table(self, bug_table: list[dict]) -> list[BugReport]:
        """Scan bug reports from Orty's bug report table.
        
        Args:
            bug_table: List of dicts with bug report data from Orty memory.
            
        Returns:
            List of BugReport objects ready for Codey submission.
        """
        self.bug_table = bug_table
        bug_reports = []
        
        for row in bug_table:
            try:
                bug = self._parse_bug_report(row)
                if bug:
                    bug_reports.append(bug)
            except Exception as exc:
                logger.warning(f"Failed to parse bug report {row.get('bug_id', 'unknown')}: {exc}")
        
        logger.info(f"Scanned {len(bug_reports)} bug reports from table of {len(bug_table)} rows")
        return bug_reports
    
    def _parse_bug_report(self, row: dict) -> BugReport | None:
        """Parse a single bug report row."""
        bug_id = row.get("bug_id") or row.get("id")
        if not bug_id:
            return None
        
        # Parse priority
        priority_str = str(row.get("priority", "normal")).lower()
        try:
            priority = BugPriority(priority_str)
        except ValueError:
            priority = BugPriority.NORMAL
        
        # Parse status
        status_str = str(row.get("status", "new")).lower()
        try:
            status = BugStatus(status_str)
        except ValueError:
            status = BugStatus.NEW
        
        # Parse environment
        environment = row.get("environment", {})
        if isinstance(environment, str):
            try:
                environment = json.loads(environment)
            except json.JSONDecodeError:
                environment = {"summary": environment}
        
        # Parse attachments
        attachments = row.get("attachments", [])
        if isinstance(attachments, str):
            attachments = [a.strip() for a in attachments.split(",") if a.strip()]
        
        # Parse reported_at
        reported_at = row.get("reported_at", 0)
        if isinstance(reported_at, str):
            try:
                reported_at = int(datetime.fromisoformat(reported_at).timestamp() * 1000)
            except (ValueError, TypeError):
                reported_at = 0
        
        return BugReport(
            bug_id=str(bug_id),
            title=str(row.get("title", "Untitled Bug")),
            description=str(row.get("description", "")),
            source_product=str(row.get("source_product", "unknown")),
            priority=priority,
            status=status,
            reported_at=reported_at,
            conversation_id=str(row.get("conversation_id", "")),
            logs=str(row.get("logs", "")),
            reproduction_notes=str(row.get("reproduction_notes", "")),
            expected_behavior=str(row.get("expected_behavior", "")),
            actual_behavior=str(row.get("actual_behavior", "")),
            build_version=str(row.get("build_version", "")),
            environment=environment,
            attachments=attachments,
            metadata={k: v for k, v in row.items() if k not in {
                "bug_id", "id", "title", "description", "source_product",
                "priority", "status", "reported_at", "conversation_id",
                "logs", "reproduction_notes", "expected_behavior",
                "actual_behavior", "build_version", "environment", "attachments",
            }},
        )


class CodeyTaskManager:
    """Manage Codey task lifecycle for Orty bug reports."""
    
    def __init__(
        self,
        codey_url: str,
        api_key: str | None = None,
        bot_id: str = "orty-bot",
    ):
        """Initialize task manager.
        
        Args:
            codey_url: Codey API base URL
            api_key: Optional API key for authentication
            bot_id: Orty bot identifier for task tracking
        """
        self.client = OrtyClient(base_url=codey_url, api_key=api_key)
        self.runner = OrtyBotRunner(client=self.client, bot_id=bot_id)
        self._task_to_bug_map: dict[str, str] = {}  # codey_task_id -> bug_id
    
    def submit_bug(self, bug: BugReport) -> OrtyTaskResponse:
        """Submit a bug report to Codey.
        
        Args:
            bug: BugReport to submit
            
        Returns:
            OrtyTaskResponse with task details
        """
        response = self.runner.submit_bug_report(
            title=bug.title,
            description=bug.description,
            source_product=bug.source_product,
            workspace_ref="",  # Set by BacklogProcessor
            conversation_id=bug.conversation_id,
            task_payload=bug.to_codey_task_payload(),
        )
        
        if response.ok and response.task:
            self._task_to_bug_map[response.task["task_id"]] = bug.bug_id
            logger.info(f"Submitted bug {bug.bug_id} to Codey as task {response.task['task_id']}")
        
        return response
    
    def track_task(self, task_id: str, emit_event: Callable | None = None) -> dict:
        """Track a Codey task to completion.
        
        Args:
            task_id: Codey task ID
            emit_event: Optional callback for each event
            
        Returns:
            Final task state
        """
        return self.runner.track_task(task_id, emit_event=emit_event)
    
    def get_bug_for_task(self, task_id: str) -> str | None:
        """Get the original bug ID for a Codey task."""
        return self._task_to_bug_map.get(task_id)


class AutoApprovalEngine:
    """Evaluate fix plans for automatic approval."""
    
    def __init__(self, config: AutoApprovalConfig | None = None):
        """Initialize approval engine.
        
        Args:
            config: Auto-approval configuration
        """
        self.config = config or AutoApprovalConfig()
    
    def should_auto_approve(
        self,
        plan: dict,
        bug: BugReport,
    ) -> tuple[bool, str]:
        """Determine if a fix plan should be auto-approved.
        
        Args:
            plan: Fix plan payload from Codey
            bug: Original bug report
            
        Returns:
            Tuple of (should_approve, reason)
        """
        # Check custom approval function first
        if self.config.custom_approval_fn:
            try:
                result = self.config.custom_approval_fn(plan, bug)
                if isinstance(result, tuple):
                    return result
                return (bool(result), "custom_approval_fn")
            except Exception as exc:
                logger.warning(f"Custom approval function failed: {exc}")
        
        # Check never-auto-approve products
        if bug.source_product in self.config.never_auto_approve_products:
            return (False, f"Product {bug.source_product} never auto-approved")
        
        # Check auto-approve products
        if self.config.auto_approve_products:
            if bug.source_product not in self.config.auto_approve_products:
                return (False, f"Product {bug.source_product} not in auto-approve list")
        
        # Get plan metrics
        payload = plan.get("payload", plan) if "payload" in plan else plan
        confidence = payload.get("confidence", 0)
        complexity = payload.get("estimated_complexity", "large")
        risk_notes = payload.get("risk_notes", [])
        
        # Check confidence threshold
        if confidence < self.config.auto_approve_confidence_threshold:
            return (
                False,
                f"Confidence {confidence:.0%} below threshold {self.config.auto_approve_confidence_threshold:.0%}",
            )
        
        # Check complexity
        complexity_order = {"trivial": 0, "small": 1, "medium": 2, "large": 3}
        max_allowed = complexity_order.get(self.config.auto_approve_max_complexity, 1)
        actual = complexity_order.get(complexity, 3)
        if actual > max_allowed:
            return (False, f"Complexity {complexity} exceeds max {self.config.auto_approve_max_complexity}")
        
        # Check risk levels
        risk_order = {"low": 0, "medium": 1, "high": 2}
        max_allowed_risk = risk_order.get(self.config.auto_approve_max_risk, 0)
        
        for note in risk_notes:
            note_lower = note.lower()
            if "high" in note_lower and risk_order.get("high", 2) > max_allowed_risk:
                return (False, f"High risk noted: {note}")
        
        # All checks passed
        return (True, f"Auto-approved: confidence={confidence:.0%}, complexity={complexity}")


class BacklogProcessor:
    """End-to-end backlog processing pipeline."""
    
    def __init__(
        self,
        codey_url: str,
        api_key: str | None = None,
        auto_approval_config: AutoApprovalConfig | None = None,
        workspace_ref: str = "",
    ):
        """Initialize backlog processor.
        
        Args:
            codey_url: Codey API base URL
            api_key: Optional API key
            auto_approval_config: Auto-approval configuration
            workspace_ref: Default workspace path for bug fixes
        """
        self.scanner = BugReportScanner()
        self.task_manager = CodeyTaskManager(codey_url, api_key)
        self.approval_engine = AutoApprovalEngine(auto_approval_config)
        self.workspace_ref = workspace_ref
        self._results: list[ProcessingResult] = []
    
    def process_backlog(
        self,
        bug_reports: list[BugReport],
        workspace_ref: str | None = None,
        auto_approve: bool = True,
    ) -> BacklogSummary:
        """Process a backlog of bug reports.
        
        Args:
            bug_reports: List of BugReport objects
            workspace_ref: Optional workspace path (overrides default)
            auto_approve: Whether to auto-approve eligible plans
            
        Returns:
            BacklogSummary with processing results
        """
        import time
        start_time = time.time()
        
        workspace = workspace_ref or self.workspace_ref
        results: list[ProcessingResult] = []
        
        for bug in bug_reports:
            logger.info(f"Processing bug {bug.bug_id}: {bug.title}")
            result = self._process_single_bug(bug, workspace, auto_approve)
            results.append(result)
        
        processing_time_ms = int((time.time() - start_time) * 1000)
        
        # Calculate summary
        summary = BacklogSummary(
            total_bugs=len(bug_reports),
            successful=sum(1 for r in results if r.success),
            failed=sum(1 for r in results if not r.success),
            auto_approved=sum(1 for r in results if r.was_auto_approved),
            manual_review_required=sum(
                1 for r in results if r.success and not r.was_auto_approved
            ),
            completed=sum(
                1 for r in results if r.codey_task_status == "completed"
            ),
            in_progress=sum(
                1 for r in results if r.codey_task_status in 
                ("executing", "verifying", "plan_approved", "planned", "triaged")
            ),
            queued=sum(
                1 for r in results if r.codey_task_status in ("queued",)
            ),
            results=results,
            processing_time_ms=processing_time_ms,
        )
        
        logger.info(
            f"Backlog processing complete: {summary.successful}/{summary.total_bugs} successful, "
            f"{summary.auto_approved} auto-approved, {summary.completed} completed"
        )
        
        return summary
    
    def _process_single_bug(
        self,
        bug: BugReport,
        workspace_ref: str,
        auto_approve: bool,
    ) -> ProcessingResult:
        """Process a single bug report.
        
        Drives the task through the Codey workflow:
        1. Submit bug → queued
        2. Trigger triage → triaged
        3. Trigger planning → planned
        4. Auto-approve if eligible → plan_approved
        5. Track to completion → completed
        """
        import time
        start_time = time.time()

        result = ProcessingResult(bug_id=bug.bug_id, success=False)

        try:
            # 1. Submit to Codey
            payload = bug.to_codey_task_payload()
            response = self.task_manager.runner.submit_bug_report(
                title=bug.title,
                description=bug.description,
                source_product=bug.source_product,
                workspace_ref=workspace_ref,
                conversation_id=bug.conversation_id,
                task_payload=payload,
            )
            if not response.ok:
                result.error = f"{response.error} {response.detail}"
                result.processing_time_ms = int((time.time() - start_time) * 1000)
                return result

            task_id = response.task["task_id"]
            result.codey_task_id = task_id
            result.codey_task_status = response.task.get("status")
            logger.info(f"Bug {bug.bug_id} submitted as task {task_id}")

            # 2. Trigger triage explicitly
            logger.info(f"Bug {bug.bug_id}: triggering triage...")
            triage_response = self.task_manager.client.triage_task(task_id)
            if not triage_response.ok:
                result.error = f"Triage failed: {triage_response.error}"
                result.processing_time_ms = int((time.time() - start_time) * 1000)
                return result
            
            result.codey_task_status = triage_response.task.get("status") if triage_response.task else "triaged"
            logger.info(f"Bug {bug.bug_id}: triage complete, status={result.codey_task_status}")

            # 3. Trigger planning
            logger.info(f"Bug {bug.bug_id}: triggering planning...")
            plan_response = self.task_manager.client.plan_task(task_id)
            
            error_msg = f"{plan_response.error} {plan_response.detail}"
            if not plan_response.ok and "INCOMPLETE_ANALYSIS" in error_msg:
                # 3a. Trigger tracing if planning is blocked by low confidence
                logger.info(f"Bug {bug.bug_id}: planning blocked by low confidence. Triggering tracing...")
                trace_response = self.task_manager.client.trace_task(task_id)
                if not trace_response.ok:
                    result.error = f"Tracing failed: {trace_response.error} {trace_response.detail}"
                    result.processing_time_ms = int((time.time() - start_time) * 1000)
                    return result
                
                # Try planning again after tracing
                logger.info(f"Bug {bug.bug_id}: tracing complete. Retrying planning...")
                plan_response = self.task_manager.client.plan_task(task_id)

            if not plan_response.ok:
                result.error = f"Planning failed: {plan_response.error} {plan_response.detail}"
                result.processing_time_ms = int((time.time() - start_time) * 1000)
                return result

            result.codey_task_status = plan_response.task.get("status") if plan_response.task else "planned"
            logger.info(f"Bug {bug.bug_id}: planning complete, status={result.codey_task_status}")

            # 4. Check auto-approval
            if auto_approve and plan_response.ok:
                plan_artifact = plan_response.task  # Contains plan in payload
                should_approve, reason = self.approval_engine.should_auto_approve(
                    plan_artifact, bug
                )

                if should_approve:
                    logger.info(f"Bug {bug.bug_id}: Auto-approving plan - {reason}")
                    approve_response = self.task_manager.client.approve_plan(task_id)

                    if approve_response.ok:
                        result.was_auto_approved = True
                        result.codey_task_status = approve_response.task.get("status") if approve_response.task else "plan_approved"
                        logger.info(f"Bug {bug.bug_id}: plan approved, status={result.codey_task_status}")

                        # 5. Track to completion (execute + verify)
                        logger.info(f"Bug {bug.bug_id}: tracking to completion...")
                        final_result = self.task_manager.track_task(task_id)
                        result.codey_task_status = final_result.get("status")
                        result.success = final_result.get("status") == "completed"
                        logger.info(f"Bug {bug.bug_id}: final status={result.codey_task_status}, success={result.success}")

                        # Collect artifacts
                        artifacts_response = self.task_manager.client.list_artifacts(task_id)
                        if artifacts_response.ok and artifacts_response.task:
                            result.final_artifacts = [
                                a.get("artifact_type", "") for a in artifacts_response.task
                            ]
                else:
                    logger.info(f"Bug {bug.bug_id}: Manual review required - {reason}")
                    result.success = True  # Successfully processed, just needs manual review
            else:
                result.success = True  # Successfully processed to planning stage

        except Exception as exc:
            logger.exception(f"Error processing bug {bug.bug_id}: {exc}")
            result.error = str(exc)

        result.processing_time_ms = int((time.time() - start_time) * 1000)
        return result


__all__ = [
    "BugReport",
    "BugPriority",
    "BugStatus",
    "BugReportScanner",
    "CodeyTaskManager",
    "AutoApprovalConfig",
    "AutoApprovalEngine",
    "BacklogProcessor",
    "ProcessingResult",
    "BacklogSummary",
]

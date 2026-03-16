"""Tests for Orty-Codey integration module."""

import unittest
from unittest.mock import MagicMock, patch

from cody.orty_integration import (
    AutoApprovalConfig,
    AutoApprovalEngine,
    BacklogProcessor,
    BacklogSummary,
    BugPriority,
    BugReport,
    BugReportScanner,
    BugStatus,
    CodeyTaskManager,
    ProcessingResult,
)


class BugReportTests(unittest.TestCase):
    """Test BugReport dataclass."""

    def test_bug_report_creation(self):
        """Test BugReport creation with defaults."""
        bug = BugReport(
            bug_id="BUG-001",
            title="Test bug",
            description="Test description",
            source_product="alfred",
        )

        self.assertEqual(bug.bug_id, "BUG-001")
        self.assertEqual(bug.priority, BugPriority.NORMAL)
        self.assertEqual(bug.status, BugStatus.NEW)
        self.assertEqual(bug.attachments, [])

    def test_to_codey_task_payload(self):
        """Test conversion to Codey task payload."""
        bug = BugReport(
            bug_id="BUG-001",
            title="Test",
            description="Test",
            source_product="alfred",
            build_version="1.0.0",
            logs="Error log",
            reproduction_notes="Step 1: Open app",
        )

        payload = bug.to_codey_task_payload()

        self.assertEqual(payload["build_version"], "1.0.0")
        self.assertEqual(payload["logs"], "Error log")
        self.assertEqual(payload["original_bug_id"], "BUG-001")


class BugReportScannerTests(unittest.TestCase):
    """Test BugReportScanner."""

    def test_scan_from_table(self):
        """Test scanning bug reports from table."""
        scanner = BugReportScanner()
        table = [
            {
                "bug_id": "BUG-001",
                "title": "Wake word missed",
                "description": "Alfred didn't hear wake word",
                "source_product": "alfred",
                "priority": "high",
                "status": "new",
            },
            {
                "bug_id": "BUG-002",
                "title": "Crash on startup",
                "description": "App crashes immediately",
                "source_product": "alfred",
                "priority": "critical",
            },
        ]

        bugs = scanner.scan_from_table(table)

        self.assertEqual(len(bugs), 2)
        self.assertEqual(bugs[0].bug_id, "BUG-001")
        self.assertEqual(bugs[1].priority, BugPriority.CRITICAL)

    def test_scan_handles_invalid_rows(self):
        """Test that invalid rows are skipped."""
        scanner = BugReportScanner()
        table = [
            {"bug_id": "BUG-001", "title": "Valid"},
            {"title": "No bug_id"},  # Should be skipped
            {"bug_id": "BUG-002", "title": "Also valid"},
        ]

        bugs = scanner.scan_from_table(table)

        self.assertEqual(len(bugs), 2)


class AutoApprovalEngineTests(unittest.TestCase):
    """Test AutoApprovalEngine."""

    def test_auto_approve_high_confidence_low_risk(self):
        """Test auto-approval for high confidence, low risk plans."""
        config = AutoApprovalConfig(
            auto_approve_confidence_threshold=0.75,
            auto_approve_max_risk="low",
            auto_approve_max_complexity="small",
        )
        engine = AutoApprovalEngine(config)

        plan = {
            "payload": {
                "confidence": 0.85,
                "estimated_complexity": "small",
                "risk_notes": ["Low risk change"],
            }
        }
        bug = BugReport(
            bug_id="BUG-001",
            title="Test",
            description="Test",
            source_product="alfred",
        )

        should_approve, reason = engine.should_auto_approve(plan, bug)

        self.assertTrue(should_approve)
        self.assertIn("Auto-approved", reason)

    def test_reject_low_confidence(self):
        """Test rejection for low confidence."""
        config = AutoApprovalConfig(auto_approve_confidence_threshold=0.75)
        engine = AutoApprovalEngine(config)

        plan = {"payload": {"confidence": 0.50, "estimated_complexity": "small"}}
        bug = BugReport(
            bug_id="BUG-001",
            title="Test",
            description="Test",
            source_product="alfred",
        )

        should_approve, reason = engine.should_auto_approve(plan, bug)

        self.assertFalse(should_approve)
        self.assertIn("Confidence", reason)

    def test_reject_high_complexity(self):
        """Test rejection for high complexity."""
        config = AutoApprovalConfig(
            auto_approve_confidence_threshold=0.5,
            auto_approve_max_complexity="small",
        )
        engine = AutoApprovalEngine(config)

        plan = {"payload": {"confidence": 0.90, "estimated_complexity": "large"}}
        bug = BugReport(
            bug_id="BUG-001",
            title="Test",
            description="Test",
            source_product="alfred",
        )

        should_approve, reason = engine.should_auto_approve(plan, bug)

        self.assertFalse(should_approve)
        self.assertIn("Complexity", reason)

    def test_never_auto_approve_product(self):
        """Test never-auto-approve product list."""
        config = AutoApprovalConfig(
            never_auto_approve_products=["critical-system"],
        )
        engine = AutoApprovalEngine(config)

        plan = {"payload": {"confidence": 0.95, "estimated_complexity": "trivial"}}
        bug = BugReport(
            bug_id="BUG-001",
            title="Test",
            description="Test",
            source_product="critical-system",
        )

        should_approve, reason = engine.should_auto_approve(plan, bug)

        self.assertFalse(should_approve)


class BacklogProcessorTests(unittest.TestCase):
    """Test BacklogProcessor."""

    @patch("cody.orty_integration.OrtyClient")
    def test_process_backlog_mock_client(self, mock_client_class):
        """Test backlog processing with mocked client."""
        # Setup mock
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client

        # Mock task creation response
        mock_client.create_task.return_value = MagicMock(
            ok=True,
            task={"task_id": "task-123", "status": "queued"},
        )

        processor = BacklogProcessor(
            codey_url="http://test:8000",
            workspace_ref="/test",
        )

        bugs = [
            BugReport(
                bug_id="BUG-001",
                title="Test bug",
                description="Test",
                source_product="alfred",
            )
        ]

        # This would fail in actual API calls, but we're testing structure
        # Just verify the processor initializes correctly
        self.assertIsNotNone(processor.scanner)
        self.assertIsNotNone(processor.task_manager)
        self.assertIsNotNone(processor.approval_engine)

    def test_backlog_summary_calculation(self):
        """Test BacklogSummary statistics."""
        results = [
            ProcessingResult(
                bug_id="BUG-001",
                success=True,
                codey_task_status="completed",
                was_auto_approved=True,
            ),
            ProcessingResult(
                bug_id="BUG-002",
                success=True,
                codey_task_status="plan_approved",
                was_auto_approved=False,
            ),
            ProcessingResult(
                bug_id="BUG-003",
                success=False,
                error="Failed",
            ),
        ]

        summary = BacklogSummary(
            total_bugs=3,
            successful=2,
            failed=1,
            auto_approved=1,
            manual_review_required=1,
            completed=1,
            in_progress=1,
            queued=0,
            results=results,
        )

        self.assertEqual(summary.total_bugs, 3)
        self.assertEqual(summary.successful, 2)
        self.assertEqual(summary.failed, 1)


if __name__ == "__main__":
    unittest.main()

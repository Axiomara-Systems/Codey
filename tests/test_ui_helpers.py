"""Tests for Slice 9 UI helpers."""

import unittest

from cody import ui_helpers


class UIHelpersTests(unittest.TestCase):
    """Test UI helper functions."""

    def test_escape_html(self):
        """Test HTML escaping."""
        self.assertEqual(ui_helpers.escape_html("<script>"), "&lt;script&gt;")
        self.assertEqual(ui_helpers.escape_html("Hello & World"), "Hello &amp; World")
        self.assertEqual(ui_helpers.escape_html('"quotes"'), "&quot;quotes&quot;")

    def test_render_status_badge(self):
        """Test status badge rendering."""
        badge = ui_helpers.render_status_badge("completed")
        self.assertIn("status-green", badge)
        self.assertIn("completed", badge)
        
        badge = ui_helpers.render_status_badge("verification_failed")
        self.assertIn("status-red", badge)
        
        badge = ui_helpers.render_status_badge("paused")
        self.assertIn("status-orange", badge)

    def test_render_timestamp(self):
        """Test timestamp rendering."""
        # Just verify it returns a string with expected format
        result = ui_helpers.render_timestamp(1700000000000)
        self.assertIsInstance(result, str)
        self.assertIn("2023", result)

    def test_render_task_list_empty(self):
        """Test empty task list rendering."""
        result = ui_helpers.render_task_list([])
        self.assertIn("empty-state", result)
        self.assertIn("No tasks", result)

    def test_render_task_list_with_tasks(self):
        """Test task list with tasks."""
        tasks = [
            {
                "task_id": "test-123",
                "title": "Test Bug",
                "task_type": "bug_report",
                "source_product": "alfred",
                "status": "queued",
                "created_at": 1700000000000,
            }
        ]
        result = ui_helpers.render_task_list(tasks)
        self.assertIn("task-list", result)
        self.assertIn("test-123", result)
        self.assertIn("Test Bug", result)

    def test_render_task_actions_for_different_statuses(self):
        """Test action buttons for different task statuses."""
        # Triaged task should show "Generate Fix Plan"
        actions = ui_helpers.render_task_actions({"status": "triaged", "task_id": "t1"})
        self.assertIn("/plan", actions)
        
        # Planned task should show Approve/Reject
        actions = ui_helpers.render_task_actions({"status": "planned", "task_id": "t1"})
        self.assertIn("/approve", actions)
        self.assertIn("/reject", actions)
        
        # Completed task should have no actions
        actions = ui_helpers.render_task_actions({"status": "completed", "task_id": "t1"})
        self.assertEqual(actions, "")

    def test_render_artifacts_list_empty(self):
        """Test empty artifacts list."""
        result = ui_helpers.render_artifacts_list([])
        self.assertIn("empty-state", result)

    def test_render_artifacts_list_with_items(self):
        """Test artifacts list with items."""
        artifacts = [
            {
                "artifact_type": "bug_triage",
                "artifact_id": "abc123def456",
                "updated_at": 1700000000000,
            }
        ]
        result = ui_helpers.render_artifacts_list(artifacts)
        self.assertIn("artifact-item", result)
        self.assertIn("bug_triage", result)

    def test_render_events_timeline_empty(self):
        """Test empty events timeline."""
        result = ui_helpers.render_events_timeline([])
        self.assertIn("empty-state", result)

    def test_render_events_timeline_with_events(self):
        """Test events timeline with events."""
        events = [
            {
                "event_id": "e1",
                "event_type": "TASK_CREATED",
                "message": "Task created",
                "created_at": 1700000000000,
                "payload": {},
            }
        ]
        result = ui_helpers.render_events_timeline(events)
        self.assertIn("timeline-item", result)
        self.assertIn("TASK_CREATED", result)

    def test_render_plan_detail(self):
        """Test plan detail rendering."""
        plan = {
            "payload": {
                "summary": "Test fix plan",
                "confidence": 0.75,
                "estimated_complexity": "medium",
                "likely_root_cause": "Test root cause",
                "approval_status": "pending",
                "ordered_steps": [
                    {
                        "step_number": 1,
                        "action": "reproduce",
                        "description": "Reproduce the issue",
                        "risk_level": "low",
                        "target_files": ["test.py"],
                    }
                ],
                "likely_files": ["src/main.py"],
                "likely_tests": ["tests/test_main.py"],
                "risk_notes": ["Test risk note"],
            }
        }
        result = ui_helpers.render_plan_detail(plan)
        self.assertIn("plan-detail", result)
        self.assertIn("Test fix plan", result)
        self.assertIn("75%", result)
        self.assertIn("medium", result)
        self.assertIn("approval-pending", result)

    def test_render_plan_steps(self):
        """Test plan steps rendering."""
        steps = [
            {
                "step_number": 1,
                "action": "reproduce",
                "description": "Step 1 description",
                "risk_level": "low",
                "target_files": ["file1.py", "file2.py"],
            },
            {
                "step_number": 2,
                "action": "implement_fix",
                "description": "Step 2 description",
                "risk_level": "high",
                "target_files": [],
            },
        ]
        result = ui_helpers.render_plan_steps(steps)
        self.assertIn("steps-list", result)
        self.assertIn("step-number", result)
        self.assertIn("step-risk-low", result)
        self.assertIn("step-risk-high", result)

    def test_render_file_list(self):
        """Test file list rendering."""
        files = ["file1.py", "file2.py", "file3.py"]
        result = ui_helpers.render_file_list(files, "Test Files")
        self.assertIn("file-section", result)
        self.assertIn("Test Files", result)
        self.assertIn("file1.py", result)

    def test_render_file_list_empty(self):
        """Test empty file list."""
        result = ui_helpers.render_file_list([], "Test Files")
        self.assertIn("empty-state", result)

    def test_render_risk_notes(self):
        """Test risk notes rendering."""
        risks = ["Risk 1", "Risk 2"]
        result = ui_helpers.render_risk_notes(risks)
        self.assertIn("risk-list", result)
        self.assertIn("Risk 1", result)

    def test_render_risk_notes_empty(self):
        """Test empty risk notes."""
        result = ui_helpers.render_risk_notes([])
        self.assertIn("empty-state", result)
        self.assertIn("No significant risks", result)

    def test_render_dashboard_stats(self):
        """Test dashboard stats rendering."""
        stats = {
            "total": 10,
            "queued": 2,
            "in_progress": 3,
            "completed": 4,
            "failed": 1,
            "paused": 0,
        }
        result = ui_helpers.render_dashboard_stats(stats)
        self.assertIn("dashboard-stats", result)
        self.assertIn("stat-card", result)
        self.assertIn("10", result)  # Total
        self.assertIn("4", result)   # Completed


if __name__ == "__main__":
    unittest.main()

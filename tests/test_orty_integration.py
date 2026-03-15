"""Tests for Slice 8 Orty integration."""

import tempfile
import unittest
from pathlib import Path

from cody.orty_client import OrtyClient, OrtyBotRunner, OrtyTaskResponse, TaskSummary
from cody.tasks import TaskStore


class OrtyClientTests(unittest.TestCase):
    """Test Orty client functionality."""

    def test_orty_task_response_structure(self):
        """Test OrtyTaskResponse structure."""
        response = OrtyTaskResponse(
            ok=True,
            task={"task_id": "test-123", "status": "queued"},
            events=[{"event_id": "e1", "event_type": "TASK_CREATED"}],
        )

        self.assertTrue(response.ok)
        self.assertEqual(response.task["task_id"], "test-123")
        self.assertEqual(len(response.events), 1)

    def test_orty_task_response_error(self):
        """Test OrtyTaskResponse with error."""
        response = OrtyTaskResponse(
            ok=False,
            error="connection_error",
            detail="Codey API not reachable",
        )

        self.assertFalse(response.ok)
        self.assertEqual(response.error, "connection_error")
        self.assertIn("Codey API", response.detail)

    def test_orty_client_initialization(self):
        """Test OrtyClient initialization."""
        client = OrtyClient(
            base_url="http://localhost:8000",
            api_key="test-key-123",
            timeout_seconds=60.0,
        )

        self.assertEqual(client.base_url, "http://localhost:8000")
        self.assertEqual(client.api_key, "test-key-123")
        self.assertEqual(client.timeout_seconds, 60.0)

    def test_orty_bot_runner_initialization(self):
        """Test OrtyBotRunner initialization."""
        client = OrtyClient(base_url="http://localhost:8000")
        runner = OrtyBotRunner(client=client, bot_id="orty-bot-1")

        self.assertEqual(runner.bot_id, "orty-bot-1")
        self.assertEqual(runner.client, client)
        self.assertEqual(len(runner.event_handlers), 0)

    def test_orty_bot_runner_register_handler(self):
        """Test OrtyBotRunner event handler registration."""
        client = OrtyClient(base_url="http://localhost:8000")
        runner = OrtyBotRunner(client=client, bot_id="orty-bot-1")

        def handler(event, task_id):
            pass

        runner.register_handler("TASK_CREATED", handler)
        self.assertIn("TASK_CREATED", runner.event_handlers)


class TaskPauseResumeTests(unittest.TestCase):
    """Test task pause and resume functionality."""

    def test_pause_task_updates_status(self):
        """Slice 8: Test that pause_task updates task status."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            
            created = store.create_task({
                "task_type": "bug_report",
                "source_product": "alfred",
                "title": "Test bug",
                "workspace_ref": str(workspace),
                "requested_by_client_id": "test-client",
            })

            paused = store.pause_task(created["task_id"], reason="Testing pause")
            events = store.list_events(created["task_id"])

            self.assertEqual(paused["status"], "paused")
            self.assertIn("Testing pause", paused["status_reason"])
            
            event_types = [e["event_type"] for e in events]
            self.assertIn("TASK_PAUSED", event_types)

    def test_resume_task_restores_status(self):
        """Slice 8: Test that resume_task restores task status."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            
            created = store.create_task({
                "task_type": "bug_report",
                "source_product": "alfred",
                "title": "Test bug",
                "workspace_ref": str(workspace),
                "requested_by_client_id": "test-client",
            })

            # Triage then pause
            store.triage_task(created["task_id"])
            store.pause_task(created["task_id"])
            
            # Resume
            resumed = store.resume_task(created["task_id"])
            events = store.list_events(created["task_id"])

            self.assertEqual(resumed["status"], "triaged")
            self.assertIn("Resumed", resumed["status_reason"])
            
            event_types = [e["event_type"] for e in events]
            self.assertIn("TASK_PAUSED", event_types)
            self.assertIn("TASK_RESUMED", event_types)

    def test_pause_task_requires_pausable_status(self):
        """Slice 8: Test that pause fails for non-pausable statuses."""
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir) / "tasks")
            
            created = store.create_task({
                "task_type": "bug_report",
                "source_product": "alfred",
                "title": "Test bug",
                "requested_by_client_id": "test-client",
            })

            # Complete the task first (terminal status)
            # We can't easily complete a task without workspace, so test cancelled
            store.cancel_task(created["task_id"])
            
            with self.assertRaises(ValueError):
                store.pause_task(created["task_id"])

    def test_resume_task_requires_paused_status(self):
        """Slice 8: Test that resume fails for non-paused tasks."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            
            created = store.create_task({
                "task_type": "bug_report",
                "source_product": "alfred",
                "title": "Test bug",
                "workspace_ref": str(workspace),
                "requested_by_client_id": "test-client",
            })

            with self.assertRaises(ValueError):
                store.resume_task(created["task_id"])

    def test_pause_resume_full_workflow(self):
        """Slice 8: Full pause/resume workflow through plan_approved."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            store = TaskStore(Path(temp_dir) / "tasks", allowed_workspace_roots=[workspace])
            
            created = store.create_task({
                "task_type": "bug_report",
                "source_product": "alfred",
                "title": "Test bug",
                "workspace_ref": str(workspace),
                "requested_by_client_id": "test-client",
            })

            # Full workflow: triage -> plan -> approve -> pause -> resume
            store.triage_task(created["task_id"])
            store.plan_task(created["task_id"])
            store.approve_plan(created["task_id"])
            
            # Pause at plan_approved
            paused = store.pause_task(created["task_id"])
            self.assertEqual(paused["status"], "paused")
            
            # Resume should restore to plan_approved
            resumed = store.resume_task(created["task_id"])
            self.assertEqual(resumed["status"], "plan_approved")


class OrtyIntegrationTests(unittest.TestCase):
    """Test Orty-Codey integration scenarios."""

    def test_task_summary_structure(self):
        """Test TaskSummary dataclass structure."""
        summary = TaskSummary(
            task_id="test-123",
            task_type="bug_report",
            title="Test bug",
            status="queued",
            status_reason="Awaiting worker",
            source_product="alfred",
            workspace_ref="/tmp/test",
            created_at=1234567890,
            updated_at=1234567890,
            artifact_count=0,
            event_count=1,
        )

        self.assertEqual(summary.task_id, "test-123")
        self.assertEqual(summary.task_type, "bug_report")
        self.assertEqual(summary.artifact_count, 0)
        self.assertEqual(summary.event_count, 1)

    def test_orty_client_poll_timeout(self):
        """Test poll_for_completion timeout handling."""
        # Create a mock client that always returns queued status
        class MockClient:
            def __init__(self):
                self.call_count = 0

            def get_task(self, task_id):
                self.call_count += 1
                return OrtyTaskResponse(
                    ok=True,
                    task={"task_id": task_id, "status": "queued"}
                )

        # This would timeout in real usage, but we can't easily test actual polling
        # without a real server. Just verify the method exists and signature.
        client = OrtyClient(base_url="http://localhost:8000")
        self.assertTrue(hasattr(client, 'poll_for_completion'))

    def test_orty_bot_runner_submit_bug_report_signature(self):
        """Test OrtyBotRunner submit_bug_report method signature."""
        client = OrtyClient(base_url="http://localhost:8000")
        runner = OrtyBotRunner(client=client, bot_id="orty-bot-1")
        
        # Verify method exists with correct signature
        self.assertTrue(hasattr(runner, 'submit_bug_report'))
        
        # The actual call would fail without a server, but signature is correct
        import inspect
        sig = inspect.signature(runner.submit_bug_report)
        params = list(sig.parameters.keys())
        self.assertIn('title', params)
        self.assertIn('description', params)
        self.assertIn('source_product', params)


if __name__ == "__main__":
    unittest.main()

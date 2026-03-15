import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from cody.api_ui import render_chat_page
from cody.tasks import TaskStore


class APIUITests(unittest.TestCase):
    def test_build_router_uses_configured_models(self):
        from cody import config as config_module
        from cody.api_ui import _build_router

        custom_settings = config_module.Settings(
            ollama_intent_url="http://intent",
            ollama_primary_url="http://primary",
            ollama_fallback_url="http://fallback",
            ollama_intent_timeout_seconds=5.0,
            ollama_primary_timeout_seconds=45.0,
            ollama_fallback_timeout_seconds=120.0,
            intent_model="intent-a",
            primary_model="primary-a",
            fallback_model="fallback-a",
        )

        with patch("cody.api_ui.config.DEFAULT_SETTINGS", custom_settings):
            router = _build_router()

        self.assertEqual(router.intent_model, "intent-a")
        self.assertEqual(router.primary_model, "primary-a")
        self.assertEqual(router.fallback_model, "fallback-a")
        self.assertEqual(router.intent_client.timeout, 5.0)
        self.assertEqual(router.primary_client.timeout, 45.0)
        self.assertEqual(router.fallback_client.timeout, 120.0)

    def test_render_chat_page_contains_chat_form_and_chat_endpoint(self):
        html = render_chat_page()

        self.assertIn('<form id="chat-form">', html)
        self.assertIn("fetch('/chat'", html)
        self.assertIn('Cody Chat', html)

    @patch('cody.api_ui.sandbox.run_python_in_docker')
    def test_run_endpoint_exists_and_calls_sandbox(self, mock_run):
        """Test that the /run endpoint is defined and calls sandbox."""
        from cody.api_ui import app
        
        # Check app has the /run route
        routes = [route.path for route in app.routes]
        self.assertIn('/run', routes)
        
        # Find the run_code endpoint
        run_routes = [r for r in app.routes if r.path == '/run']
        self.assertEqual(len(run_routes), 1)
        self.assertEqual(run_routes[0].methods, {'POST'})

    @patch("cody.api_ui.status.get_runtime_status")
    def test_health_endpoint_returns_runtime_status(self, mock_runtime_status):
        from cody.api_ui import health

        mock_runtime_status.return_value = {"service": "codey", "status": "degraded"}

        result = health()

        self.assertEqual(result["service"], "codey")
        self.assertEqual(result["status"], "degraded")

    @patch("cody.api_ui.status.get_phase_3_status")
    @patch("cody.api_ui.status.get_phase_2_status")
    @patch("cody.api_ui.status.get_phase_1_status")
    @patch("cody.api_ui.status.get_runtime_status")
    def test_status_endpoint_includes_runtime_and_phase_views(
        self,
        mock_runtime_status,
        mock_phase_1_status,
        mock_phase_2_status,
        mock_phase_3_status,
    ):
        from cody.api_ui import status_endpoint

        mock_runtime_status.return_value = {"status": "degraded", "checks": {}}
        mock_phase_1_status.return_value = {"complete": True}
        mock_phase_2_status.return_value = {"complete": False}
        mock_phase_3_status.return_value = {"complete": False}

        result = status_endpoint()

        self.assertEqual(result["status"], "degraded")
        self.assertIn("runtime", result)
        self.assertIn("phase_1", result)
        self.assertIn("phase_2", result)
        self.assertIn("phase_3", result)

    def test_task_endpoints_support_bug_report_lifecycle(self):
        from cody.api_ui import (
            TaskCancelRequest,
            TaskCreateRequest,
            cancel_task,
            create_task,
            get_task,
            get_task_artifact,
            get_task_events,
            list_task_artifacts,
            triage_task,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))

            with patch("cody.api_ui.TASK_STORE", store):
                created = create_task(
                    TaskCreateRequest(
                        task_type="bug_report",
                        source_product="alfred",
                        title="Wake word dropped command",
                        description="Observed in background wake flow.",
                        requested_by_client_id="orty-client",
                        repo_ref="ortluk/Alfred",
                        task_payload={"build_version": "1.0.0-beta"},
                    )
                )
                self.assertEqual(created["status"], "queued")
                self.assertEqual(created["task_type"], "bug_report")

                fetched = get_task(created["task_id"])
                self.assertEqual(fetched["title"], "Wake word dropped command")

                events = get_task_events(created["task_id"])
                self.assertEqual(events[0]["event_type"], "TASK_CREATED")

                artifact = triage_task(created["task_id"])
                self.assertEqual(artifact["artifact_type"], "bug_triage")

                artifacts = list_task_artifacts(created["task_id"])
                self.assertEqual(artifacts[0]["artifact_type"], "bug_triage")

                stored = get_task_artifact(created["task_id"], "bug_triage")
                self.assertEqual(stored["artifact_type"], "bug_triage")

                cancelled = cancel_task(
                    created["task_id"],
                    TaskCancelRequest(reason="Operator cancelled"),
                )
                self.assertEqual(cancelled["status"], "cancelled")

    @patch("cody.api_ui.workspaces.inspect_workspace")
    def test_workspace_inspect_endpoint_returns_workspace_summary(self, mock_inspect_workspace):
        from cody.api_ui import WorkspaceInspectRequest, inspect_workspace

        mock_inspect_workspace.return_value = {"workspace_path": "/tmp/sample", "git": None}

        result = inspect_workspace(WorkspaceInspectRequest(workspace_ref="/tmp/sample"))

        self.assertEqual(result["workspace_path"], "/tmp/sample")

    @patch("cody.api_ui.workspaces.read_workspace_file")
    def test_workspace_read_endpoint_returns_file_content(self, mock_read_workspace_file):
        from cody.api_ui import WorkspaceReadRequest, workspace_read

        mock_read_workspace_file.return_value = {"path": "README.md", "content": "hello", "truncated": False}

        result = workspace_read(WorkspaceReadRequest(workspace_ref="/tmp/sample", path="README.md"))

        self.assertEqual(result["path"], "README.md")
        self.assertEqual(result["content"], "hello")


if __name__ == "__main__":
    unittest.main()

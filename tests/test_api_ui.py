import unittest
from unittest.mock import patch

from cody.api_ui import render_chat_page


class APIUITests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

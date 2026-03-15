import unittest
from unittest.mock import patch
from urllib import error

from cody import config, runtime
from cody.sandbox import DockerCommandResolution


class RuntimeHealthTests(unittest.TestCase):
    @patch("cody.runtime.sandbox.resolve_docker_command")
    def test_check_docker_available_reports_success(self, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("docker",),
            source="host",
            status="success",
            version="27.0.1",
        )

        result = runtime.check_docker_available()

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertIn("27.0.1", result.detail)

    @patch("cody.runtime.sandbox.resolve_docker_command")
    def test_check_docker_available_reports_non_zero_exit(self, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=False,
            source="host",
            status="execution_failed",
            detail="Docker probe failed via host: daemon down",
        )

        result = runtime.check_docker_available()

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "execution_failed")
        self.assertIn("daemon down", result.detail)

    @patch("cody.runtime.sandbox.resolve_docker_command")
    def test_check_docker_available_reports_wsl_success(self, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("wsl", "-e", "docker"),
            source="wsl",
            status="success",
            version="28.2.2",
        )

        result = runtime.check_docker_available()

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertIn("via wsl", result.detail)

    @patch("cody.runtime.request.urlopen")
    def test_check_provider_reachable_reports_timeout(self, mock_urlopen):
        mock_urlopen.side_effect = TimeoutError()

        result = runtime.check_provider_reachable("primary", "http://127.0.0.1:11434")

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "timeout")

    @patch("cody.runtime.request.urlopen")
    def test_check_provider_reachable_reports_unavailable(self, mock_urlopen):
        mock_urlopen.side_effect = error.URLError("connection refused")

        result = runtime.check_provider_reachable("primary", "http://127.0.0.1:11434")

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "unavailable")
        self.assertIn("connection refused", result.detail)

    @patch("cody.runtime.request.urlopen")
    def test_check_provider_reachable_reports_http_failure(self, mock_urlopen):
        mock_urlopen.side_effect = error.HTTPError(
            url="http://127.0.0.1:11434/api/tags",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=None,
        )

        result = runtime.check_provider_reachable("primary", "http://127.0.0.1:11434")

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "execution_failed")
        self.assertIn("HTTP 503", result.detail)

    @patch("cody.runtime.request.urlopen")
    def test_check_model_available_reports_cloud_success(self, mock_urlopen):
        mock_urlopen.return_value.__enter__.return_value.read.return_value = (
            b'{"remote_model":"qwen3-coder:480b","remote_host":"https://ollama.com:443"}'
        )

        result = runtime.check_model_available(
            "primary",
            "http://127.0.0.1:11434",
            "qwen3-coder:480b-cloud",
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertIn("ollama.com", result.detail)
        self.assertIn("qwen3-coder:480b", result.detail)

    @patch("cody.runtime.request.urlopen")
    def test_check_model_available_reports_not_found(self, mock_urlopen):
        mock_urlopen.side_effect = error.HTTPError(
            url="http://127.0.0.1:11434/api/show",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=None,
        )
        mock_urlopen.side_effect.read = lambda: b'{"error":"model \\"deepseek-coder:6.7b\\" not found"}'

        result = runtime.check_model_available(
            "fallback",
            "http://127.0.0.1:11434",
            "deepseek-coder:6.7b",
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.status, "unavailable")
        self.assertIn("deepseek-coder:6.7b", result.detail)

    @patch("cody.runtime.check_provider_reachable")
    @patch("cody.runtime.check_model_available")
    @patch("cody.runtime.check_writable_path")
    @patch("cody.runtime.check_docker_available")
    def test_get_runtime_health_reports_degraded_dependencies(
        self,
        mock_docker,
        mock_writable,
        mock_model,
        mock_provider,
    ):
        settings = config.Settings(
            ollama_intent_url="http://intent",
            ollama_primary_url="http://primary",
            ollama_fallback_url="http://fallback",
        )
        mock_docker.return_value = runtime.CheckResult(
            ok=False,
            status="unavailable",
            detail="Docker missing",
        )
        mock_writable.return_value = runtime.CheckResult(
            ok=True,
            status="success",
            detail="Writable",
            location="/tmp/memory.json",
        )
        mock_provider.side_effect = [
            runtime.CheckResult(ok=False, status="timeout", detail="intent timeout"),
            runtime.CheckResult(ok=False, status="unavailable", detail="primary down"),
            runtime.CheckResult(ok=True, status="success", detail="fallback up"),
        ]
        mock_model.side_effect = [
            runtime.CheckResult(ok=False, status="unavailable", detail="primary missing"),
            runtime.CheckResult(ok=True, status="success", detail="fallback available"),
        ]

        result = runtime.get_runtime_health(settings)

        self.assertEqual(result["status"], "degraded")
        self.assertFalse(result["ready_for_execution"])
        self.assertTrue(result["ready_for_chat"])
        self.assertFalse(result["checks"]["docker"]["ok"])
        self.assertEqual(result["checks"]["providers"]["intent"]["status"], "timeout")
        self.assertEqual(result["checks"]["providers"]["fallback"]["status"], "success")
        self.assertEqual(result["checks"]["models"]["primary"]["status"], "unavailable")
        self.assertEqual(result["checks"]["models"]["fallback"]["status"], "success")

    @patch("cody.runtime.check_provider_reachable")
    @patch("cody.runtime.check_model_available")
    @patch("cody.runtime.check_writable_path")
    @patch("cody.runtime.check_docker_available")
    def test_get_runtime_health_does_not_require_intent_provider_for_current_chat_flow(
        self,
        mock_docker,
        mock_writable,
        mock_model,
        mock_provider,
    ):
        settings = config.Settings(
            ollama_intent_url="http://intent",
            ollama_primary_url="http://primary",
            ollama_fallback_url="http://fallback",
        )
        mock_docker.return_value = runtime.CheckResult(
            ok=True,
            status="success",
            detail="Docker ready",
        )
        mock_writable.return_value = runtime.CheckResult(
            ok=True,
            status="success",
            detail="Writable",
            location="/tmp/memory.json",
        )
        mock_provider.side_effect = [
            runtime.CheckResult(ok=False, status="timeout", detail="intent timeout"),
            runtime.CheckResult(ok=True, status="success", detail="primary up"),
            runtime.CheckResult(ok=False, status="unavailable", detail="fallback down"),
        ]
        mock_model.side_effect = [
            runtime.CheckResult(ok=True, status="success", detail="primary available"),
            runtime.CheckResult(ok=False, status="unavailable", detail="fallback missing"),
        ]

        result = runtime.get_runtime_health(settings)

        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["ready_for_chat"])
        self.assertTrue(result["ready_for_execution"])
        self.assertTrue(result["checks"]["intent_routing"]["ok"])


if __name__ == "__main__":
    unittest.main()

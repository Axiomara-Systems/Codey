import unittest
from unittest.mock import patch, MagicMock

from cody.sandbox import DockerCommandResolution, DockerPolicy, run_python_in_docker


class DockerPolicyTests(unittest.TestCase):
    def test_policy_generates_expected_restriction_flags(self):
        flags = DockerPolicy().to_docker_flags()

        self.assertIn("--network", flags)
        self.assertIn("none", flags)
        self.assertIn("--read-only", flags)
        self.assertIn("--cap-drop", flags)
        self.assertIn("ALL", flags)
        self.assertIn("--memory", flags)
        self.assertIn("--pids-limit", flags)

    def test_policy_has_increased_timeout_for_complex_code(self):
        policy = DockerPolicy()
        self.assertEqual(policy.timeout_seconds, 30)

    def test_policy_default_values_are_secure(self):
        policy = DockerPolicy()
        
        self.assertEqual(policy.image, "python:3.12-alpine")
        self.assertEqual(policy.memory, "128m")
        self.assertEqual(policy.cpus, "0.5")
        self.assertEqual(policy.pids_limit, 64)
        self.assertEqual(policy.user, "65534:65534")
        self.assertTrue(policy.network_none)
        self.assertTrue(policy.read_only)
        self.assertTrue(policy.cap_drop_all)


class RunPythonInDockerTests(unittest.TestCase):
    @patch('cody.sandbox.resolve_docker_command')
    @patch('cody.sandbox.subprocess.run')
    def test_run_python_in_docker_returns_output(self, mock_run, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("docker",),
            source="host",
            status="success",
            version="27.0.1",
        )
        mock_run.return_value = MagicMock(
            stdout="hello\n",
            stderr="",
            returncode=0
        )
        
        result = run_python_in_docker("print('hello')")
        
        self.assertTrue(result["ok"])
        self.assertEqual(result["stdout"], "hello\n")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["docker_source"], "host")

    @patch('cody.sandbox.resolve_docker_command')
    @patch('cody.sandbox.subprocess.run')
    def test_run_python_in_docker_handles_timeout(self, mock_run, mock_resolve_docker):
        import subprocess
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("docker",),
            source="host",
            status="success",
            version="27.0.1",
        )
        mock_run.side_effect = subprocess.TimeoutExpired("cmd", 30)
        
        result = run_python_in_docker("print('slow')")
        
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "sandbox_timeout")

    @patch('cody.sandbox.resolve_docker_command')
    def test_run_python_in_docker_handles_docker_not_found(self, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=False,
            source="host",
            status="unavailable",
            detail="Docker command not found via host.",
        )
        
        result = run_python_in_docker("print('hello')")
        
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "docker_not_available")

    @patch('cody.sandbox.resolve_docker_command')
    @patch('cody.sandbox.subprocess.run')
    def test_run_python_in_docker_treats_non_zero_exit_as_failure(self, mock_run, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("docker",),
            source="host",
            status="success",
            version="27.0.1",
        )
        mock_run.return_value = MagicMock(
            stdout="partial output\n",
            stderr="boom\n",
            returncode=7
        )

        result = run_python_in_docker("raise SystemExit(7)")

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "sandbox_execution_failed")
        self.assertEqual(result["exit_code"], 7)
        self.assertEqual(result["stdout"], "partial output\n")
        self.assertEqual(result["stderr"], "boom\n")

    @patch('cody.sandbox.resolve_docker_command')
    @patch('cody.sandbox.subprocess.run')
    def test_run_python_in_docker_uses_wsl_docker_when_resolved(self, mock_run, mock_resolve_docker):
        mock_resolve_docker.return_value = DockerCommandResolution(
            ok=True,
            command_prefix=("wsl", "-e", "docker"),
            source="wsl",
            status="success",
            version="28.2.2",
        )
        mock_run.return_value = MagicMock(
            stdout="hello from wsl\n",
            stderr="",
            returncode=0
        )

        result = run_python_in_docker("print('hello from wsl')")

        self.assertTrue(result["ok"])
        self.assertEqual(result["docker_source"], "wsl")
        invoked = mock_run.call_args.args[0]
        self.assertEqual(invoked[:3], ["wsl", "-e", "docker"])


if __name__ == "__main__":
    unittest.main()

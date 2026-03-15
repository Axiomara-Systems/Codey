import os
import tempfile
import unittest
from unittest.mock import patch

from codey.status import get_phase_1_status, get_phase_2_status, get_phase_3_status


class StatusTests(unittest.TestCase):
    def test_phase_1_status_independent_of_working_directory(self):
        original_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                os.chdir(temp_dir)
                status = get_phase_1_status()
            finally:
                os.chdir(original_cwd)

        self.assertTrue(status["architecture_metadata_versioned"])

    def test_phase_1_status_shape(self):
        status = get_phase_1_status()

        self.assertIn("tcp_contract_locked", status)
        self.assertIn("docker_policy_validated", status)
        self.assertIn("architecture_metadata_versioned", status)
        self.assertIn("complete", status)

        self.assertIsInstance(status["tcp_contract_locked"], bool)
        self.assertIsInstance(status["docker_policy_validated"], bool)
        self.assertIsInstance(status["architecture_metadata_versioned"], bool)
        self.assertEqual(
            status["complete"],
            status["tcp_contract_locked"]
            and status["docker_policy_validated"]
            and status["architecture_metadata_versioned"],
        )

    def test_phase_2_status_shape(self):
        status = get_phase_2_status()

        self.assertIn("tooling_contract_expanded", status)
        self.assertIn("memory_quality_controls", status)
        self.assertIn("phase_2_metadata_versioned", status)
        self.assertIn("complete", status)

        self.assertIsInstance(status["tooling_contract_expanded"], bool)
        self.assertIsInstance(status["memory_quality_controls"], bool)
        self.assertIsInstance(status["phase_2_metadata_versioned"], bool)
        self.assertEqual(
            status["complete"],
            status["tooling_contract_expanded"]
            and status["memory_quality_controls"]
            and status["phase_2_metadata_versioned"],
        )

    @patch("cody.status.get_runtime_status")
    def test_phase_2_status_reflects_degraded_runtime_truth(self, mock_runtime_status):
        mock_runtime_status.return_value = {
            "status": "degraded",
            "checks": {
                "docker": {"ok": True},
                "memory_path": {"ok": False},
                "providers": {
                    "intent": {"ok": False},
                    "primary": {"ok": False},
                    "fallback": {"ok": True},
                },
            },
        }

        status = get_phase_2_status()

        self.assertTrue(status["tooling_contract_expanded"])
        self.assertFalse(status["memory_quality_controls"])
        self.assertFalse(status["complete"])

    def test_phase_3_status_shape(self):
        status = get_phase_3_status()

        self.assertIn("multi_phase_status_available", status)
        self.assertIn("tcp_contract_supports_phase_3", status)
        self.assertIn("phase_3_metadata_versioned", status)
        self.assertIn("complete", status)

        self.assertIsInstance(status["multi_phase_status_available"], bool)
        self.assertIsInstance(status["tcp_contract_supports_phase_3"], bool)
        self.assertIsInstance(status["phase_3_metadata_versioned"], bool)
        self.assertEqual(
            status["complete"],
            status["multi_phase_status_available"]
            and status["tcp_contract_supports_phase_3"]
            and status["phase_3_metadata_versioned"],
        )


if __name__ == "__main__":
    unittest.main()

import json
import socket
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cody.tcp_server import NDJSONRequestHandler, ThreadedTCPServer, handle_command
from cody.tasks import TaskStore


class StubRouter:
    def __init__(self, reply: str, provider: str = "stub"):
        self.reply = reply
        self.provider = provider
        self.calls = []

    def route_chat(self, message: str, request_id=None, recipient="unknown") -> dict:
        self.calls.append({"message": message, "request_id": request_id, "recipient": recipient})
        return {"reply": self.reply, "provider": self.provider}


class TCPProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadedTCPServer(("127.0.0.1", 0), NDJSONRequestHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def _send_line(self, line: bytes) -> dict:
        with socket.create_connection(("127.0.0.1", self.port), timeout=2) as sock:
            sock.sendall(line)
            response = b""
            while not response.endswith(b"\n"):
                chunk = sock.recv(4096)
                if not chunk:
                    break
                response += chunk
        return json.loads(response.decode("utf-8"))

    def test_ping_command(self):
        response = self._send_line(b'{"cmd":"ping"}\n')
        self.assertEqual(response, {"ok": True, "reply": "pong"})

    def test_phase_2_status_command(self):
        response = self._send_line(b'{"cmd":"get_phase_2_status"}\n')
        self.assertTrue(response["ok"])
        self.assertIn("status", response)
        self.assertIn("tooling_contract_expanded", response["status"])

    def test_phase_3_status_command(self):
        response = self._send_line(b'{"cmd":"get_phase_3_status"}\n')
        self.assertTrue(response["ok"])
        self.assertIn("status", response)
        self.assertIn("tcp_contract_supports_phase_3", response["status"])

    def test_build_router_uses_configured_models(self):
        from cody import config as config_module
        from cody.tcp_server import _build_router

        custom_settings = config_module.Settings(
            ollama_intent_url="http://intent",
            ollama_primary_url="http://primary",
            ollama_fallback_url="http://fallback",
            ollama_intent_timeout_seconds=5.0,
            ollama_primary_timeout_seconds=45.0,
            ollama_fallback_timeout_seconds=120.0,
            intent_model="intent-b",
            primary_model="primary-b",
            fallback_model="fallback-b",
        )

        with patch("cody.tcp_server.config.DEFAULT_SETTINGS", custom_settings):
            router = _build_router()

        self.assertEqual(router.intent_model, "intent-b")
        self.assertEqual(router.primary_model, "primary-b")
        self.assertEqual(router.fallback_model, "fallback-b")
        self.assertEqual(router.intent_client.timeout, 5.0)
        self.assertEqual(router.primary_client.timeout, 45.0)
        self.assertEqual(router.fallback_client.timeout, 120.0)

    def test_invalid_json_framing(self):
        response = self._send_line(b'{"cmd":"ping"\n')
        self.assertEqual(response["ok"], False)
        self.assertEqual(response["error"], "invalid_json")

    def test_chat_uses_provided_router_instance(self):
        router_a = StubRouter(reply="a")
        router_b = StubRouter(reply="b")

        response_a = handle_command(
            {"cmd": "chat", "message": "hello from a"},
            router=router_a,
            request_id="req-a",
            recipient="api-http",
        )
        response_b = handle_command(
            {"cmd": "chat", "message": "hello from b"},
            router=router_b,
            request_id="req-b",
            recipient="tcp-client",
        )

        self.assertEqual(response_a, {"ok": True, "reply": "a", "provider": "stub"})
        self.assertEqual(response_b, {"ok": True, "reply": "b", "provider": "stub"})
        self.assertEqual(router_a.calls[0]["message"], "hello from a")
        self.assertEqual(router_b.calls[0]["message"], "hello from b")
        self.assertEqual(router_a.calls[0]["recipient"], "api-http")
        self.assertEqual(router_b.calls[0]["recipient"], "tcp-client")
        self.assertEqual(router_a.calls[0]["request_id"], "req-a")
        self.assertEqual(router_b.calls[0]["request_id"], "req-b")

    def test_task_commands_support_bug_report_lifecycle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = TaskStore(Path(temp_dir))
            with patch("cody.tcp_server.TASK_STORE", store):
                created = handle_command(
                    {
                        "cmd": "create_task",
                        "task": {
                            "task_type": "bug_report",
                            "source_product": "alfred",
                            "title": "Bug report from Orty",
                            "requested_by_client_id": "orty-client",
                        },
                    }
                )
                self.assertTrue(created["ok"])
                task_id = created["task"]["task_id"]

                fetched = handle_command({"cmd": "get_task", "task_id": task_id})
                self.assertTrue(fetched["ok"])
                self.assertEqual(fetched["task"]["status"], "queued")

                events = handle_command({"cmd": "list_task_events", "task_id": task_id})
                self.assertTrue(events["ok"])
                self.assertEqual(events["events"][0]["event_type"], "TASK_CREATED")

                triaged = handle_command({"cmd": "triage_task", "task_id": task_id})
                self.assertTrue(triaged["ok"])
                self.assertEqual(triaged["artifact"]["artifact_type"], "bug_triage")

                artifacts = handle_command({"cmd": "list_task_artifacts", "task_id": task_id})
                self.assertTrue(artifacts["ok"])
                self.assertEqual(artifacts["artifacts"][0]["artifact_type"], "bug_triage")

                artifact = handle_command(
                    {
                        "cmd": "get_task_artifact",
                        "task_id": task_id,
                        "artifact_type": "bug_triage",
                    }
                )
                self.assertTrue(artifact["ok"])
                self.assertEqual(artifact["artifact"]["artifact_type"], "bug_triage")

                cancelled = handle_command(
                    {
                        "cmd": "cancel_task",
                        "task_id": task_id,
                        "reason": "Paused by Orty",
                    }
                )
                self.assertTrue(cancelled["ok"])
                self.assertEqual(cancelled["task"]["status"], "cancelled")

    @patch("cody.tcp_server.workspaces.inspect_workspace")
    def test_workspace_inspect_command_routes_to_workspace_tools(self, mock_inspect_workspace):
        mock_inspect_workspace.return_value = {"workspace_path": "/tmp/sample", "git": None}

        result = handle_command({"cmd": "inspect_workspace", "workspace_ref": "/tmp/sample"})

        self.assertTrue(result["ok"])
        self.assertEqual(result["workspace"]["workspace_path"], "/tmp/sample")

    @patch("cody.tcp_server.workspaces.read_workspace_file")
    def test_workspace_read_command_routes_to_workspace_tools(self, mock_read_workspace_file):
        mock_read_workspace_file.return_value = {
            "path": "README.md",
            "content": "hello",
            "truncated": False,
        }

        result = handle_command(
            {"cmd": "read_workspace_file", "workspace_ref": "/tmp/sample", "path": "README.md"}
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["file"]["path"], "README.md")


if __name__ == "__main__":
    unittest.main()

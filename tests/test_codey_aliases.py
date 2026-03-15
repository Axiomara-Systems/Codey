import unittest

from codey.api_ui import render_chat_page
from codey.runtime import resolve_data_path
from codey.tcp_server import handle_command
from codey.tasks import TaskStore
from codey.triage import triage_bug_report
from codey.workspaces import inspect_workspace


class CodeyAliasTests(unittest.TestCase):
    def test_canonical_api_ui_module_renders_chat_page(self):
        html = render_chat_page()
        self.assertIn("Chat", html)

    def test_canonical_tcp_module_exposes_handle_command(self):
        result = handle_command({"cmd": "ping"})
        self.assertEqual(result, {"ok": True, "reply": "pong"})

    def test_canonical_runtime_module_exposes_path_resolution(self):
        result = resolve_data_path("data/long_term_memory.json")
        self.assertTrue(str(result).endswith("data\\long_term_memory.json") or str(result).endswith("data/long_term_memory.json"))

    def test_canonical_tasks_module_exposes_task_store(self):
        store = TaskStore("data/test-tasks")
        self.assertIsNotNone(store)

    def test_canonical_workspaces_module_exposes_workspace_tools(self):
        self.assertTrue(callable(inspect_workspace))

    def test_canonical_triage_module_exposes_triage_helpers(self):
        self.assertTrue(callable(triage_bug_report))


if __name__ == "__main__":
    unittest.main()

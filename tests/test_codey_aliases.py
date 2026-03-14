import unittest

from codey.api_ui import render_chat_page
from codey.tcp_server import handle_command


class CodeyAliasTests(unittest.TestCase):
    def test_canonical_api_ui_module_renders_chat_page(self):
        html = render_chat_page()
        self.assertIn("Chat", html)

    def test_canonical_tcp_module_exposes_handle_command(self):
        result = handle_command({"cmd": "ping"})
        self.assertEqual(result, {"ok": True, "reply": "pong"})


if __name__ == "__main__":
    unittest.main()

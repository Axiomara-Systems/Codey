import subprocess
import tempfile
import unittest
from pathlib import Path

from cody import workspaces


class WorkspaceToolTests(unittest.TestCase):
    def test_workspace_tools_inspect_seeded_repo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo_path = Path(temp_dir) / "sample-repo"
            repo_path.mkdir()
            (repo_path / "src").mkdir()
            (repo_path / "tests").mkdir()
            (repo_path / "src" / "app.py").write_text(
                "def greet(name: str) -> str:\n    return f'Hello, {name}'\n",
                encoding="utf-8",
            )
            (repo_path / "tests" / "test_app.py").write_text(
                "from src.app import greet\n\n\ndef test_greet():\n    assert greet('Ada') == 'Hello, Ada'\n",
                encoding="utf-8",
            )

            subprocess.run(["git", "init", str(repo_path)], check=True, capture_output=True, text=True)

            inspection = workspaces.inspect_workspace(
                str(repo_path),
                allowed_roots=[repo_path],
            )
            tree = workspaces.list_workspace_tree(
                str(repo_path),
                allowed_roots=[repo_path],
            )
            search = workspaces.search_workspace(
                str(repo_path),
                "greet",
                allowed_roots=[repo_path],
            )
            file_read = workspaces.read_workspace_file(
                str(repo_path),
                "src/app.py",
                allowed_roots=[repo_path],
            )
            discovered = workspaces.discover_workspace_tests(
                str(repo_path),
                allowed_roots=[repo_path],
            )

            self.assertEqual(inspection["workspace_path"], str(repo_path.resolve()))
            self.assertIsNotNone(inspection["git"])
            self.assertEqual(inspection["git"]["top_level"], str(repo_path.resolve()))
            self.assertTrue(any(entry["path"] == "src/app.py" for entry in tree["entries"]))
            self.assertTrue(any(match["path"] == "src/app.py" for match in search["matches"]))
            self.assertIn("def greet", file_read["content"])
            self.assertIn("tests/test_app.py", discovered["tests"])

    def test_out_of_bounds_file_read_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo_path = Path(temp_dir) / "sample-repo"
            repo_path.mkdir()
            outside_path = Path(temp_dir) / "outside.txt"
            outside_path.write_text("do not read", encoding="utf-8")

            with self.assertRaises(workspaces.WorkspaceBoundaryError):
                workspaces.read_workspace_file(
                    str(repo_path),
                    "../outside.txt",
                    allowed_roots=[repo_path],
                )

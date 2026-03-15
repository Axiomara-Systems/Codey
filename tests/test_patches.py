"""Tests for Slice 7 patch and verification functionality."""

import tempfile
import unittest
from pathlib import Path

from cody import patches


class PatchExecutorTests(unittest.TestCase):
    """Test controlled file patch operations."""

    def test_apply_patch_create_file(self):
        """Test creating a new file with a patch."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="create",
                file_path="test.py",
                new_content="print('hello')\n",
                description="Create test file",
            )

            self.assertTrue(result.ok)
            self.assertEqual(result.operation_type, "create")
            self.assertEqual(result.file_path, "test.py")
            self.assertEqual(result.exit_code, 0)
            
            # Verify file was created
            created_file = workspace / "test.py"
            self.assertTrue(created_file.exists())
            self.assertEqual(created_file.read_text(), "print('hello')\n")

    def test_apply_patch_modify_file(self):
        """Test modifying an existing file with a patch."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            test_file = workspace / "test.py"
            test_file.write_text("print('old')\n")
            
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="modify",
                file_path="test.py",
                new_content="print('new')\n",
                description="Modify test file",
            )

            self.assertTrue(result.ok)
            self.assertEqual(result.operation_type, "modify")
            self.assertIsNotNone(result.diff)
            self.assertIn("-print('old')", result.diff)
            self.assertIn("+print('new')", result.diff)
            
            # Verify file was modified
            self.assertEqual(test_file.read_text(), "print('new')\n")

    def test_apply_patch_delete_file(self):
        """Test deleting a file with a patch."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            test_file = workspace / "test.py"
            test_file.write_text("print('hello')\n")
            
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="delete",
                file_path="test.py",
                new_content=None,
                description="Delete test file",
            )

            self.assertTrue(result.ok)
            self.assertEqual(result.operation_type, "delete")
            self.assertFalse(test_file.exists())

    def test_apply_patch_rejects_path_escape(self):
        """Test that patches cannot escape workspace boundary."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="create",
                file_path="../escape.py",
                new_content="malicious\n",
                description="Escape attempt",
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.error, "path_validation_failed")

    def test_apply_patch_create_existing_file_fails(self):
        """Test that creating an existing file fails."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            test_file = workspace / "existing.py"
            test_file.write_text("exists\n")
            
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="create",
                file_path="existing.py",
                new_content="new content\n",
                description="Create existing file",
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.error, "file_already_exists")

    def test_apply_patch_modify_nonexistent_file_fails(self):
        """Test that modifying a non-existent file fails."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="modify",
                file_path="nonexistent.py",
                new_content="new content\n",
                description="Modify nonexistent file",
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.error, "file_not_found")

    def test_apply_patch_creates_parent_directories(self):
        """Test that patches create parent directories as needed."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            executor = patches.PatchExecutor(workspace)

            result = executor.apply_patch(
                operation_type="create",
                file_path="deep/nested/path/test.py",
                new_content="print('nested')\n",
                description="Create nested file",
            )

            self.assertTrue(result.ok)
            nested_file = workspace / "deep" / "nested" / "path" / "test.py"
            self.assertTrue(nested_file.exists())


class VerificationRunnerTests(unittest.TestCase):
    """Test verification command execution."""

    def test_run_command_success(self):
        """Test running a successful verification command."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            runner = patches.VerificationRunner(workspace)

            result = runner.run_command(
                command_type="custom",
                command="echo 'hello'",
            )

            self.assertTrue(result.ok)
            self.assertEqual(result.command_type, "custom")
            self.assertEqual(result.exit_code, 0)
            self.assertIn("hello", result.stdout)

    def test_run_command_failure(self):
        """Test running a failing verification command."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            runner = patches.VerificationRunner(workspace)

            result = runner.run_command(
                command_type="test",
                command="exit 1",
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.command_type, "test")
            self.assertEqual(result.exit_code, 1)

    def test_run_command_timeout(self):
        """Test command timeout handling."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            runner = patches.VerificationRunner(workspace, timeout_seconds=1)

            result = runner.run_command(
                command_type="custom",
                command="sleep 5",
                timeout_seconds=1,
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.error, "command_timeout")

    def test_run_command_cwd_escape_rejected(self):
        """Test that cwd cannot escape workspace boundary."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            runner = patches.VerificationRunner(workspace)

            result = runner.run_command(
                command_type="custom",
                command="echo test",
                cwd="../escape",
            )

            self.assertFalse(result.ok)
            self.assertEqual(result.error, "cwd_validation_failed")


class ApplyPatchesFunctionTests(unittest.TestCase):
    """Test the apply_patches helper function."""

    def test_apply_multiple_patches(self):
        """Test applying multiple patches in sequence."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
            # Create initial file
            (workspace / "existing.py").write_text("old\n")

            patches_list = [
                {
                    "operation_type": "create",
                    "file_path": "new.py",
                    "new_content": "new file\n",
                    "description": "Create new file",
                },
                {
                    "operation_type": "modify",
                    "file_path": "existing.py",
                    "new_content": "modified\n",
                    "description": "Modify existing file",
                },
            ]

            result = patches.apply_patches(
                workspace_ref=str(workspace),
                patches=patches_list,
                allowed_roots=[workspace],
            )

            self.assertTrue(result["ok"])
            self.assertEqual(result["summary"]["total"], 2)
            self.assertEqual(result["summary"]["success"], 2)
            self.assertEqual(result["summary"]["failed"], 0)

            # Verify both files
            self.assertEqual((workspace / "new.py").read_text(), "new file\n")
            self.assertEqual((workspace / "existing.py").read_text(), "modified\n")

    def test_apply_patches_partial_failure(self):
        """Test that partial failures are reported correctly."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
            patches_list = [
                {
                    "operation_type": "create",
                    "file_path": "good.py",
                    "new_content": "good\n",
                    "description": "Good patch",
                },
                {
                    "operation_type": "modify",
                    "file_path": "nonexistent.py",
                    "new_content": "fails\n",
                    "description": "Failing patch",
                },
            ]

            result = patches.apply_patches(
                workspace_ref=str(workspace),
                patches=patches_list,
                allowed_roots=[workspace],
            )

            self.assertFalse(result["ok"])
            self.assertEqual(result["summary"]["total"], 2)
            self.assertEqual(result["summary"]["success"], 1)
            self.assertEqual(result["summary"]["failed"], 1)


class RunVerificationFunctionTests(unittest.TestCase):
    """Test the run_verification helper function."""

    def test_run_test_command(self):
        """Test running a test-type verification."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
            # Create a simple test file
            test_file = workspace / "test_sample.py"
            test_file.write_text("def test_pass(): assert True\n")

            result = patches.run_verification(
                workspace_ref=str(workspace),
                command_type="test",
                command="python -m pytest test_sample.py -v",
                allowed_roots=[workspace],
            )

            self.assertTrue(result["ok"])
            self.assertEqual(result["command_type"], "test")

    def test_run_lint_command(self):
        """Test running a lint-type verification."""
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            
            # Create a Python file
            py_file = workspace / "sample.py"
            py_file.write_text("x=1\n")

            result = patches.run_verification(
                workspace_ref=str(workspace),
                command_type="lint",
                command="python -m py_compile sample.py",
                allowed_roots=[workspace],
            )

            # py_compile returns 0 on success
            self.assertTrue(result["ok"])
            self.assertEqual(result["command_type"], "lint")


if __name__ == "__main__":
    unittest.main()

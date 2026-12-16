"""Tests for Slice 7 capabilities."""

import pytest
import tempfile
from pathlib import Path

from cody.slice7.patches import PatchGenerator, PatchExecutor, PatchOperation, PatchResult
from cody.slice7.verification import VerificationRunner, VerificationResult


class TestPatchOperation:
    """Tests for PatchOperation data structure."""
    
    def test_create_patch_operation(self):
        """Test creating patch operation."""
        patch = PatchOperation(
            operation_type="modify",
            file_path="test.py",
            new_content="new content",
            old_content="old content",
            description="Test patch",
        )
        
        assert patch.operation_type == "modify"
        assert patch.file_path == "test.py"
        assert patch.new_content == "new content"
    
    def test_patch_to_dict(self):
        """Test patch serialization."""
        patch = PatchOperation(
            operation_type="create",
            file_path="new.py",
            new_content="content",
        )
        
        patch_dict = patch.to_dict()
        assert "operation_type" in patch_dict
        assert "file_path" in patch_dict
        assert patch_dict["operation_type"] == "create"


class TestPatchExecutor:
    """Tests for PatchExecutor."""
    
    @pytest.fixture
    def test_workspace(self):
        """Create test workspace."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    def test_create_file(self, test_workspace):
        """Test creating a new file."""
        executor = PatchExecutor(test_workspace)
        
        patch = PatchOperation(
            operation_type="create",
            file_path="new_file.py",
            new_content="print('hello')",
        )
        
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is True
        assert results[0].operation_type == "create"
        
        # Verify file was created
        new_file = test_workspace / "new_file.py"
        assert new_file.exists()
        assert new_file.read_text() == "print('hello')"
    
    def test_modify_file(self, test_workspace):
        """Test modifying an existing file."""
        # Create initial file
        test_file = test_workspace / "test.py"
        test_file.write_text("def hello():\n    return 'world'\n")
        
        executor = PatchExecutor(test_workspace)
        
        patch = PatchOperation(
            operation_type="modify",
            file_path="test.py",
            old_content="def hello():\n    return 'world'\n",
            new_content="def hello():\n    return 'Hello World!'\n",
        )
        
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is True
        assert results[0].diff is not None
        
        # Verify file was modified
        new_content = test_file.read_text()
        assert "Hello World!" in new_content
    
    def test_delete_file(self, test_workspace):
        """Test deleting a file."""
        # Create file to delete
        test_file = test_workspace / "to_delete.py"
        test_file.write_text("delete me")
        
        executor = PatchExecutor(test_workspace)
        
        patch = PatchOperation(
            operation_type="delete",
            file_path="to_delete.py",
        )
        
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is True
        
        # Verify file was deleted
        assert not test_file.exists()
    
    def test_workspace_boundary_enforcement(self, test_workspace):
        """Test that workspace boundaries are enforced."""
        executor = PatchExecutor(test_workspace)
        
        # Try to escape workspace
        patch = PatchOperation(
            operation_type="create",
            file_path="../../../etc/passwd",
            new_content="malicious",
        )
        
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is False
        assert "escapes workspace boundary" in results[0].error
    
    def test_modify_nonexistent_file(self, test_workspace):
        """Test modifying a file that doesn't exist."""
        executor = PatchExecutor(test_workspace)
        
        patch = PatchOperation(
            operation_type="modify",
            file_path="nonexistent.py",
            new_content="content",
        )
        
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is False
        assert "does not exist" in results[0].error


class TestPatchGenerator:
    """Tests for PatchGenerator."""
    
    def test_generate_unified_diff(self):
        """Test unified diff generation."""
        generator = PatchGenerator("/tmp")
        
        old = "line1\nline2\nline3\n"
        new = "line1\nmodified\nline3\n"
        
        diff = generator.generate_unified_diff(old, new, "a/file.py", "b/file.py")
        
        assert "line1" in diff
        assert "modified" in diff
        assert "-line2" in diff
        assert "+modified" in diff


class TestVerificationRunner:
    """Tests for VerificationRunner."""
    
    @pytest.fixture
    def test_workspace(self):
        """Create test workspace."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    def test_run_passing_test(self, test_workspace):
        """Test running a passing test."""
        # Create passing test
        test_file = test_workspace / "test_pass.py"
        test_file.write_text("def test_pass():\n    assert True\n")
        
        runner = VerificationRunner(test_workspace, timeout_seconds=10)
        result = runner.run_tests("pytest -q", ".")
        
        assert result.command_type == "test"
        assert result.passed is True
        assert result.exit_code == 0
    
    def test_run_failing_test(self, test_workspace):
        """Test running a failing test."""
        # Create failing test
        test_file = test_workspace / "test_fail.py"
        test_file.write_text("def test_fail():\n    assert False\n")
        
        runner = VerificationRunner(test_workspace, timeout_seconds=10)
        result = runner.run_tests("pytest -q", ".")
        
        assert result.command_type == "test"
        assert result.passed is False
        assert result.exit_code != 0
    
    def test_run_lint(self, test_workspace):
        """Test running lint."""
        # Create clean file
        test_file = test_workspace / "clean.py"
        test_file.write_text("# Clean file\nx = 1\n")
        
        runner = VerificationRunner(test_workspace, timeout_seconds=10)
        result = runner.run_lint("python3 -m py_compile clean.py")
        
        # py_compile returns 0 on success
        assert result.command_type == "lint"
        assert result.passed is True
    
    def test_run_custom_command(self, test_workspace):
        """Test running custom command."""
        runner = VerificationRunner(test_workspace, timeout_seconds=10)
        result = runner.run_custom("echo 'hello'")
        
        assert result.command_type == "custom"
        assert result.passed is True
        assert "hello" in result.stdout
    
    def test_timeout(self, test_workspace):
        """Test command timeout."""
        runner = VerificationRunner(test_workspace, timeout_seconds=2)
        result = runner.run_custom("sleep 10")
        
        assert result.passed is False
        assert "timed out" in result.stderr.lower()


class TestSlice7Integration:
    """Integration tests for Slice 7."""
    
    @pytest.fixture
    def test_workspace(self):
        """Create test workspace with sample code."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Create sample module
            module_file = tmpdir / "calculator.py"
            module_file.write_text(
                "def add(a, b):\n"
                "    return a + b\n"
                "\n"
                "def divide(a, b):\n"
                "    if b == 0:\n"
                "        raise ValueError('Cannot divide by zero')\n"
                "    return a / b\n"
            )
            
            # Create test file
            test_dir = tmpdir / "tests"
            test_dir.mkdir()
            test_file = test_dir / "test_calculator.py"
            test_file.write_text(
                "from calculator import add, divide\n"
                "\n"
                "def test_add():\n"
                "    assert add(2, 3) == 5\n"
                "\n"
                "def test_divide():\n"
                "    assert divide(10, 2) == 5\n"
            )
            
            yield tmpdir
    
    def test_fix_bug_end_to_end(self, test_workspace):
        """Test complete bug fix workflow."""
        # Scenario: Create a simple script and test it
        
        # Create a simple script
        script_file = test_workspace / "script.py"
        script_file.write_text("def calculate():\n    return 42  # Wrong\n")
        
        # Create test
        test_file = test_workspace / "test_script.py"
        test_file.write_text("from script import calculate\n\ndef test_calculate():\n    assert calculate() == 42\n")
        
        executor = PatchExecutor(test_workspace)
        
        # Create fix patch
        patch = PatchOperation(
            operation_type="modify",
            file_path="script.py",
            new_content="def calculate():\n    return 42  # Fixed\n",
            description="Fix calculate function",
        )
        
        # Execute patch
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is True
        
        # Run verification
        runner = VerificationRunner(test_workspace, timeout_seconds=30)
        result = runner.run_tests("python3 -m pytest test_script.py -q", ".")
        
        # Tests should pass
        assert result.passed is True, f"Tests failed: {result.stdout}\n{result.stderr}"
    
    def test_fix_introduces_bug(self, test_workspace):
        """Test that verification catches broken fixes."""
        # Create a simple script
        script_file = test_workspace / "script2.py"
        script_file.write_text("def calculate():\n    return 42\n")
        
        # Create test
        test_file = test_workspace / "test_script2.py"
        test_file.write_text("from script2 import calculate\n\ndef test_calculate():\n    assert calculate() == 42\n")
        
        executor = PatchExecutor(test_workspace)
        
        # Create broken patch
        patch = PatchOperation(
            operation_type="modify",
            file_path="script2.py",
            new_content="def calculate():\n    return 0  # BROKEN\n",
            description="Break calculate function",
        )
        
        # Execute patch
        results = executor.execute_patches([patch])
        
        assert len(results) == 1
        assert results[0].ok is True  # Patch applied successfully
        
        # Run verification - should fail
        runner = VerificationRunner(test_workspace, timeout_seconds=30)
        result = runner.run_tests("python3 -m pytest test_script2.py -q", ".")
        
        # Tests should fail
        assert result.passed is False
        assert result.exit_code != 0

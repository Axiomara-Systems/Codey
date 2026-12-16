"""Tests for test runner module."""

import pytest
import tempfile
from pathlib import Path

from cody.test_runner import (
    SandboxTestRunner,
    TestResult,
    TestDiscovery,
    ReproductionGenerator,
    TestInfo,
    ReproductionTest,
)


class TestTestResult:
    """Tests for TestResult data structure."""
    
    def test_create_test_result(self):
        """Test creating test result."""
        result = TestResult(
            test_name="test_something",
            status="passed",
            duration=1.5,
            output="OK",
        )
        
        assert result.test_name == "test_something"
        assert result.status == "passed"
        assert result.duration == 1.5
    
    def test_test_result_to_dict(self):
        """Test test result serialization."""
        result = TestResult(
            test_name="test_x",
            status="failed",
            duration=0.5,
            output="AssertionError",
            error_message="Expected 1, got 2",
        )
        
        result_dict = result.to_dict()
        assert "test_name" in result_dict
        assert "status" in result_dict
        assert "duration" in result_dict


class TestSandboxTestRunner:
    """Tests for SandboxTestRunner."""
    
    @pytest.fixture
    def sample_workspace(self):
        """Create sample workspace for testing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Create a simple test file
            test_file = tmpdir / "test_sample.py"
            test_file.write_text('''
import pytest

def test_pass():
    assert True

def test_fail():
    assert False, "This test fails"
''')
            
            yield tmpdir
    
    def test_create_runner(self, sample_workspace):
        """Test creating test runner."""
        # Note: This test may skip if Docker is not available
        try:
            runner = SandboxTestRunner(sample_workspace)
            assert runner.workspace_path == sample_workspace
        except RuntimeError as e:
            if "Docker" in str(e):
                pytest.skip("Docker not available")
            raise
    
    def test_get_test_summary(self, sample_workspace):
        """Test test summary generation."""
        results = [
            TestResult("test_a", "passed", 1.0, "OK"),
            TestResult("test_b", "failed", 1.0, "Error", "msg"),
            TestResult("test_c", "passed", 1.0, "OK"),
        ]
        
        # Create runner without Docker check for this test
        runner = object.__new__(SandboxTestRunner)
        summary = runner.get_test_summary(results)
        
        assert summary["total_tests"] == 3
        assert summary["passed"] == 2
        assert summary["failed"] == 1


class TestTestDiscovery:
    """Tests for TestDiscovery."""
    
    @pytest.fixture
    def test_workspace(self):
        """Create workspace with tests."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Create source file
            src_file = tmpdir / "mymodule.py"
            src_file.write_text('''
def add(a, b):
    return a + b

def subtract(a, b):
    return a - b
''')
            
            # Create test directory
            test_dir = tmpdir / "tests"
            test_dir.mkdir()
            (test_dir / "__init__.py").write_text("")
            
            # Create test file
            test_file = test_dir / "test_mymodule.py"
            test_file.write_text('''
import pytest
from mymodule import add, subtract

def test_add():
    assert add(1, 2) == 3

def test_add_negative():
    assert add(-1, -1) == -2

def test_subtract():
    assert subtract(5, 3) == 2
''')
            
            yield tmpdir
    
    def test_create_discovery(self, test_workspace):
        """Test creating test discovery."""
        discovery = TestDiscovery(test_workspace)
        assert discovery.workspace_path == test_workspace
    
    def test_find_test_dirs(self, test_workspace):
        """Test finding test directories."""
        discovery = TestDiscovery(test_workspace)
        test_dirs = discovery._find_test_dirs()
        
        assert len(test_dirs) >= 1
        assert any("tests" in str(d) for d in test_dirs)
    
    def test_find_related_tests(self, test_workspace):
        """Test finding related tests."""
        discovery = TestDiscovery(test_workspace)
        
        # Find tests related to "add" function
        tests = discovery.find_related_tests("add")
        
        assert isinstance(tests, list)
        # Should find test_add and test_add_negative
        assert len(tests) >= 2
        
        # Verify test info
        test_names = [t.test_name for t in tests]
        assert "test_add" in test_names
    
    def test_find_tests_for_file(self, test_workspace):
        """Test finding tests for a file."""
        discovery = TestDiscovery(test_workspace)
        
        tests = discovery.find_tests_for_file("mymodule.py")
        
        assert isinstance(tests, list)
        # Should find tests in test_mymodule.py
        assert len(tests) >= 1
    
    def test_get_test_summary(self, test_workspace):
        """Test test summary."""
        discovery = TestDiscovery(test_workspace)
        summary = discovery.get_test_summary()
        
        assert "total_tests" in summary
        assert "test_files" in summary
        assert summary["total_tests"] >= 3


class TestTestInfo:
    """Tests for TestInfo data structure."""
    
    def test_create_test_info(self):
        """Test creating test info."""
        info = TestInfo(
            test_name="test_something",
            test_file="test_file.py",
            line_number=10,
            tests_function="my_function",
        )
        
        assert info.test_name == "test_something"
        assert info.line_number == 10
    
    def test_test_info_to_dict(self):
        """Test test info serialization."""
        info = TestInfo(
            test_name="test_x",
            test_file="test.py",
            line_number=5,
            tests_function="func",
        )
        
        info_dict = info.to_dict()
        assert "test_name" in info_dict
        assert "test_file" in info_dict
        assert "line_number" in info_dict


class TestReproductionGenerator:
    """Tests for ReproductionGenerator."""
    
    def test_create_generator(self):
        """Test creating reproduction generator."""
        generator = ReproductionGenerator()
        assert generator is not None
    
    def test_generate_reproduction_test(self):
        """Test generating reproduction test."""
        generator = ReproductionGenerator()
        
        test = generator.generate(
            bug_description="crash when saving None",
            expected_behavior="Should handle None gracefully",
            actual_behavior="Raises TypeError",
            bug_id="BUG-123",
        )
        
        assert isinstance(test, ReproductionTest)
        assert test.test_name.startswith("test_reproduction_")
        assert "crash" in test.test_name.lower()
        assert "BUG-123" in test.bug_id
        assert "def test_reproduction_" in test.test_code
    
    def test_reproduction_test_to_dict(self):
        """Test reproduction test serialization."""
        generator = ReproductionGenerator()
        test = generator.generate("test bug")
        
        test_dict = test.to_dict()
        assert "test_name" in test_dict
        assert "test_code" in test_dict
        assert "description" in test_dict
    
    def test_reproduction_test_save(self):
        """Test saving reproduction test."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            generator = ReproductionGenerator()
            test = generator.generate("test bug")
            
            test_path = tmpdir / "test_repro.py"
            saved_path = test.save(test_path)
            
            assert saved_path.exists()
            assert "def test_reproduction_" in saved_path.read_text()
    
    def test_generate_test_name(self):
        """Test test name generation."""
        generator = ReproductionGenerator()
        
        name = generator._generate_test_name("crash in offline mode")
        
        assert name.startswith("test_reproduction_")
        assert "crash" in name
        assert "offline" in name
        assert " " not in name  # Should be snake_case
    
    def test_generate_from_trace(self):
        """Test generating test from trace information."""
        generator = ReproductionGenerator()
        
        trace_info = {
            "entry_point": "main",
            "call_chain": ["main", "process", "validate", "save"],
            "error_location": "save.py:42",
        }
        
        test = generator.generate_from_trace(
            bug_description="ValueError in save",
            trace_info=trace_info,
            bug_id="BUG-456",
        )
        
        assert isinstance(test, ReproductionTest)
        assert "main" in test.test_code
        assert "save.py:42" in test.test_code
    
    def test_generate_integration_test(self):
        """Test generating integration test."""
        generator = ReproductionGenerator()
        
        inputs = [{"a": 1, "b": 2}, {"a": 0, "b": 0}]
        expected_outputs = [3, 0]
        
        test = generator.generate_integration_test(
            feature_description="add function",
            inputs=inputs,
            expected_outputs=expected_outputs,
        )
        
        assert isinstance(test, ReproductionTest)
        assert "test_integration" in test.test_name
        assert "add" in test.test_name
        assert "Test case 1" in test.test_code
        assert "Test case 2" in test.test_code

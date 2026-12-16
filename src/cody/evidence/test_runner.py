"""Test evidence collector for running related tests."""

from dataclasses import dataclass, field
from pathlib import Path
import subprocess
import sys
from typing import Optional


@dataclass(frozen=True)
class TestEvidence:
    """Evidence from test execution."""
    test_name: str
    test_file: str
    status: str  # "passed", "failed", "error", "skipped"
    duration: float
    output: str
    relevance_score: float
    error_message: str = ""
    
    def to_dict(self) -> dict:
        return {
            "test_name": self.test_name,
            "test_file": self.test_file,
            "status": self.status,
            "duration": self.duration,
            "output": self.output[:500] if self.output else "",
            "relevance_score": self.relevance_score,
            "error_message": self.error_message[:500] if self.error_message else "",
        }


class TestEvidenceCollector:
    """Collects evidence from test execution.
    
    Usage:
        collector = TestEvidenceCollector("/path/to/codebase")
        results = collector.run_related_tests("offline_handler.py")
    """
    
    def __init__(self, workspace_path: str | Path | None = None):
        if workspace_path:
            self.workspace_path = Path(workspace_path).resolve()
        else:
            self.workspace_path = Path.cwd()
        self.test_dirs = self._find_test_dirs()
    
    def _find_test_dirs(self) -> list[Path]:
        """Find test directories in the workspace.
        
        Returns:
            List of test directory paths
        """
        test_dirs = []
        
        # Common test directory patterns
        patterns = ["tests", "test", "*_tests", "*_test"]
        
        for pattern in patterns:
            for dir_path in self.workspace_path.glob(f"**/{pattern}"):
                if dir_path.is_dir() and (dir_path / "__init__.py").exists():
                    test_dirs.append(dir_path)
        
        # Also check for tests alongside source
        if (self.workspace_path / "tests").exists():
            test_dirs.append(self.workspace_path / "tests")
        
        return list(set(test_dirs))
    
    def run_related_tests(
        self,
        target_file: str,
        test_pattern: str = "test_*.py",
    ) -> list[TestEvidence]:
        """Run tests related to a target file.
        
        Args:
            target_file: File to find related tests for
            test_pattern: Pattern for test files
            
        Returns:
            List of TestEvidence objects
        """
        evidence = []
        
        # Find test files that might be related
        test_files = self._find_related_test_files(target_file, test_pattern)
        
        for test_file in test_files:
            # Run the test file
            results = self._run_test_file(test_file)
            evidence.extend(results)
        
        return evidence
    
    def _find_related_test_files(
        self,
        target_file: str,
        test_pattern: str,
    ) -> list[Path]:
        """Find test files related to a target file.
        
        Args:
            target_file: Target file
            test_pattern: Test file pattern
            
        Returns:
            List of test file paths
        """
        test_files = []
        
        # Extract base name without extension
        import os
        base_name = os.path.splitext(os.path.basename(target_file))[0]
        
        # Look for test files with similar names
        patterns = [
            f"test_{base_name}.py",
            f"{base_name}_test.py",
            f"test_{base_name}*.py",
        ]
        
        for test_dir in self.test_dirs:
            for pattern in patterns:
                for test_file in test_dir.glob(f"**/{pattern}"):
                    if test_file.exists():
                        test_files.append(test_file)
        
        # Also look for any test file that imports the target
        if not test_files:
            for test_dir in self.test_dirs:
                for test_file in test_dir.glob(f"**/{test_pattern}"):
                    if self._file_imports_target(test_file, target_file):
                        test_files.append(test_file)
        
        return test_files[:20]  # Limit
    
    def _file_imports_target(self, test_file: Path, target_file: str) -> bool:
        """Check if a test file imports the target.
        
        Args:
            test_file: Test file
            target_file: Target file
            
        Returns:
            True if test imports target
        """
        try:
            content = test_file.read_text(encoding="utf-8")
            
            # Extract target module name
            import os
            target_name = os.path.splitext(os.path.basename(target_file))[0]
            
            # Check for import statements
            if f"import {target_name}" in content or f"from {target_name}" in content:
                return True
        
        except Exception:
            pass
        
        return False
    
    def _run_test_file(self, test_file: Path) -> list[TestEvidence]:
        """Run a test file and collect results.
        
        Args:
            test_file: Test file to run
            
        Returns:
            List of TestEvidence objects
        """
        evidence = []
        
        try:
            # Run pytest on the test file
            result = subprocess.run(
                [sys.executable, "-m", "pytest", str(test_file), "-v", "--tb=short"],
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=120,
            )
            
            # Parse output
            lines = result.stdout.split("\n")
            
            for line in lines:
                if "PASSED" in line or "FAILED" in line or "ERROR" in line or "SKIPPED" in line:
                    # Parse test result
                    parts = line.split()
                    if len(parts) >= 3:
                        test_name = parts[0]
                        status = "passed"
                        
                        if "FAILED" in line:
                            status = "failed"
                        elif "ERROR" in line:
                            status = "error"
                        elif "SKIPPED" in line:
                            status = "skipped"
                        
                        ev = TestEvidence(
                            test_name=test_name,
                            test_file=str(test_file),
                            status=status,
                            duration=0.0,  # Would need --duration flag
                            output=line,
                            relevance_score=0.7 if status == "failed" else 0.5,
                        )
                        evidence.append(ev)
        
        except subprocess.TimeoutExpired:
            ev = TestEvidence(
                test_name="timeout",
                test_file=str(test_file),
                status="error",
                duration=120.0,
                output="Test timed out after 120 seconds",
                relevance_score=0.3,
                error_message="Timeout",
            )
            evidence.append(ev)
        
        except Exception as e:
            ev = TestEvidence(
                test_name="error",
                test_file=str(test_file),
                status="error",
                duration=0.0,
                output=str(e),
                relevance_score=0.3,
                error_message=str(e),
            )
            evidence.append(ev)
        
        return evidence
    
    def run_all_tests(self) -> list[TestEvidence]:
        """Run all tests in the workspace.
        
        Returns:
            List of TestEvidence objects
        """
        evidence = []
        
        for test_dir in self.test_dirs:
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "pytest", str(test_dir), "-v", "--tb=short"],
                    cwd=self.workspace_path,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                
                # Parse output
                lines = result.stdout.split("\n")
                
                for line in lines:
                    if "PASSED" in line or "FAILED" in line or "ERROR" in line:
                        parts = line.split()
                        if len(parts) >= 2:
                            test_name = parts[0]
                            status = "passed"
                            
                            if "FAILED" in line:
                                status = "failed"
                            elif "ERROR" in line:
                                status = "error"
                            
                            ev = TestEvidence(
                                test_name=test_name,
                                test_file=str(test_dir),
                                status=status,
                                duration=0.0,
                                output=line,
                                relevance_score=0.5,
                            )
                            evidence.append(ev)
            
            except Exception:
                pass
        
        return evidence
    
    def get_test_summary(self, evidence_list: list[TestEvidence]) -> dict:
        """Get summary of test evidence.
        
        Args:
            evidence_list: List of test evidence
            
        Returns:
            Summary dictionary
        """
        by_status = {}
        for ev in evidence_list:
            if ev.status not in by_status:
                by_status[ev.status] = []
            by_status[ev.status].append(ev)
        
        return {
            "total_tests": len(evidence_list),
            "by_status": {k: len(v) for k, v in by_status.items()},
            "passed": len(by_status.get("passed", [])),
            "failed": len(by_status.get("failed", [])),
            "errors": len(by_status.get("error", [])),
            "top_failures": [e.to_dict() for e in by_status.get("failed", [])[:5]],
        }
    
    def create_reproduction_test(
        self,
        bug_description: str,
        expected_behavior: str,
        actual_behavior: str,
    ) -> str:
        """Create a minimal reproduction test.
        
        Args:
            bug_description: Description of the bug
            expected_behavior: Expected behavior
            actual_behavior: Actual behavior
            
        Returns:
            Test code string
        """
        test_code = f'''
"""Reproduction test for bug.

Bug: {bug_description}
Expected: {expected_behavior}
Actual: {actual_behavior}
"""

import pytest


def test_reproduction():
    """Reproduce the bug."""
    # TODO: Fill in reproduction steps
    # 1. Set up the scenario
    # 2. Trigger the bug
    # 3. Assert expected behavior
    
    # Example:
    # result = some_function()
    # assert result == expected_value, f"Expected {{expected_value}}, got {{result}}"
    
    pytest.skip("Reproduction test not yet implemented")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
'''
        return test_code

"""Test discovery for finding related tests."""

from dataclasses import dataclass
from pathlib import Path
import ast
import re
from typing import Optional


@dataclass
class TestInfo:
    """Information about a test."""
    test_name: str
    test_file: str
    line_number: int
    tests_function: str  # Function being tested
    description: str = ""
    
    def to_dict(self) -> dict:
        return {
            "test_name": self.test_name,
            "test_file": self.test_file,
            "line_number": self.line_number,
            "tests_function": self.tests_function,
            "description": self.description,
        }


class TestDiscovery:
    """Discovers tests related to specific code.
    
    Usage:
        discovery = TestDiscovery("/path/to/workspace")
        tests = discovery.find_related_tests("my_function")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.test_dirs = self._find_test_dirs()
    
    def _find_test_dirs(self) -> list[Path]:
        """Find test directories in workspace."""
        test_dirs = []
        
        patterns = ["tests", "test", "*_tests"]
        
        for pattern in patterns:
            for dir_path in self.workspace_path.glob(f"**/{pattern}"):
                if dir_path.is_dir():
                    test_dirs.append(dir_path)
        
        return list(set(test_dirs))
    
    def find_related_tests(
        self,
        target: str,
        max_results: int = 50,
    ) -> list[TestInfo]:
        """Find tests related to a target (function, class, file).
        
        Args:
            target: Target to find tests for
            max_results: Maximum results to return
            
        Returns:
            List of TestInfo objects
        """
        tests = []
        
        # Search in test directories
        for test_dir in self.test_dirs:
            for test_file in test_dir.glob("**/test_*.py"):
                found = self._find_tests_in_file(test_file, target)
                tests.extend(found)
                
                if len(tests) >= max_results:
                    return tests
        
        # Also search for *_test.py pattern
        for test_dir in self.test_dirs:
            for test_file in test_dir.glob("**/*_test.py"):
                found = self._find_tests_in_file(test_file, target)
                tests.extend(found)
                
                if len(tests) >= max_results:
                    return tests
        
        return tests
    
    def _find_tests_in_file(
        self,
        test_file: Path,
        target: str,
    ) -> list[TestInfo]:
        """Find tests in a file that relate to target."""
        tests = []
        
        try:
            source = test_file.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except Exception:
            return tests
        
        # Extract target name variations
        target_names = self._get_target_variations(target)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("test_"):
                    # Check if this test relates to target
                    if self._test_relates_to_target(node, source, target_names):
                        rel_path = str(test_file.relative_to(self.workspace_path))
                        
                        test_info = TestInfo(
                            test_name=node.name,
                            test_file=rel_path,
                            line_number=node.lineno,
                            tests_function=target,
                        )
                        tests.append(test_info)
        
        return tests
    
    def _get_target_variations(self, target: str) -> list[str]:
        """Get variations of target name for matching."""
        variations = [target]
        
        # Add snake_case variation
        snake = re.sub(r'(?<!^)(?=[A-Z])', '_', target).lower()
        if snake != target:
            variations.append(snake)
        
        # Add CamelCase variation
        camel = ''.join(word.capitalize() for word in target.split('_'))
        if camel != target:
            variations.append(camel)
        
        return variations
    
    def _test_relates_to_target(
        self,
        test_node: ast.FunctionDef,
        source: str,
        target_names: list[str],
    ) -> bool:
        """Check if a test relates to target."""
        # Check test name
        for name in target_names:
            if name in test_node.name.lower():
                return True
        
        # Check function body for target references
        for node in ast.walk(test_node):
            if isinstance(node, ast.Name):
                if node.id in target_names:
                    return True
            elif isinstance(node, ast.Attribute):
                if node.attr in target_names:
                    return True
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    if node.func.id in target_names:
                        return True
        
        # Check source for string references
        test_source = source[test_node.body[0].lineno-1:test_node.end_lineno]
        for name in target_names:
            if name in test_source:
                return True
        
        return False
    
    def find_tests_for_file(self, file_path: str) -> list[TestInfo]:
        """Find tests for a specific file.
        
        Args:
            file_path: Path to source file
            
        Returns:
            List of TestInfo objects
        """
        # Extract base name
        base_name = Path(file_path).stem
        
        # Look for test file with similar name
        test_patterns = [
            f"test_{base_name}.py",
            f"{base_name}_test.py",
        ]
        
        tests = []
        
        for test_dir in self.test_dirs:
            for pattern in test_patterns:
                for test_file in test_dir.glob(f"**/{pattern}"):
                    if test_file.exists():
                        # Get all tests from this file
                        file_tests = self._get_all_tests_from_file(test_file)
                        tests.extend(file_tests)
        
        return tests
    
    def _get_all_tests_from_file(self, test_file: Path) -> list[TestInfo]:
        """Get all tests from a test file."""
        tests = []
        
        try:
            source = test_file.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except Exception:
            return tests
        
        rel_path = str(test_file.relative_to(self.workspace_path))
        
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("test_"):
                    test_info = TestInfo(
                        test_name=node.name,
                        test_file=rel_path,
                        line_number=node.lineno,
                        tests_function="",
                    )
                    tests.append(test_info)
        
        return tests
    
    def get_test_summary(self) -> dict:
        """Get summary of all tests in workspace.
        
        Returns:
            Summary dictionary
        """
        all_tests = []
        
        for test_dir in self.test_dirs:
            for test_file in test_dir.glob("**/test_*.py"):
                tests = self._get_all_tests_from_file(test_file)
                all_tests.extend(tests)
        
        return {
            "total_tests": len(all_tests),
            "test_files": len(set(t.test_file for t in all_tests)),
            "test_dirs": [str(d) for d in self.test_dirs],
            "sample_tests": [t.to_dict() for t in all_tests[:10]],
        }

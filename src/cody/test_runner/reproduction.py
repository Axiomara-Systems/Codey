"""Reproduction test generator for bugs."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ReproductionTest:
    """A generated reproduction test."""
    test_name: str
    test_code: str
    description: str
    bug_id: str = ""
    expected_behavior: str = ""
    actual_behavior: str = ""
    
    def to_dict(self) -> dict:
        return {
            "test_name": self.test_name,
            "test_code": self.test_code,
            "description": self.description,
            "bug_id": self.bug_id,
            "expected_behavior": self.expected_behavior,
            "actual_behavior": self.actual_behavior,
        }
    
    def save(self, path: str | Path) -> Path:
        """Save test to file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.test_code)
        return path


class ReproductionGenerator:
    """Generates reproduction tests for bugs.
    
    Usage:
        generator = ReproductionGenerator()
        test = generator.generate("crash when saving None")
    """
    
    def generate(
        self,
        bug_description: str,
        expected_behavior: str = "",
        actual_behavior: str = "",
        bug_id: str = "",
    ) -> ReproductionTest:
        """Generate a reproduction test for a bug.
        
        Args:
            bug_description: Description of the bug
            expected_behavior: Expected behavior
            actual_behavior: Actual behavior
            bug_id: Bug identifier
            
        Returns:
            ReproductionTest object
        """
        test_name = self._generate_test_name(bug_description)
        
        test_code = self._generate_test_code(
            test_name,
            bug_description,
            expected_behavior,
            actual_behavior,
        )
        
        return ReproductionTest(
            test_name=test_name,
            test_code=test_code,
            description=bug_description,
            bug_id=bug_id,
            expected_behavior=expected_behavior,
            actual_behavior=actual_behavior,
        )
    
    def _generate_test_name(self, bug_description: str) -> str:
        """Generate test name from bug description."""
        # Convert description to snake_case
        name = bug_description.lower()
        name = name.replace(" ", "_")
        name = name.replace("-", "_")
        name = name.replace(".", "")
        name = name.replace(",", "")
        name = name.replace("!", "")
        
        # Keep only alphanumeric and underscores
        name = "".join(c for c in name if c.isalnum() or c == "_")
        
        # Limit length
        name = name[:50]
        
        return f"test_reproduction_{name}"
    
    def _generate_test_code(
        self,
        test_name: str,
        bug_description: str,
        expected_behavior: str,
        actual_behavior: str,
    ) -> str:
        """Generate test code."""
        return f'''"""Reproduction test for bug.

Bug: {bug_description}
Expected: {expected_behavior or "Not specified"}
Actual: {actual_behavior or "Not specified"}
"""

import pytest


def {test_name}():
    """Reproduce the bug.
    
    TODO: Fill in reproduction steps:
    1. Set up the scenario that triggers the bug
    2. Execute the code that causes the bug
    3. Assert the expected behavior
    
    Example:
        # Setup
        obj = MyClass()
        
        # Execute
        result = obj.method_that_crashes()
        
        # Assert
        assert result == expected_value
    """
    # TODO: Implement reproduction steps
    # This test should FAIL before the fix and PASS after
    
    # Placeholder - replace with actual reproduction
    pytest.skip("Reproduction test not yet implemented")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
'''
    
    def generate_from_trace(
        self,
        bug_description: str,
        trace_info: dict,
        bug_id: str = "",
    ) -> ReproductionTest:
        """Generate reproduction test from trace information.
        
        Args:
            bug_description: Bug description
            trace_info: Information from code trace
            bug_id: Bug identifier
            
        Returns:
            ReproductionTest object
        """
        test_name = self._generate_test_name(bug_description)
        
        # Build test code with trace information
        test_code = self._build_test_from_trace(
            test_name,
            bug_description,
            trace_info,
        )
        
        return ReproductionTest(
            test_name=test_name,
            test_code=test_code,
            description=bug_description,
            bug_id=bug_id,
        )
    
    def _build_test_from_trace(
        self,
        test_name: str,
        bug_description: str,
        trace_info: dict,
    ) -> str:
        """Build test code from trace information."""
        # Extract relevant information from trace
        entry_point = trace_info.get("entry_point", "unknown")
        call_chain = trace_info.get("call_chain", [])
        error_location = trace_info.get("error_location", "unknown")
        
        # Build docstring
        doc_lines = [
            '"""Reproduction test generated from trace.',
            "",
            f"Bug: {bug_description}",
            f"Entry point: {entry_point}",
            f"Call chain: {' -> '.join(call_chain[:5])}",
            f"Error location: {error_location}",
            '"""',
        ]
        
        docstring = "\n".join(doc_lines)
        
        # Build test function
        test_code = f'''{docstring}

import pytest


def {test_name}():
    """Reproduce the bug using trace information."""
    
    # TODO: Set up the scenario
    # Entry point: {entry_point}
    # Call chain: {' -> '.join(call_chain[:5])}
    
    # TODO: Execute code that triggers bug
    # Error occurs at: {error_location}
    
    # TODO: Assert expected behavior
    # assert result == expected_value
    
    pytest.skip("Reproduction test not yet implemented")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
'''
        
        return test_code
    
    def generate_integration_test(
        self,
        feature_description: str,
        inputs: list[dict],
        expected_outputs: list[dict],
    ) -> ReproductionTest:
        """Generate integration test with multiple inputs/outputs.
        
        Args:
            feature_description: Description of feature
            inputs: List of input dictionaries
            expected_outputs: List of expected output dictionaries
            
        Returns:
            ReproductionTest object
        """
        test_name = f"test_integration_{feature_description[:30].lower().replace(' ', '_')}"
        
        # Build test code
        test_code = self._build_integration_test(
            test_name,
            feature_description,
            inputs,
            expected_outputs,
        )
        
        return ReproductionTest(
            test_name=test_name,
            test_code=test_code,
            description=feature_description,
        )
    
    def _build_integration_test(
        self,
        test_name: str,
        feature_description: str,
        inputs: list[dict],
        expected_outputs: list[dict],
    ) -> str:
        """Build integration test code."""
        # Generate test cases
        test_cases = []
        for i, (inp, exp) in enumerate(zip(inputs, expected_outputs)):
            test_cases.append(f"""
    # Test case {i + 1}
    input_data = {repr(inp)}
    expected = {repr(exp)}
    # result = function_under_test(input_data)
    # assert result == expected""")
        
        test_cases_str = "\n".join(test_cases)
        
        return f'''"""Integration test for feature.

Feature: {feature_description}
"""

import pytest


def {test_name}():
    """Test feature with multiple inputs."""
    {test_cases_str}
    
    # TODO: Implement actual test
    pytest.skip("Integration test not yet implemented")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
'''

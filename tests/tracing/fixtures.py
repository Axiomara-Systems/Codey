"""Test fixtures for tracing tests."""

# Sample Python code for testing symbol resolution
SAMPLE_CODE = '''
"""Sample module for testing."""

from os import path
import sys

GLOBAL_VAR = 42

def helper_function(x):
    """A helper function."""
    return x * 2

class SampleClass:
    """A sample class."""
    
    def __init__(self, value):
        self.value = value
    
    def method(self):
        """A method."""
        return self.value
    
    def calls_helper(self):
        """Calls helper function."""
        return helper_function(self.value)

def main_function():
    """Main function that calls other functions."""
    obj = SampleClass(10)
    result = obj.method()
    helper = helper_function(result)
    return helper

def another_function():
    """Another function."""
    return main_function()

# Entry point
if __name__ == "__main__":
    main_function()
'''

# Sample code with multiple files
FILE_A = '''
"""File A."""

def func_a():
    """Function A."""
    return func_b()

def func_b():
    """Function B."""
    return 42
'''

FILE_B = '''
"""File B."""

from file_a import func_a

def func_c():
    """Function C calls func_a."""
    return func_a()

def func_d():
    """Function D."""
    x = 10
    y = 20
    return x + y
'''

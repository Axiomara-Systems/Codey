"""Tests for data flow tracer."""

import pytest
import tempfile
from pathlib import Path

from cody.tracing.data_flow import DataFlowTracer, DataFlow, Assignment, Usage
from cody.tracing.symbol_resolver import Location


@pytest.fixture
def simple_workspace():
    """Create simple workspace for data flow testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Create sample file with variable assignments and usages
        sample_file = tmpdir / "flow.py"
        sample_file.write_text('''
"""Sample module with data flow."""

def process_data(value):
    """Process data and return result."""
    result = value * 2
    temp = result + 10
    return temp

def caller():
    """Caller function."""
    x = 42
    y = process_data(x)
    return y

def multi_assign():
    """Multiple assignments."""
    counter = 0
    counter = counter + 1
    counter = counter * 2
    return counter
''')
        
        yield tmpdir


class TestDataFlow:
    """Tests for DataFlow data structure."""
    
    def test_create_empty_flow(self):
        """Test creating empty data flow."""
        flow = DataFlow(variable="x")
        assert flow.variable == "x"
        assert len(flow.assignments) == 0
        assert len(flow.usages) == 0
        assert len(flow.path) == 0
    
    def test_flow_to_dict(self):
        """Test flow serialization."""
        flow = DataFlow(variable="x")
        flow.assignments.append(Assignment(
            variable="x",
            value="10",
            location=Location("test.py", 1, 0, 1, 5),
            scope="main",
        ))
        
        flow_dict = flow.to_dict()
        assert "variable" in flow_dict
        assert "assignments" in flow_dict
        assert "usages" in flow_dict
        assert len(flow_dict["assignments"]) == 1


class TestDataFlowTracer:
    """Tests for DataFlowTracer."""
    
    def test_trace_variable_finds_assignments(self, simple_workspace):
        """Test tracing finds variable assignments."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("result", "flow.py", 5)
        
        assert flow.variable == "result"
        assert len(flow.assignments) >= 1
    
    def test_trace_variable_finds_usages(self, simple_workspace):
        """Test tracing finds variable usages."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("result", "flow.py", 5)
        
        # Should find usages of result
        assert len(flow.usages) >= 1
    
    def test_trace_variable_tracks_scope(self, simple_workspace):
        """Test tracing tracks variable scope."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("result", "flow.py", 5)
        
        # Should have scope information
        if flow.assignments:
            assert flow.assignments[0].scope == "process_data"
    
    def test_trace_nonexistent_variable(self, simple_workspace):
        """Test tracing nonexistent variable."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("nonexistent_var_xyz", "flow.py", 1)
        
        assert flow.variable == "nonexistent_var_xyz"
        assert len(flow.assignments) == 0
        assert len(flow.usages) == 0
    
    def test_trace_with_max_depth(self, simple_workspace):
        """Test tracing respects max depth."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("x", "flow.py", 10, max_depth=1)
        
        # Should not crash and should return some result
        assert isinstance(flow, DataFlow)
    
    def test_get_flow_summary(self, simple_workspace):
        """Test flow summary generation."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("result", "flow.py", 5)
        summary = tracer.get_flow_summary(flow)
        
        assert "variable" in summary
        assert "assignment_count" in summary
        assert "usage_count" in summary


class TestDataFlowTracerMultiFile:
    """Tests for multi-file data flow tracing."""
    
    @pytest.fixture
    def multi_file_workspace(self):
        """Create workspace with multiple files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # File A
            file_a = tmpdir / "file_a.py"
            file_a.write_text('''
"""File A."""
def process(x):
    result = x * 2
    return result
''')
            
            # File B
            file_b = tmpdir / "file_b.py"
            file_b.write_text('''
"""File B."""
from file_a import process

def caller():
    value = 10
    output = process(value)
    return output
''')
            
            yield tmpdir
    
    def test_trace_across_function_calls(self, multi_file_workspace):
        """Test tracing through function calls."""
        tracer = DataFlowTracer(multi_file_workspace)
        
        flow = tracer.trace_variable("value", "file_b.py", 5)
        
        # Should find at least the assignment
        assert len(flow.assignments) >= 1


class TestAssignment:
    """Tests for Assignment data structure."""
    
    def test_create_assignment(self):
        """Test creating assignment."""
        assign = Assignment(
            variable="x",
            value="10",
            location=Location("test.py", 1, 0, 1, 5),
            scope="main",
        )
        
        assert assign.variable == "x"
        assert assign.value == "10"
        assert assign.scope == "main"
    
    def test_assignment_to_dict(self):
        """Test assignment serialization."""
        assign = Assignment(
            variable="x",
            value="10",
            location=Location("test.py", 1, 0, 1, 5),
        )
        
        assign_dict = assign.to_dict()
        assert "variable" in assign_dict
        assert "value" in assign_dict
        assert "location" in assign_dict


class TestUsage:
    """Tests for Usage data structure."""
    
    def test_create_usage(self):
        """Test creating usage."""
        usage = Usage(
            variable="x",
            context="read",
            location=Location("test.py", 2, 0, 2, 5),
            scope="main",
        )
        
        assert usage.variable == "x"
        assert usage.context == "read"
        assert usage.scope == "main"
    
    def test_usage_to_dict(self):
        """Test usage serialization."""
        usage = Usage(
            variable="x",
            context="read",
            location=Location("test.py", 2, 0, 2, 5),
        )
        
        usage_dict = usage.to_dict()
        assert "variable" in usage_dict
        assert "context" in usage_dict
        assert "location" in usage_dict


class TestDataFlowTracerEdgeCases:
    """Tests for edge cases in data flow tracing."""
    
    def test_empty_workspace(self):
        """Test tracing in empty workspace."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tracer = DataFlowTracer(tmpdir)
            flow = tracer.trace_variable("x", "nonexistent.py", 1)
            
            assert isinstance(flow, DataFlow)
            assert len(flow.assignments) == 0
    
    def test_invalid_file_path(self, simple_workspace):
        """Test tracing with invalid file path."""
        tracer = DataFlowTracer(simple_workspace)
        
        flow = tracer.trace_variable("x", "nonexistent_file.py", 1)
        
        assert isinstance(flow, DataFlow)
        assert len(flow.assignments) == 0
    
    def test_unicode_in_code(self, simple_workspace):
        """Test tracing with unicode in code."""
        tracer = DataFlowTracer(simple_workspace)
        
        # Create file with unicode
        unicode_file = simple_workspace / "unicode.py"
        unicode_file.write_text('''
def función():
    valor = 42
    return valor
''')
        
        # Should not crash
        flow = tracer.trace_variable("valor", "unicode.py", 3)
        assert isinstance(flow, DataFlow)
    
    def test_complex_expressions(self, simple_workspace):
        """Test tracing with complex expressions."""
        tracer = DataFlowTracer(simple_workspace)
        
        # Create file with complex expressions
        complex_file = simple_workspace / "complex.py"
        complex_file.write_text('''
def complex():
    x = 10
    y = x + 20 * 3
    z = y if x > 5 else 0
    return z
''')
        
        flow = tracer.trace_variable("x", "complex.py", 3)
        assert isinstance(flow, DataFlow)

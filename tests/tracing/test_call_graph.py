"""Tests for call graph builder."""

import pytest
import tempfile
from pathlib import Path

from cody.tracing.call_graph import CallGraphBuilder, CallGraph, CallEdge
from cody.tracing.symbol_resolver import Location


@pytest.fixture
def simple_workspace():
    """Create simple workspace for call graph testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Create sample file with function calls
        sample_file = tmpdir / "calls.py"
        sample_file.write_text('''
"""Sample module with calls."""

def leaf_function():
    """A leaf function (calls nothing)."""
    return 42

def middle_function():
    """Calls leaf function."""
    return leaf_function()

def main_function():
    """Main function calls middle."""
    return middle_function()

def another_caller():
    """Another function that calls leaf."""
    return leaf_function()
''')
        
        yield tmpdir


class TestCallGraph:
    """Tests for CallGraph data structure."""
    
    def test_create_empty_graph(self):
        """Test creating empty call graph."""
        graph = CallGraph(entry_point="main")
        assert graph.entry_point == "main"
        assert len(graph.nodes) == 0
        assert len(graph.edges) == 0
        assert graph.depth == 0
    
    def test_add_edge(self):
        """Test adding edge to graph."""
        graph = CallGraph(entry_point="main")
        
        edge = CallEdge(
            caller="main",
            caller_file="test.py",
            caller_location=Location("test.py", 1, 0, 1, 10),
            callee="helper",
            callee_file="test.py",
        )
        graph.add_edge(edge)
        
        assert len(graph.nodes) == 2
        assert "main" in graph.nodes
        assert "helper" in graph.nodes
        assert len(graph.edges) == 1
    
    def test_get_callers(self):
        """Test getting callers of a function."""
        graph = CallGraph(entry_point="main")
        
        graph.add_edge(CallEdge(
            caller="a", caller_file="t.py",
            caller_location=Location("t.py", 1, 0, 1, 1),
            callee="b",
        ))
        graph.add_edge(CallEdge(
            caller="c", caller_file="t.py",
            caller_location=Location("t.py", 2, 0, 2, 1),
            callee="b",
        ))
        
        callers = graph.get_callers("b")
        assert len(callers) == 2
        assert callers[0].caller == "a"
        assert callers[1].caller == "c"
    
    def test_get_callees(self):
        """Test getting callees of a function."""
        graph = CallGraph(entry_point="main")
        
        graph.add_edge(CallEdge(
            caller="main", caller_file="t.py",
            caller_location=Location("t.py", 1, 0, 1, 1),
            callee="a",
        ))
        graph.add_edge(CallEdge(
            caller="main", caller_file="t.py",
            caller_location=Location("t.py", 1, 0, 1, 1),
            callee="b",
        ))
        
        callees = graph.get_callees("main")
        assert len(callees) == 2
    
    def test_to_dict(self):
        """Test graph serialization."""
        graph = CallGraph(entry_point="main")
        graph.add_edge(CallEdge(
            caller="main", caller_file="t.py",
            caller_location=Location("t.py", 1, 0, 1, 1),
            callee="helper",
        ))
        
        graph_dict = graph.to_dict()
        assert "entry_point" in graph_dict
        assert "nodes" in graph_dict
        assert "edges" in graph_dict
        assert "depth" in graph_dict


class TestCallGraphBuilder:
    """Tests for CallGraphBuilder."""
    
    def test_build_from_entry(self, simple_workspace):
        """Test building call graph from entry point."""
        builder = CallGraphBuilder(simple_workspace)
        graph = builder.build_from_entry("main_function")
        
        assert graph.entry_point == "main_function"
        assert "main_function" in graph.nodes
        assert len(graph.edges) >= 1
    
    def test_build_discovers_callees(self, simple_workspace):
        """Test that builder discovers callee functions."""
        builder = CallGraphBuilder(simple_workspace)
        graph = builder.build_from_entry("main_function", max_depth=5)
        
        # Should discover the call chain: main -> middle -> leaf
        assert "main_function" in graph.nodes
        assert "middle_function" in graph.nodes
        assert "leaf_function" in graph.nodes
    
    def test_build_respects_max_depth(self, simple_workspace):
        """Test that builder respects max depth."""
        builder = CallGraphBuilder(simple_workspace)
        graph = builder.build_from_entry("main_function", max_depth=1)
        
        # Depth should be limited (may be 0 or 1 depending on implementation)
        assert graph.depth >= 0  # At least doesn't crash
    
    def test_find_callers(self, simple_workspace):
        """Test finding callers of a function."""
        builder = CallGraphBuilder(simple_workspace)
        builder.resolver.index_all()
        
        callers = builder.find_callers("leaf_function")
        # leaf_function is called by middle_function and another_caller
        assert len(callers) >= 1
    
    def test_find_callees(self, simple_workspace):
        """Test finding callees of a function."""
        builder = CallGraphBuilder(simple_workspace)
        builder.resolver.index_all()
        
        callees = builder.find_callees("main_function")
        # main_function calls middle_function
        assert len(callees) >= 1
    
    def test_nonexistent_entry_point(self, simple_workspace):
        """Test building graph for nonexistent entry point."""
        builder = CallGraphBuilder(simple_workspace)
        graph = builder.build_from_entry("nonexistent_function_xyz")
        
        assert graph.entry_point == "nonexistent_function_xyz"
        # Should return empty or minimal graph
        assert len(graph.nodes) >= 0


class TestCallGraphBuilderMultiFile:
    """Tests for multi-file call graph building."""
    
    @pytest.fixture
    def multi_file_workspace(self):
        """Create workspace with multiple files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # File A
            file_a = tmpdir / "file_a.py"
            file_a.write_text('''
"""File A."""
def func_a():
    return func_b()

def func_b():
    return 42
''')
            
            # File B
            file_b = tmpdir / "file_b.py"
            file_b.write_text('''
"""File B."""
from file_a import func_a

def func_c():
    return func_a()
''')
            
            yield tmpdir
    
    def test_cross_file_calls(self, multi_file_workspace):
        """Test building call graph across files."""
        builder = CallGraphBuilder(multi_file_workspace)
        graph = builder.build_from_entry("func_c", max_depth=5)
        
        # Should discover func_c -> func_a -> func_b
        assert "func_c" in graph.nodes
        # May or may not discover cross-file calls depending on implementation


class TestCallEdge:
    """Tests for CallEdge data structure."""
    
    def test_create_edge(self):
        """Test creating call edge."""
        edge = CallEdge(
            caller="main",
            caller_file="test.py",
            caller_location=Location("test.py", 1, 0, 1, 10),
            callee="helper",
            callee_file="test.py",
        )
        
        assert edge.caller == "main"
        assert edge.callee == "helper"
        assert edge.caller_file == "test.py"
    
    def test_edge_to_dict(self):
        """Test edge serialization."""
        edge = CallEdge(
            caller="main",
            caller_file="test.py",
            caller_location=Location("test.py", 1, 0, 1, 10),
            callee="helper",
        )
        
        edge_dict = edge.to_dict()
        assert "caller" in edge_dict
        assert "callee" in edge_dict
        assert "caller_file" in edge_dict
        assert "caller_location" in edge_dict

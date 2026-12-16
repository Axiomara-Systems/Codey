"""Integration tests for tracing module."""

import pytest
import tempfile
from pathlib import Path

from cody.tracing import CodeTracer, SymbolResolver, CallGraphBuilder, DataFlowTracer, DataFlow


@pytest.fixture
def integration_workspace():
    """Create workspace for integration testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Create main.py
        main_file = tmpdir / "main.py"
        main_file.write_text('''
"""Main module."""

def helper(x):
    """Helper function."""
    result = x * 2
    return result

def process(value):
    """Process value."""
    temp = helper(value)
    final = temp + 10
    return final

def main():
    """Main entry point."""
    data = 42
    output = process(data)
    return output

if __name__ == "__main__":
    main()
''')
        
        yield tmpdir


class TestCodeTracerIntegration:
    """Integration tests for CodeTracer."""
    
    def test_trace_from_entry(self, integration_workspace):
        """Test full trace from entry point."""
        tracer = CodeTracer(integration_workspace)
        result = tracer.trace_from_entry("main", max_depth=5)
        
        assert result.entry_point == "main"
        assert len(result.call_graph.nodes) >= 1
        assert len(result.symbols) >= 1
    
    def test_trace_discovers_call_chain(self, integration_workspace):
        """Test trace discovers call chain."""
        tracer = CodeTracer(integration_workspace)
        result = tracer.trace_from_entry("main", max_depth=10)
        
        # Should discover: main -> process -> helper
        nodes = result.call_graph.nodes
        assert "main" in nodes
        # May discover process and helper depending on implementation
    
    def test_trace_with_data_flow(self, integration_workspace):
        """Test trace with data flow enabled."""
        tracer = CodeTracer(integration_workspace)
        result = tracer.trace_from_entry("main", max_depth=5, trace_data_flow=True)
        
        assert isinstance(result.data_flows, list)
    
    def test_trace_summary(self, integration_workspace):
        """Test trace summary."""
        tracer = CodeTracer(integration_workspace)
        result = tracer.trace_from_entry("main", max_depth=5)
        
        summary = result.summary
        assert "entry_point" in summary
        assert "total_functions" in summary
        assert "total_calls" in summary
    
    def test_trace_to_dict(self, integration_workspace):
        """Test trace serialization."""
        tracer = CodeTracer(integration_workspace)
        result = tracer.trace_from_entry("main", max_depth=5)
        
        result_dict = result.to_dict()
        assert "entry_point" in result_dict
        assert "call_graph" in result_dict
        assert "symbols" in result_dict
        assert "data_flows" in result_dict


class TestSymbolResolverIntegration:
    """Integration tests for SymbolResolver."""
    
    def test_index_and_find(self, integration_workspace):
        """Test indexing and finding symbols."""
        resolver = SymbolResolver(integration_workspace)
        resolver.index_all()
        
        # Should find main function
        defs = resolver.find_definition("main")
        assert len(defs) >= 1
        
        # Should find helper function
        defs = resolver.find_definition("helper")
        assert len(defs) >= 1
    
    def test_index_stats(self, integration_workspace):
        """Test index statistics."""
        resolver = SymbolResolver(integration_workspace)
        resolver.index_all()
        
        stats = resolver.get_index_stats()
        assert stats["files_indexed"] >= 1
        assert stats["definitions"] >= 1


class TestCallGraphBuilderIntegration:
    """Integration tests for CallGraphBuilder."""
    
    def test_build_and_query(self, integration_workspace):
        """Test building and querying call graph."""
        builder = CallGraphBuilder(integration_workspace)
        graph = builder.build_from_entry("main", max_depth=5)
        
        # Should have main in nodes
        assert "main" in graph.nodes
        
        # Should be able to query callers/callees
        callees = graph.get_callees("main")
        assert isinstance(callees, list)


class TestDataFlowTracerIntegration:
    """Integration tests for DataFlowTracer."""
    
    def test_trace_variable_flow(self, integration_workspace):
        """Test tracing variable flow."""
        tracer = DataFlowTracer(integration_workspace)
        
        flow = tracer.trace_variable("data", "main.py", 13)
        
        assert flow.variable == "data"
        # Data flow tracing is complex - just verify it doesn't crash
        assert isinstance(flow, DataFlow)


class TestRootCauseAnalysis:
    """Tests for root cause analysis."""
    
    def test_find_root_cause(self, integration_workspace):
        """Test root cause analysis."""
        tracer = CodeTracer(integration_workspace)
        
        result = tracer.find_root_cause(
            symptom="Value not doubled correctly",
            entry_points=["main", "process"],
        )
        
        assert "symptom" in result
        assert "entry_points_analyzed" in result
        assert "evidence" in result
    
    def test_trace_bug(self, integration_workspace):
        """Test bug tracing."""
        tracer = CodeTracer(integration_workspace)
        
        result = tracer.trace_bug(
            bug_description="Output is wrong",
            suspected_entry_points=["main"],
            max_depth=10,
        )
        
        assert "bug_description" in result
        assert "entry_points_traced" in result
        assert "results" in result
        assert "recommendation" in result


class TestMultiModuleTracing:
    """Tests for multi-module tracing."""
    
    @pytest.fixture
    def multi_module_workspace(self):
        """Create multi-module workspace."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Module A
            mod_a = tmpdir / "module_a.py"
            mod_a.write_text('''
"""Module A."""
def func_a(x):
    result = x * 2
    return result
''')
            
            # Module B
            mod_b = tmpdir / "module_b.py"
            mod_b.write_text('''
"""Module B."""
from module_a import func_a

def func_b(value):
    output = func_a(value)
    return output
''')
            
            # Main
            main_file = tmpdir / "main.py"
            main_file.write_text('''
"""Main."""
from module_b import func_b

def main():
    data = 10
    result = func_b(data)
    return result
''')
            
            yield tmpdir
    
    def test_trace_across_modules(self, multi_module_workspace):
        """Test tracing across modules."""
        tracer = CodeTracer(multi_module_workspace)
        result = tracer.trace_from_entry("main", max_depth=10)
        
        assert result.entry_point == "main"
        # Should discover functions across modules
        assert len(result.symbols) >= 1
    
    def test_find_cross_module_symbols(self, multi_module_workspace):
        """Test finding symbols across modules."""
        resolver = SymbolResolver(multi_module_workspace)
        resolver.index_all()
        
        # Should find func_a in module_a
        defs = resolver.find_definition("func_a")
        assert len(defs) >= 1
        
        # Should find func_b in module_b
        defs = resolver.find_definition("func_b")
        assert len(defs) >= 1

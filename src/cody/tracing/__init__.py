"""Code tracing engine for bug investigation.

This module provides:
- Symbol resolution across files
- Call graph building
- Data flow tracing
- Full execution path tracing

Usage:
    from cody.tracing import SymbolResolver, CallGraphBuilder
    
    resolver = SymbolResolver(workspace_path)
    resolver.find_definition("my_function")
    resolver.find_references("my_function")
    
    builder = CallGraphBuilder(workspace_path)
    graph = builder.build_from_entry("main")
"""

from .symbol_resolver import SymbolResolver
from .call_graph import CallGraphBuilder, CallGraph
from .data_flow import DataFlowTracer, DataFlow, Assignment, Usage
from .tracer import CodeTracer, TraceResult

__all__ = [
    "SymbolResolver",
    "CallGraphBuilder",
    "CallGraph",
    "DataFlowTracer",
    "DataFlow",
    "Assignment",
    "Usage",
    "CodeTracer",
    "TraceResult",
]

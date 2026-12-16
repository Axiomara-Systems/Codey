"""Main code tracing engine integrating all components.

This module integrates:
- Symbol resolution
- Call graph building
- Data flow tracing

Into a unified tracing engine.
"""

from dataclasses import dataclass
from pathlib import Path

from .symbol_resolver import SymbolResolver, Symbol
from .call_graph import CallGraphBuilder, CallGraph
from .data_flow import DataFlowTracer, DataFlow


@dataclass
class TraceResult:
    """Result of a code trace."""
    entry_point: str
    call_graph: CallGraph
    symbols: list[Symbol]
    data_flows: list[DataFlow]
    path: list[str]
    summary: dict
    
    def to_dict(self) -> dict:
        return {
            "entry_point": self.entry_point,
            "call_graph": self.call_graph.to_dict(),
            "symbols": [s.to_dict() for s in self.symbols],
            "data_flows": [d.to_dict() for d in self.data_flows],
            "path": self.path,
            "summary": self.summary,
        }


class CodeTracer:
    """Main code tracing engine.
    
    Integrates symbol resolution, call graph building, and data flow tracing.
    
    Usage:
        tracer = CodeTracer("/path/to/codebase")
        result = tracer.trace_from_entry("main")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.symbol_resolver = SymbolResolver(workspace_path)
        self.call_graph_builder = CallGraphBuilder(workspace_path)
        self.data_flow_tracer = DataFlowTracer(workspace_path)
    
    def trace_from_entry(
        self,
        entry_point: str,
        max_depth: int = 10,
        trace_data_flow: bool = True,
    ) -> TraceResult:
        """Trace code from an entry point.
        
        Args:
            entry_point: Entry point function name
            max_depth: Maximum call depth to trace
            trace_data_flow: Whether to trace data flow
            
        Returns:
            TraceResult with full trace information
        """
        # Index all symbols
        self.symbol_resolver.index_all()
        
        # Build call graph
        call_graph = self.call_graph_builder.build_from_entry(entry_point, max_depth)
        
        # Get all symbols in the path
        symbols = []
        for node in call_graph.nodes:
            defs = self.symbol_resolver.find_definition(node)
            symbols.extend(defs)
        
        # Trace data flow for key variables
        data_flows = []
        if trace_data_flow:
            data_flows = self._trace_key_variables(call_graph)
        
        # Build summary
        summary = self._build_summary(call_graph, symbols, data_flows)
        
        return TraceResult(
            entry_point=entry_point,
            call_graph=call_graph,
            symbols=symbols,
            data_flows=data_flows,
            path=list(call_graph.nodes),
            summary=summary,
        )
    
    def _trace_key_variables(self, call_graph: CallGraph) -> list[DataFlow]:
        """Trace data flow for key variables in the call graph.
        
        Args:
            call_graph: Call graph to analyze
            
        Returns:
            List of DataFlow objects
        """
        flows = []
        
        # For each function in the graph, trace its parameters and return values
        for func_name in list(call_graph.nodes)[:10]:  # Limit to first 10
            defs = self.symbol_resolver.find_definition(func_name)
            for defn in defs:
                # Trace variables in this function
                flow = self.data_flow_tracer.trace_variable(
                    variable="result",  # Common variable name
                    start_file=defn.file,
                    start_line=defn.location.line,
                    max_depth=3,
                )
                if flow.assignments or flow.usages:
                    flows.append(flow)
        
        return flows
    
    def _build_summary(
        self,
        call_graph: CallGraph,
        symbols: list[Symbol],
        data_flows: list[DataFlow],
    ) -> dict:
        """Build summary of trace results.
        
        Args:
            call_graph: Call graph
            symbols: List of symbols
            data_flows: List of data flows
            
        Returns:
            Summary dictionary
        """
        return {
            "entry_point": call_graph.entry_point,
            "total_functions": len(call_graph.nodes),
            "total_calls": len(call_graph.edges),
            "max_depth": call_graph.depth,
            "symbols_found": len(symbols),
            "data_flows_traced": len(data_flows),
            "functions": list(call_graph.nodes),
        }
    
    def find_root_cause(
        self,
        symptom: str,
        entry_points: list[str],
    ) -> dict:
        """Find root cause of a symptom.
        
        Args:
            symptom: Description of the symptom
            entry_points: List of possible entry points
            
        Returns:
            Root cause analysis with evidence
        """
        evidence = []
        
        # Trace from each entry point
        for entry in entry_points:
            try:
                result = self.trace_from_entry(entry, max_depth=15)
                evidence.append({
                    "entry_point": entry,
                    "functions_traced": len(result.call_graph.nodes),
                    "calls_found": len(result.call_graph.edges),
                })
            except Exception as e:
                evidence.append({
                    "entry_point": entry,
                    "error": str(e),
                })
        
        return {
            "symptom": symptom,
            "entry_points_analyzed": entry_points,
            "evidence": evidence,
            "root_cause": None,  # To be determined by LLM analysis
            "confidence": 0.0,
        }
    
    def trace_bug(
        self,
        bug_description: str,
        suspected_entry_points: list[str],
        max_depth: int = 15,
    ) -> dict:
        """Trace a bug from suspected entry points.
        
        Args:
            bug_description: Description of the bug
            suspected_entry_points: List of suspected entry points
            max_depth: Maximum trace depth
            
        Returns:
            Bug trace results with evidence
        """
        results = []
        
        for entry in suspected_entry_points:
            try:
                result = self.trace_from_entry(entry, max_depth=max_depth)
                results.append({
                    "entry_point": entry,
                    "trace": result.to_dict(),
                    "status": "success",
                })
            except Exception as e:
                results.append({
                    "entry_point": entry,
                    "error": str(e),
                    "status": "failed",
                })
        
        return {
            "bug_description": bug_description,
            "entry_points_traced": suspected_entry_points,
            "results": results,
            "recommendation": self._generate_recommendation(results),
        }
    
    def _generate_recommendation(self, results: list[dict]) -> str:
        """Generate recommendation based on trace results.
        
        Args:
            results: List of trace results
            
        Returns:
            Recommendation string
        """
        successful = [r for r in results if r.get("status") == "success"]
        
        if not successful:
            return "Could not trace any entry points. Check function names."
        
        if len(successful) == 1:
            return f"Focus investigation on {successful[0]['entry_point']} and its call chain."
        
        return f"Multiple entry points traced. Compare call chains to find common failure point."

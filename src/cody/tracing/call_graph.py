"""Call graph builder for tracing what-calls-what.

This module builds call graphs from entry points:
- Find all callers of a function
- Find all callees of a function
- Build full call chain from entry point
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import tree_sitter_python as tspython

from tree_sitter import Language, Parser, Node

from .symbol_resolver import SymbolResolver, Symbol, Location


@dataclass(frozen=True)
class CallEdge:
    """An edge in the call graph (caller -> callee)."""
    caller: str
    caller_file: str
    caller_location: Location
    callee: str
    callee_file: str = ""
    callee_location: Optional[Location] = None
    
    def to_dict(self) -> dict:
        return {
            "caller": self.caller,
            "caller_file": self.caller_file,
            "caller_location": self.caller_location.to_dict(),
            "callee": self.callee,
            "callee_file": self.callee_file,
            "callee_location": self.callee_location.to_dict() if self.callee_location else None,
        }


@dataclass
class CallGraph:
    """A call graph representing what-calls-what.
    
    Attributes:
        entry_point: The entry point function name
        nodes: Set of all function names in the graph
        edges: List of call edges
        depth: Maximum depth of the call tree
    """
    entry_point: str
    nodes: set[str] = field(default_factory=set)
    edges: list[CallEdge] = field(default_factory=list)
    depth: int = 0
    
    def add_edge(self, edge: CallEdge) -> None:
        """Add an edge to the graph."""
        self.nodes.add(edge.caller)
        self.nodes.add(edge.callee)
        self.edges.append(edge)
    
    def get_callers(self, function: str) -> list[CallEdge]:
        """Get all edges where this function is the callee (who calls this function)."""
        return [e for e in self.edges if e.callee == function]
    
    def get_callees(self, function: str) -> list[CallEdge]:
        """Get all edges where this function is the caller (what does this function call)."""
        return [e for e in self.edges if e.caller == function]
    
    def to_dict(self) -> dict:
        return {
            "entry_point": self.entry_point,
            "nodes": list(self.nodes),
            "edges": [e.to_dict() for e in self.edges],
            "depth": self.depth,
        }


class CallGraphBuilder:
    """Builds call graphs from entry points.
    
    Usage:
        builder = CallGraphBuilder("/path/to/codebase")
        graph = builder.build_from_entry("main")
        
        # Get callers
        callers = graph.get_callers("my_function")
        
        # Get callees
        callees = graph.get_callees("my_function")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.resolver = SymbolResolver(workspace_path)
        self.parser = Parser(Language(tspython.language()))
    
    def build_from_entry(self, entry_point: str, max_depth: int = 10) -> CallGraph:
        """Build a call graph starting from an entry point.
        
        Args:
            entry_point: Name of the entry point function
            max_depth: Maximum depth to trace
            
        Returns:
            CallGraph with all discovered calls
        """
        # Index all files first
        self.resolver.index_all()
        
        graph = CallGraph(entry_point=entry_point)
        visited = set()
        
        self._build_recursive(entry_point, graph, visited, depth=0, max_depth=max_depth)
        
        return graph
    
    def _build_recursive(
        self,
        function_name: str,
        graph: CallGraph,
        visited: set[str],
        depth: int,
        max_depth: int,
    ) -> None:
        """Recursively build call graph.
        
        Args:
            function_name: Current function being traced
            graph: Call graph being built
            visited: Set of already visited functions
            depth: Current depth
            max_depth: Maximum depth to trace
        """
        if depth > max_depth:
            graph.depth = max(graph.depth, depth)
            return
        
        if function_name in visited:
            return
        
        visited.add(function_name)
        graph.depth = max(graph.depth, depth)
        
        # Find definition of this function
        definitions = self.resolver.find_definition(function_name)
        
        if not definitions:
            # Function not found, try to find calls anyway
            return
        
        for definition in definitions:
            # Parse the function body and find calls
            file_path = self.workspace_path / definition.file
            if not file_path.exists():
                continue
            
            try:
                source = file_path.read_text(encoding="utf-8")
            except Exception:
                continue
            
            tree = self.parser.parse(bytes(source, "utf-8"))
            
            # Find the function node
            func_node = self._find_function_node(tree.root_node, function_name, definition.location.line)
            if not func_node:
                continue
            
            # Find all calls in the function body
            calls = self._find_calls(func_node, source, definition.file)
            
            for call_name, call_location in calls:
                # Add edge to graph
                edge = CallEdge(
                    caller=function_name,
                    caller_file=definition.file,
                    caller_location=definition.location,
                    callee=call_name,
                    callee_file="",  # Will be resolved later
                )
                graph.add_edge(edge)
                
                # Recurse into callee
                self._build_recursive(call_name, graph, visited, depth + 1, max_depth)
    
    def _find_function_node(
        self,
        node: Node,
        name: str,
        line: int,
    ) -> Optional[Node]:
        """Find function definition node by name and line."""
        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                # Check if line matches
                if node.start_point[0] + 1 == line:
                    return node
        
        for child in node.children:
            result = self._find_function_node(child, name, line)
            if result:
                return result
        
        return None
    
    def _find_calls(
        self,
        node: Node,
        source: str,
        file: str,
    ) -> list[tuple[str, Location]]:
        """Find all function calls in a node.
        
        Args:
            node: AST node to search
            source: Source code
            file: File name
            
        Returns:
            List of (function_name, location) tuples
        """
        calls = []
        
        if node.type == "call":
            # Extract called function name
            func_node = node.child_by_field_name("function")
            if func_node:
                if func_node.type == "identifier":
                    name = source[func_node.start_byte:func_node.end_byte]
                    location = Location(
                        file=file,
                        line=func_node.start_point[0] + 1,
                        column=func_node.start_point[1],
                        end_line=func_node.end_point[0] + 1,
                        end_column=func_node.end_point[1],
                    )
                    calls.append((name, location))
                elif func_node.type == "attribute":
                    # Handle obj.method() calls
                    name = self._get_attribute_name(func_node, source)
                    location = Location(
                        file=file,
                        line=func_node.start_point[0] + 1,
                        column=func_node.start_point[1],
                        end_line=func_node.end_point[0] + 1,
                        end_column=func_node.end_point[1],
                    )
                    calls.append((name, location))
        
        # Recurse into children
        for child in node.children:
            calls.extend(self._find_calls(child, source, file))
        
        return calls
    
    def _get_attribute_name(self, node: Node, source: str) -> str:
        """Get full attribute name (e.g., 'obj.method')."""
        if node.type == "attribute":
            obj_node = node.child_by_field_name("object")
            attr_node = node.child_by_field_name("attribute")
            
            if obj_node and attr_node:
                obj_name = source[obj_node.start_byte:obj_node.end_byte]
                attr_name = source[attr_node.start_byte:attr_node.end_byte]
                return f"{obj_name}.{attr_name}"
        
        return source[node.start_byte:node.end_byte]
    
    def find_callers(self, function_name: str) -> list[CallEdge]:
        """Find all callers of a function.
        
        Args:
            function_name: Name of the function to find callers for
            
        Returns:
            List of CallEdge objects representing callers
        """
        # Index all files
        self.resolver.index_all()
        
        callers = []
        
        # Find all references to this function
        references = self.resolver.find_references(function_name)
        
        for ref in references:
            # Check if this reference is a call
            file_path = self.workspace_path / ref.file
            if not file_path.exists():
                continue
            
            try:
                source = file_path.read_text(encoding="utf-8")
            except Exception:
                continue
            
            tree = self.parser.parse(bytes(source, "utf-8"))
            
            # Find the call node containing this reference
            call_node = self._find_call_containing_reference(
                tree.root_node, ref.line, function_name, source
            )
            
            if call_node:
                # Find the caller (parent function)
                caller_node = self._find_parent_function(call_node)
                if caller_node:
                    caller_name = self._get_function_name(caller_node, source)
                    caller_location = Location(
                        file=ref.file,
                        line=caller_node.start_point[0] + 1,
                        column=caller_node.start_point[1],
                        end_line=caller_node.end_point[0] + 1,
                        end_column=caller_node.end_point[1],
                    )
                    
                    edge = CallEdge(
                        caller=caller_name,
                        caller_file=ref.file,
                        caller_location=caller_location,
                        callee=function_name,
                        callee_file=ref.file,
                        callee_location=ref,
                    )
                    callers.append(edge)
        
        return callers
    
    def _find_call_containing_reference(
        self,
        node: Node,
        line: int,
        function_name: str,
        source: str,
    ) -> Optional[Node]:
        """Find call node that contains a reference at the given line."""
        if node.type == "call":
            if node.start_point[0] + 1 <= line <= node.end_point[0] + 1:
                func_node = node.child_by_field_name("function")
                if func_node:
                    name = source[func_node.start_byte:func_node.end_byte]
                    if name == function_name:
                        return node
        
        for child in node.children:
            result = self._find_call_containing_reference(child, line, function_name, source)
            if result:
                return result
        
        return None
    
    def _find_parent_function(self, node: Node) -> Optional[Node]:
        """Find the parent function definition of a node."""
        parent = node.parent
        while parent:
            if parent.type == "function_definition":
                return parent
            parent = parent.parent
        return None
    
    def _get_function_name(self, node: Node, source: str) -> str:
        """Get function name from function definition node."""
        name_node = node.child_by_field_name("name")
        if name_node:
            return source[name_node.start_byte:name_node.end_byte]
        return "unknown"
    
    def find_callees(self, function_name: str) -> list[CallEdge]:
        """Find all functions called by a function.
        
        Args:
            function_name: Name of the function to find callees for
            
        Returns:
            List of CallEdge objects representing callees
        """
        # Find definition
        definitions = self.resolver.find_definition(function_name)
        
        if not definitions:
            return []
        
        callees = []
        
        for definition in definitions:
            file_path = self.workspace_path / definition.file
            if not file_path.exists():
                continue
            
            try:
                source = file_path.read_text(encoding="utf-8")
            except Exception:
                continue
            
            tree = self.parser.parse(bytes(source, "utf-8"))
            func_node = self._find_function_node(tree.root_node, function_name, definition.location.line)
            
            if func_node:
                calls = self._find_calls(func_node, source, definition.file)
                
                for call_name, call_location in calls:
                    edge = CallEdge(
                        caller=function_name,
                        caller_file=definition.file,
                        caller_location=definition.location,
                        callee=call_name,
                        callee_file=definition.file,
                        callee_location=call_location,
                    )
                    callees.append(edge)
        
        return callees

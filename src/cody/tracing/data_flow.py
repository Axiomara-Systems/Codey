"""Data flow tracer for tracking variables through code.

This module tracks how variables flow through the codebase:
- Variable assignments
- Variable usages
- Parameter passing
- Return values
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import tree_sitter_python as tspython

from tree_sitter import Language, Parser, Node

from .symbol_resolver import SymbolResolver, Location


@dataclass(frozen=True)
class Assignment:
    """A variable assignment."""
    variable: str
    value: str
    location: Location
    scope: str = ""
    
    def to_dict(self) -> dict:
        return {
            "variable": self.variable,
            "value": self.value,
            "location": self.location.to_dict(),
            "scope": self.scope,
        }


@dataclass(frozen=True)
class Usage:
    """A variable usage."""
    variable: str
    context: str  # "read", "write", "parameter", "return"
    location: Location
    scope: str = ""
    
    def to_dict(self) -> dict:
        return {
            "variable": self.variable,
            "context": self.context,
            "location": self.location.to_dict(),
            "scope": self.scope,
        }


@dataclass
class DataFlow:
    """Represents data flow for a variable."""
    variable: str
    assignments: list[Assignment] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)
    path: list[str] = field(default_factory=list)  # Function call path
    
    def to_dict(self) -> dict:
        return {
            "variable": self.variable,
            "assignments": [a.to_dict() for a in self.assignments],
            "usages": [u.to_dict() for u in self.usages],
            "path": self.path,
        }


class DataFlowTracer:
    """Traces data flow through code.
    
    Usage:
        tracer = DataFlowTracer("/path/to/codebase")
        flow = tracer.trace_variable("my_var", "file.py", 10)
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.resolver = SymbolResolver(workspace_path)
        self.parser = Parser(Language(tspython.language()))
    
    def trace_variable(
        self,
        variable: str,
        start_file: str,
        start_line: int,
        max_depth: int = 10,
    ) -> DataFlow:
        """Trace a variable through the codebase.
        
        Args:
            variable: Variable name to trace
            start_file: File where variable is defined/used
            start_line: Line where variable is defined/used
            max_depth: Maximum function call depth to trace
            
        Returns:
            DataFlow object with assignments and usages
        """
        flow = DataFlow(variable=variable)
        visited = set()
        
        self._trace_recursive(
            variable=variable,
            file=start_file,
            line=start_line,
            flow=flow,
            visited=visited,
            depth=0,
            max_depth=max_depth,
            path=[],
        )
        
        return flow
    
    def _trace_recursive(
        self,
        variable: str,
        file: str,
        line: int,
        flow: DataFlow,
        visited: set[tuple],
        depth: int,
        max_depth: int,
        path: list[str],
    ) -> None:
        """Recursively trace variable through code.
        
        Args:
            variable: Variable being traced
            file: Current file
            line: Current line
            flow: DataFlow being built
            visited: Set of visited (file, line) tuples
            depth: Current depth
            max_depth: Maximum depth
            path: Current function call path
        """
        key = (file, line, variable)
        if key in visited or depth > max_depth:
            return
        
        visited.add(key)
        
        file_path = self.workspace_path / file
        if not file_path.exists():
            return
        
        try:
            source = file_path.read_text(encoding="utf-8")
        except Exception:
            return
        
        tree = self.parser.parse(bytes(source, "utf-8"))
        
        # Find the node at this line
        node = self._find_node_at_line(tree.root_node, line)
        if not node:
            return
        
        # Find current function scope
        func_node = self._find_parent_function(node)
        scope = ""
        if func_node:
            name_node = func_node.child_by_field_name("name")
            if name_node:
                scope = source[name_node.start_byte:name_node.end_byte]
        
        # Find all assignments and usages of this variable in the function
        if func_node:
            self._extract_assignments(func_node, source, file, variable, scope, flow)
            self._extract_usages(func_node, source, file, variable, scope, flow)
            
            # Find function calls that might pass this variable
            self._trace_function_calls(
                func_node, source, file, variable, scope, flow,
                visited, depth, max_depth, path
            )
    
    def _find_node_at_line(self, node: Node, line: int) -> Optional[Node]:
        """Find a node at the given line."""
        if node.start_point[0] + 1 <= line <= node.end_point[0] + 1:
            # Check children for more precise match
            for child in node.children:
                result = self._find_node_at_line(child, line)
                if result:
                    return result
            return node
        return None
    
    def _find_parent_function(self, node: Node) -> Optional[Node]:
        """Find the parent function definition."""
        parent = node.parent
        while parent:
            if parent.type == "function_definition":
                return parent
            parent = parent.parent
        return None
    
    def _extract_assignments(
        self,
        node: Node,
        source: str,
        file: str,
        variable: str,
        scope: str,
        flow: DataFlow,
    ) -> None:
        """Extract variable assignments."""
        if node.type == "assignment":
            left = node.child_by_field_name("left")
            right = node.child_by_field_name("right")
            
            if left and left.type == "identifier":
                name = source[left.start_byte:left.end_byte]
                if name == variable:
                    value = ""
                    if right:
                        value = source[right.start_byte:right.end_byte]
                    
                    location = Location(
                        file=file,
                        line=left.start_point[0] + 1,
                        column=left.start_point[1],
                        end_line=left.end_point[0] + 1,
                        end_column=left.end_point[1],
                    )
                    
                    flow.assignments.append(Assignment(
                        variable=variable,
                        value=value,
                        location=location,
                        scope=scope,
                    ))
        
        # Recurse
        for child in node.children:
            self._extract_assignments(child, source, file, variable, scope, flow)
    
    def _extract_usages(
        self,
        node: Node,
        source: str,
        file: str,
        variable: str,
        scope: str,
        flow: DataFlow,
    ) -> None:
        """Extract variable usages."""
        if node.type == "identifier":
            name = source[node.start_byte:node.end_byte]
            if name == variable:
                # Determine context
                context = "read"
                parent = node.parent
                if parent:
                    if parent.type == "assignment" and parent.child_by_field_name("left") == node:
                        context = "write"
                    elif parent.type == "argument_list":
                        context = "parameter"
                    elif parent.type == "return_statement":
                        context = "return"
                
                location = Location(
                    file=file,
                    line=node.start_point[0] + 1,
                    column=node.start_point[1],
                    end_line=node.end_point[0] + 1,
                    end_column=node.end_point[1],
                )
                
                flow.usages.append(Usage(
                    variable=variable,
                    context=context,
                    location=location,
                    scope=scope,
                ))
        
        # Recurse
        for child in node.children:
            self._extract_usages(child, source, file, variable, scope, flow)
    
    def _trace_function_calls(
        self,
        node: Node,
        source: str,
        file: str,
        variable: str,
        scope: str,
        flow: DataFlow,
        visited: set[tuple],
        depth: int,
        max_depth: int,
        path: list[str],
    ) -> None:
        """Trace variable through function calls."""
        if node.type == "call":
            func_node = node.child_by_field_name("function")
            if func_node and func_node.type == "identifier":
                callee = source[func_node.start_byte:func_node.end_byte]
                
                # Check if variable is passed as argument
                args_node = node.child_by_field_name("arguments")
                if args_node:
                    for arg in args_node.children:
                        if arg.type == "identifier":
                            arg_name = source[arg.start_byte:arg.end_byte]
                            if arg_name == variable:
                                # Variable passed to function - trace into callee
                                new_path = path + [scope]
                                self._trace_into_callee(
                                    callee, variable, flow, visited,
                                    depth + 1, max_depth, new_path
                                )
        
        # Recurse
        for child in node.children:
            self._trace_function_calls(
                child, source, file, variable, scope, flow,
                visited, depth, max_depth, path
            )
    
    def _trace_into_callee(
        self,
        callee: str,
        variable: str,
        flow: DataFlow,
        visited: set[tuple],
        depth: int,
        max_depth: int,
        path: list[str],
    ) -> None:
        """Trace variable into callee function."""
        # Find callee definition
        defs = self.resolver.find_definition(callee)
        
        for defn in defs:
            # Start tracing from callee's first line
            self._trace_recursive(
                variable=variable,
                file=defn.file,
                line=defn.location.line,
                flow=flow,
                visited=visited,
                depth=depth,
                max_depth=max_depth,
                path=path,
            )
    
    def find_all_flows(self, file: str) -> list[DataFlow]:
        """Find data flows for all variables in a file.
        
        Args:
            file: File to analyze
            
        Returns:
            List of DataFlow objects for all variables
        """
        file_path = self.workspace_path / file
        if not file_path.exists():
            return []
        
        try:
            source = file_path.read_text(encoding="utf-8")
        except Exception:
            return []
        
        tree = self.parser.parse(bytes(source, "utf-8"))
        
        # Collect all variables
        variables = set()
        self._collect_variables(tree.root_node, source, variables)
        
        # Trace each variable
        flows = []
        for var in variables:
            # Find first usage
            refs = self.resolver.find_references(var)
            if refs:
                flow = self.trace_variable(var, file, refs[0].line)
                if flow.assignments or flow.usages:
                    flows.append(flow)
        
        return flows
    
    def _collect_variables(
        self,
        node: Node,
        source: str,
        variables: set[str],
    ) -> None:
        """Collect all variable names from AST."""
        if node.type == "identifier":
            name = source[node.start_byte:node.end_byte]
            if not name.startswith("_"):  # Skip private
                variables.add(name)
        
        for child in node.children:
            self._collect_variables(child, source, variables)
    
    def get_flow_summary(self, flow: DataFlow) -> dict:
        """Get a summary of a data flow.
        
        Args:
            flow: DataFlow to summarize
            
        Returns:
            Summary dictionary
        """
        return {
            "variable": flow.variable,
            "assignment_count": len(flow.assignments),
            "usage_count": len(flow.usages),
            "path_length": len(flow.path),
            "scopes": list(set(a.scope for a in flow.assignments) | set(u.scope for u in flow.usages)),
        }

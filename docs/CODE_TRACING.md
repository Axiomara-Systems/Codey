# Code Tracing Module

## Overview

The code tracing module enables Codey to trace code flow across the entire codebase, finding what-calls-what and tracking data flow.

## Components

### SymbolResolver

Cross-file symbol resolution using tree-sitter.

```python
from cody.tracing import SymbolResolver

resolver = SymbolResolver("/path/to/codebase")
resolver.index_all()

# Find definition
defs = resolver.find_definition("my_function")
for d in defs:
    print(f"Found in {d.file}:{d.location.line}")

# Find all references
refs = resolver.find_references("my_function")
for r in refs:
    print(f"Referenced at {r.file}:{r.line}")
```

### CallGraphBuilder

Builds call graphs from entry points.

```python
from cody.tracing import CallGraphBuilder

builder = CallGraphBuilder("/path/to/codebase")
graph = builder.build_from_entry("main", max_depth=10)

# Get callers
callers = graph.get_callers("my_function")
for c in callers:
    print(f"{c.caller} calls my_function")

# Get callees
callees = graph.get_callees("main")
for c in callees:
    print(f"main calls {c.callee}")
```

### DataFlowTracer

Tracks variables through code.

```python
from cody.tracing import DataFlowTracer

tracer = DataFlowTracer("/path/to/codebase")

# Trace a variable
flow = tracer.trace_variable("my_var", "file.py", 10)

print(f"Assignments: {len(flow.assignments)}")
print(f"Usages: {len(flow.usages)}")

for a in flow.assignments:
    print(f"  Assigned at {a.location.file}:{a.location.line} = {a.value}")

for u in flow.usages:
    print(f"  Used at {u.location.file}:{u.location.line} ({u.context})")
```

### CodeTracer

Main tracing engine integrating all components.

```python
from cody.tracing import CodeTracer

tracer = CodeTracer("/path/to/codebase")
result = tracer.trace_from_entry("main")

print(f"Entry point: {result.entry_point}")
print(f"Nodes in graph: {len(result.call_graph.nodes)}")
print(f"Symbols found: {len(result.symbols)}")
```

## Usage Examples

### Example 1: Find What Calls a Function

```python
from cody.tracing import CallGraphBuilder

builder = CallGraphBuilder("/home/ortluk/ortluk-hub/Alfred/Alfred")
callers = builder.find_callers("offline_handler")

print("Functions that call offline_handler:")
for c in callers:
    print(f"  - {c.caller} in {c.caller_file}:{c.caller_location.line}")
```

### Example 2: Trace Full Call Chain

```python
from cody.tracing import CodeTracer

tracer = CodeTracer("/home/ortluk/ortluk-hub/Alfred/Alfred")
result = tracer.trace_from_entry("VoiceCommandHandler", max_depth=10)

print(f"Call chain from VoiceCommandHandler:")
print(f"  Depth: {result.call_graph.depth}")
print(f"  Functions: {len(result.call_graph.nodes)}")
print(f"  Calls: {len(result.call_graph.edges)}")

# Export for analysis
import json
with open("/tmp/call_graph.json", "w") as f:
    json.dump(result.to_dict(), f, indent=2)
```

### Example 3: Find All References to a Symbol

```python
from cody.tracing import SymbolResolver

resolver = SymbolResolver("/home/ortluk/ortluk-hub/Alfred/Alfred")
resolver.index_all()

refs = resolver.find_references("WakeWordDetector")
print(f"WakeWordDetector is referenced {len(refs)} times:")
for r in refs[:10]:  # Show first 10
    print(f"  - {r.file}:{r.line}")
```

## API Reference

### SymbolResolver

```python
class SymbolResolver:
    def __init__(self, workspace_path: str | Path)
    def index_all(self, max_files: int = 1000) -> SymbolIndex
    def index_file(self, file_path: str | Path) -> None
    def find_definition(self, symbol_name: str) -> list[Symbol]
    def find_references(self, symbol_name: str) -> list[Location]
    def find_imports(self, module_name: str) -> list[Location]
    def get_all_symbols(self) -> dict[str, list[Symbol]]
    def get_index_stats(self) -> dict
```

### CallGraphBuilder

```python
class CallGraphBuilder:
    def __init__(self, workspace_path: str | Path)
    def build_from_entry(self, entry_point: str, max_depth: int = 10) -> CallGraph
    def find_callers(self, function_name: str) -> list[CallEdge]
    def find_callees(self, function_name: str) -> list[CallEdge]
```

### CallGraph

```python
class CallGraph:
    entry_point: str
    nodes: set[str]
    edges: list[CallEdge]
    depth: int
    
    def get_callers(self, function: str) -> list[CallEdge]
    def get_callees(self, function: str) -> list[CallEdge]
    def to_dict(self) -> dict
```

### CallEdge

```python
class CallEdge:
    caller: str
    caller_file: str
    caller_location: Location
    callee: str
    callee_file: str
    callee_location: Optional[Location]
    
    def to_dict(self) -> dict
```

### Location

```python
class Location:
    file: str
    line: int
    column: int
    end_line: int
    end_column: int
    
    def to_dict(self) -> dict
```

### Symbol

```python
class Symbol:
    name: str
    kind: str  # "function", "class", "variable", "import"
    location: Location
    file: str
    scope: str
    signatures: list[str]
    
    def to_dict(self) -> dict
```

## Testing

Run tests:

```bash
cd /home/ortluk/ortluk-hub/Codey
PYTHONPATH=src python3 -m pytest tests/tracing/ -v
```

## Limitations

1. **Python only** - Currently only supports Python files
2. **Static analysis** - Does not handle dynamic imports or runtime-generated code
3. **Unicode identifiers** - May not handle all unicode identifiers correctly
4. **Cross-project calls** - Limited support for calls across project boundaries

## Future Enhancements

1. Multi-language support (Kotlin for Alfred Android)
2. Dynamic import resolution
3. Better unicode handling
4. Integration with LSP for better accuracy
5. Call graph visualization

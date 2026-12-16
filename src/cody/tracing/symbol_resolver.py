"""Cross-file symbol resolution using tree-sitter.

This module resolves symbols (functions, classes, variables) across files:
- Find definition of a symbol
- Find all references to a symbol
- Resolve imports
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import tree_sitter_python as tspython

from tree_sitter import Language, Parser, Node


@dataclass(frozen=True)
class Location:
    """A location in source code."""
    file: str
    line: int
    column: int
    end_line: int
    end_column: int
    
    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "end_line": self.end_line,
            "end_column": self.end_column,
        }


@dataclass(frozen=True)
class Symbol:
    """A symbol (function, class, variable) in the codebase."""
    name: str
    kind: str  # "function", "class", "variable", "import"
    location: Location
    file: str
    scope: str = ""  # e.g., "ClassName" for methods
    signatures: list[str] = field(default_factory=list)
    
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "location": self.location.to_dict(),
            "file": self.file,
            "scope": self.scope,
            "signatures": self.signatures,
        }


@dataclass
class SymbolIndex:
    """Index of all symbols in the codebase."""
    definitions: dict[str, list[Symbol]] = field(default_factory=dict)
    references: dict[str, list[Location]] = field(default_factory=dict)
    imports: dict[str, list[Location]] = field(default_factory=dict)
    files_indexed: set[str] = field(default_factory=set)
    
    def add_definition(self, symbol: Symbol) -> None:
        """Add a symbol definition to the index."""
        key = symbol.name
        if key not in self.definitions:
            self.definitions[key] = []
        self.definitions[key].append(symbol)
    
    def add_reference(self, name: str, location: Location) -> None:
        """Add a symbol reference to the index."""
        if name not in self.references:
            self.references[name] = []
        self.references[name].append(location)
    
    def add_import(self, name: str, location: Location) -> None:
        """Add an import to the index."""
        if name not in self.imports:
            self.imports[name] = []
        self.imports[name].append(location)


class SymbolResolver:
    """Resolves symbols across the codebase.
    
    Usage:
        resolver = SymbolResolver("/path/to/codebase")
        resolver.index_all()  # Index all files
        
        # Find definition
        defs = resolver.find_definition("my_function")
        
        # Find all references
        refs = resolver.find_references("my_function")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.parser = Parser(Language(tspython.language()))
        self.index = SymbolIndex()
    
    def index_all(self, max_files: int = 1000) -> SymbolIndex:
        """Index all Python files in the workspace.
        
        Args:
            max_files: Maximum number of files to index
            
        Returns:
            SymbolIndex with all symbols
        """
        python_files = list(self.workspace_path.rglob("*.py"))[:max_files]
        
        for file_path in python_files:
            try:
                self.index_file(file_path)
            except Exception as e:
                # Skip files that can't be parsed
                pass
        
        return self.index
    
    def index_file(self, file_path: str | Path) -> None:
        """Index a single Python file.
        
        Args:
            file_path: Path to the file
        """
        file_path = Path(file_path).resolve()
        
        if file_path in self.index.files_indexed:
            return
        
        try:
            source = file_path.read_text(encoding="utf-8")
        except Exception:
            return
        
        tree = self.parser.parse(bytes(source, "utf-8"))
        relative_path = str(file_path.relative_to(self.workspace_path))
        
        # Extract definitions
        self._extract_definitions(tree.root_node, source, relative_path)
        
        # Extract references (identifiers that are not definitions)
        self._extract_references(tree.root_node, source, relative_path)
        
        self.index.files_indexed.add(file_path)
    
    def _extract_definitions(
        self,
        node: Node,
        source: str,
        file: str,
        scope: str = "",
    ) -> None:
        """Extract symbol definitions from AST node."""
        if node.type == "function_definition":
            symbol = self._extract_function(node, source, file, scope)
            if symbol:
                self.index.add_definition(symbol)
        
        elif node.type == "class_definition":
            symbol = self._extract_class(node, source, file, scope)
            if symbol:
                self.index.add_definition(symbol)
        
        elif node.type == "assignment":
            symbols = self._extract_assignment(node, source, file, scope)
            for symbol in symbols:
                self.index.add_definition(symbol)
        
        elif node.type == "import_statement" or node.type == "import_from_statement":
            symbols = self._extract_import(node, source, file)
            for symbol in symbols:
                self.index.add_definition(symbol)
        
        # Recurse into children
        for child in node.children:
            if node.type == "class_definition":
                # Pass class name as scope for methods
                class_name = self._get_class_name(node, source)
                self._extract_definitions(child, source, file, class_name)
            else:
                self._extract_definitions(child, source, file, scope)
    
    def _extract_function(
        self,
        node: Node,
        source: str,
        file: str,
        scope: str = "",
    ) -> Optional[Symbol]:
        """Extract function definition."""
        name_node = node.child_by_field_name("name")
        if not name_node:
            return None
        
        name = source[name_node.start_byte:name_node.end_byte]
        location = Location(
            file=file,
            line=node.start_point[0] + 1,
            column=node.start_point[1],
            end_line=node.end_point[0] + 1,
            end_column=node.end_point[1],
        )
        
        # Extract signature
        signature = source[node.start_byte:node.end_byte].split("\n")[0]
        
        return Symbol(
            name=name,
            kind="function",
            location=location,
            file=file,
            scope=scope,
            signatures=[signature],
        )
    
    def _extract_class(
        self,
        node: Node,
        source: str,
        file: str,
        scope: str = "",
    ) -> Optional[Symbol]:
        """Extract class definition."""
        name_node = node.child_by_field_name("name")
        if not name_node:
            return None
        
        name = source[name_node.start_byte:name_node.end_byte]
        location = Location(
            file=file,
            line=node.start_point[0] + 1,
            column=node.start_point[1],
            end_line=node.end_point[0] + 1,
            end_column=node.end_point[1],
        )
        
        return Symbol(
            name=name,
            kind="class",
            location=location,
            file=file,
            scope=scope,
        )
    
    def _extract_assignment(
        self,
        node: Node,
        source: str,
        file: str,
        scope: str = "",
    ) -> list[Symbol]:
        """Extract variable assignments."""
        symbols = []
        
        left_node = node.child_by_field_name("left")
        if not left_node:
            return symbols
        
        # Handle multiple assignment: a = b = c
        if left_node.type == "pattern_list":
            for child in left_node.children:
                if child.type == "identifier":
                    name = source[child.start_byte:child.end_byte]
                    location = Location(
                        file=file,
                        line=child.start_point[0] + 1,
                        column=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        end_column=child.end_point[1],
                    )
                    symbols.append(Symbol(
                        name=name,
                        kind="variable",
                        location=location,
                        file=file,
                        scope=scope,
                    ))
        elif left_node.type == "identifier":
            name = source[left_node.start_byte:left_node.end_byte]
            location = Location(
                file=file,
                line=left_node.start_point[0] + 1,
                column=left_node.start_point[1],
                end_line=left_node.end_point[0] + 1,
                end_column=left_node.end_point[1],
            )
            symbols.append(Symbol(
                name=name,
                kind="variable",
                location=location,
                file=file,
                scope=scope,
            ))
        
        return symbols
    
    def _extract_import(
        self,
        node: Node,
        source: str,
        file: str,
    ) -> list[Symbol]:
        """Extract import statements."""
        symbols = []
        
        # import module
        if node.type == "import_statement":
            for child in node.children:
                if child.type == "dotted_name":
                    name = source[child.start_byte:child.end_byte]
                    location = Location(
                        file=file,
                        line=child.start_point[0] + 1,
                        column=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        end_column=child.end_point[1],
                    )
                    symbols.append(Symbol(
                        name=name,
                        kind="import",
                        location=location,
                        file=file,
                    ))
        
        # from module import name
        elif node.type == "import_from_statement":
            for child in node.children:
                if child.type == "dotted_name":
                    name = source[child.start_byte:child.end_byte]
                    location = Location(
                        file=file,
                        line=child.start_point[0] + 1,
                        column=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        end_column=child.end_point[1],
                    )
                    symbols.append(Symbol(
                        name=name,
                        kind="import",
                        location=location,
                        file=file,
                    ))
                elif child.type == "import":
                    # Get imported names
                    for grandchild in child.children:
                        if grandchild.type == "dotted_name":
                            name = source[grandchild.start_byte:grandchild.end_byte]
                            location = Location(
                                file=file,
                                line=grandchild.start_point[0] + 1,
                                column=grandchild.start_point[1],
                                end_line=grandchild.end_point[0] + 1,
                                end_column=grandchild.end_point[1],
                            )
                            symbols.append(Symbol(
                                name=name,
                                kind="import",
                                location=location,
                                file=file,
                            ))
        
        return symbols
    
    def _extract_references(
        self,
        node: Node,
        source: str,
        file: str,
    ) -> None:
        """Extract symbol references (identifier uses)."""
        if node.type == "identifier":
            # Check if this is not a definition
            parent = node.parent
            if parent and parent.type in ["function_definition", "class_definition", "assignment"]:
                # This is a definition, not a reference
                return
            
            name = source[node.start_byte:node.end_byte]
            location = Location(
                file=file,
                line=node.start_point[0] + 1,
                column=node.start_point[1],
                end_line=node.end_point[0] + 1,
                end_column=node.end_point[1],
            )
            self.index.add_reference(name, location)
        
        # Recurse
        for child in node.children:
            self._extract_references(child, source, file)
    
    def _get_class_name(self, node: Node, source: str) -> str:
        """Get class name from class definition node."""
        name_node = node.child_by_field_name("name")
        if name_node:
            return source[name_node.start_byte:name_node.end_byte]
        return ""
    
    def find_definition(self, symbol_name: str) -> list[Symbol]:
        """Find all definitions of a symbol.
        
        Args:
            symbol_name: Name of the symbol to find
            
        Returns:
            List of Symbol objects (may be empty if not found)
        """
        return self.index.definitions.get(symbol_name, [])
    
    def find_references(self, symbol_name: str) -> list[Location]:
        """Find all references to a symbol.
        
        Args:
            symbol_name: Name of the symbol to find
            
        Returns:
            List of Location objects (may be empty if not found)
        """
        return self.index.references.get(symbol_name, [])
    
    def find_imports(self, module_name: str) -> list[Location]:
        """Find all imports of a module.
        
        Args:
            module_name: Name of the module to find
            
        Returns:
            List of Location objects (may be empty if not found)
        """
        return self.index.imports.get(module_name, [])
    
    def get_all_symbols(self) -> dict[str, list[Symbol]]:
        """Get all indexed symbols.
        
        Returns:
            Dictionary mapping symbol names to definitions
        """
        return dict(self.index.definitions)
    
    def get_index_stats(self) -> dict:
        """Get statistics about the index.
        
        Returns:
            Dictionary with index statistics
        """
        return {
            "files_indexed": len(self.index.files_indexed),
            "definitions": sum(len(v) for v in self.index.definitions.values()),
            "references": sum(len(v) for v in self.index.references.values()),
            "imports": sum(len(v) for v in self.index.imports.values()),
        }

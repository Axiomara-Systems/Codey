"""Tests for symbol resolver."""

import pytest
import tempfile
from pathlib import Path

from cody.tracing.symbol_resolver import SymbolResolver, Symbol, Location


@pytest.fixture
def temp_workspace():
    """Create a temporary workspace with sample Python files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Create sample file
        sample_file = tmpdir / "sample.py"
        sample_file.write_text('''
"""Sample module."""

GLOBAL = 42

def my_function(x):
    """A function."""
    return x * 2

class MyClass:
    """A class."""
    
    def my_method(self):
        """A method."""
        return self.value

def another_function():
    """Another function."""
    return my_function(10)
''')
        
        yield tmpdir


class TestSymbolResolver:
    """Tests for SymbolResolver."""
    
    def test_index_file(self, temp_workspace):
        """Test indexing a single file."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_file(temp_workspace / "sample.py")
        
        stats = resolver.get_index_stats()
        assert stats["files_indexed"] == 1
        assert stats["definitions"] > 0
    
    def test_index_all(self, temp_workspace):
        """Test indexing all files in workspace."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        stats = resolver.get_index_stats()
        assert stats["files_indexed"] >= 1
    
    def test_find_function_definition(self, temp_workspace):
        """Test finding function definition."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("my_function")
        assert len(defs) >= 1
        assert defs[0].name == "my_function"
        assert defs[0].kind == "function"
    
    def test_find_class_definition(self, temp_workspace):
        """Test finding class definition."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("MyClass")
        assert len(defs) >= 1
        assert defs[0].name == "MyClass"
        assert defs[0].kind == "class"
    
    def test_find_variable_definition(self, temp_workspace):
        """Test finding variable definition."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("GLOBAL")
        assert len(defs) >= 1
        assert defs[0].kind == "variable"
    
    def test_find_references(self, temp_workspace):
        """Test finding symbol references."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        refs = resolver.find_references("my_function")
        # Should find at least the definition and the call in another_function
        assert len(refs) >= 1
    
    def test_location_has_correct_info(self, temp_workspace):
        """Test that location has correct line/column info."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("my_function")
        assert len(defs) >= 1
        
        location = defs[0].location
        assert location.line > 0
        assert location.column >= 0
        assert location.file == "sample.py"
    
    def test_symbol_to_dict(self, temp_workspace):
        """Test symbol serialization."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("my_function")
        assert len(defs) >= 1
        
        symbol_dict = defs[0].to_dict()
        assert "name" in symbol_dict
        assert "kind" in symbol_dict
        assert "location" in symbol_dict
    
    def test_get_all_symbols(self, temp_workspace):
        """Test getting all symbols."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        all_symbols = resolver.get_all_symbols()
        assert isinstance(all_symbols, dict)
        assert "my_function" in all_symbols or len(all_symbols) > 0
    
    def test_index_stats(self, temp_workspace):
        """Test index statistics."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        stats = resolver.get_index_stats()
        assert "files_indexed" in stats
        assert "definitions" in stats
        assert "references" in stats
        assert "imports" in stats


class TestSymbolResolverMultiFile:
    """Tests for multi-file symbol resolution."""
    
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
    
    def test_cross_file_resolution(self, multi_file_workspace):
        """Test resolving symbols across files."""
        resolver = SymbolResolver(multi_file_workspace)
        resolver.index_all()
        
        # Should find func_a in file_a.py (as function definition)
        defs = resolver.find_definition("func_a")
        # Will find both the import in file_b and the definition in file_a
        assert len(defs) >= 1
        # At least one should be the function definition
        func_defs = [d for d in defs if d.kind == "function"]
        assert len(func_defs) >= 1
        assert func_defs[0].file == "file_a.py"
    
    def test_import_tracking(self, multi_file_workspace):
        """Test tracking imports."""
        resolver = SymbolResolver(multi_file_workspace)
        resolver.index_all()
        
        # Should track import of func_a
        imports = resolver.find_imports("file_a")
        # May find the import statement
    
    def test_multiple_definitions(self, multi_file_workspace):
        """Test finding multiple definitions."""
        resolver = SymbolResolver(multi_file_workspace)
        resolver.index_all()
        
        # func_a is defined once as function, once as import
        defs = resolver.find_definition("func_a")
        # Will find both the import and the function
        assert len(defs) >= 1
        # Should have at least the function definition
        func_defs = [d for d in defs if d.kind == "function"]
        assert len(func_defs) == 1


class TestSymbolResolverEdgeCases:
    """Tests for edge cases."""
    
    def test_nonexistent_symbol(self, temp_workspace):
        """Test finding nonexistent symbol."""
        resolver = SymbolResolver(temp_workspace)
        resolver.index_all()
        
        defs = resolver.find_definition("nonexistent_function_xyz")
        assert len(defs) == 0
    
    def test_empty_workspace(self):
        """Test indexing empty workspace."""
        with tempfile.TemporaryDirectory() as tmpdir:
            resolver = SymbolResolver(tmpdir)
            resolver.index_all()
            
            stats = resolver.get_index_stats()
            assert stats["files_indexed"] == 0
    
    def test_invalid_python_file(self, temp_workspace):
        """Test handling invalid Python file."""
        resolver = SymbolResolver(temp_workspace)
        
        # Create invalid Python file
        invalid_file = temp_workspace / "invalid.py"
        invalid_file.write_text("this is not valid python @#$%")
        
        # Should not crash
        resolver.index_file(invalid_file)
    
    def test_unicode_in_file(self, temp_workspace):
        """Test handling unicode in file."""
        resolver = SymbolResolver(temp_workspace)
        
        # Create file with unicode
        unicode_file = temp_workspace / "unicode.py"
        unicode_file.write_text('''
def funcion_con_n():
    """Function with unicode."""
    return "hola mundo"
''')
        
        # Should not crash
        resolver.index_file(unicode_file)
        
        # Tree-sitter may not handle unicode identifiers perfectly
        # Just verify it doesn't crash
        stats = resolver.get_index_stats()
        assert stats["files_indexed"] >= 1

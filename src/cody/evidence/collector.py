"""Evidence collector for gathering code paths related to symptoms."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import tree_sitter_python as tspython

from tree_sitter import Language, Parser, Node

from cody.tracing import SymbolResolver, CodeTracer


@dataclass(frozen=True)
class CodeEvidence:
    """Evidence from code analysis."""
    evidence_type: str  # "code_path", "error_location", "relevant_file"
    location: str  # file:line
    description: str
    relevance_score: float  # 0.0 to 1.0
    content: str = ""
    metadata: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "evidence_type": self.evidence_type,
            "location": self.location,
            "description": self.description,
            "relevance_score": self.relevance_score,
            "content": self.content[:200] if self.content else "",  # Truncate
            "metadata": self.metadata,
        }


class EvidenceCollector:
    """Collects evidence related to a bug symptom.
    
    Usage:
        collector = EvidenceCollector("/path/to/codebase")
        evidence = collector.collect("crash in offline mode")
    """
    
    def __init__(self, workspace_path: str | Path):
        self.workspace_path = Path(workspace_path).resolve()
        self.resolver = SymbolResolver(workspace_path)
        self.tracer = CodeTracer(workspace_path)
        self.parser = Parser(Language(tspython.language()))
    
    def collect(self, symptom: str, max_evidence: int = 50) -> list[CodeEvidence]:
        """Collect all evidence related to a symptom.
        
        Args:
            symptom: Description of the bug symptom
            max_evidence: Maximum number of evidence items to collect
            
        Returns:
            List of CodeEvidence objects
        """
        evidence = []
        
        # Index all symbols
        self.resolver.index_all()
        
        # Extract keywords from symptom
        keywords = self._extract_keywords(symptom)
        
        # Collect different types of evidence
        evidence.extend(self._collect_code_paths(keywords, max_evidence // 3))
        evidence.extend(self._collect_error_locations(keywords, max_evidence // 3))
        evidence.extend(self._collect_relevant_files(keywords, max_evidence // 3))
        
        # Sort by relevance and return
        evidence.sort(key=lambda e: -e.relevance_score)
        return evidence[:max_evidence]
    
    def _extract_keywords(self, symptom: str) -> list[str]:
        """Extract keywords from symptom description.
        
        Args:
            symptom: Symptom description
            
        Returns:
            List of keywords
        """
        # Common error patterns
        error_keywords = [
            "crash", "error", "fail", "exception", "traceback",
            "null", "undefined", "none", "timeout", "offline",
            "network", "connection", "memory", "disk", "permission"
        ]
        
        # Extract keywords from symptom
        symptom_lower = symptom.lower()
        keywords = []
        
        for kw in error_keywords:
            if kw in symptom_lower:
                keywords.append(kw)
        
        # Also extract potential function/class names (camelCase, snake_case)
        import re
        names = re.findall(r'\b[A-Za-z_][A-Za-z0-9_]*\b', symptom)
        keywords.extend([n.lower() for n in names if len(n) > 3])
        
        return list(set(keywords))
    
    def _collect_code_paths(
        self,
        keywords: list[str],
        max_items: int,
    ) -> list[CodeEvidence]:
        """Collect code paths related to keywords.
        
        Args:
            keywords: Keywords to search for
            max_items: Maximum items to return
            
        Returns:
            List of code path evidence
        """
        evidence = []
        
        for keyword in keywords[:5]:  # Limit keywords
            # Find symbols matching keyword
            for symbol_name, symbols in self.resolver.index.definitions.items():
                if keyword in symbol_name.lower():
                    for symbol in symbols[:3]:  # Limit per symbol
                        ev = CodeEvidence(
                            evidence_type="code_path",
                            location=f"{symbol.file}:{symbol.location.line}",
                            description=f"Symbol '{symbol_name}' ({symbol.kind}) matches keyword '{keyword}'",
                            relevance_score=0.8,
                            metadata={
                                "symbol_name": symbol_name,
                                "symbol_kind": symbol.kind,
                                "keyword": keyword,
                            },
                        )
                        evidence.append(ev)
                        
                        if len(evidence) >= max_items:
                            return evidence
        
        return evidence
    
    def _collect_error_locations(
        self,
        keywords: list[str],
        max_items: int,
    ) -> list[CodeEvidence]:
        """Collect error locations (raise, assert, logging.error).
        
        Args:
            keywords: Keywords to search for
            max_items: Maximum items to return
            
        Returns:
            List of error location evidence
        """
        evidence = []
        
        # Search for error-related patterns in all Python files
        for py_file in self.workspace_path.rglob("*.py"):
            try:
                source = py_file.read_text(encoding="utf-8")
            except Exception:
                continue
            
            # Look for raise statements
            if "raise" in source.lower():
                tree = self.parser.parse(bytes(source, "utf-8"))
                nodes = self._find_raise_nodes(tree.root_node, source, str(py_file))
                
                for node, line_num in nodes:
                    # Check if any keyword is nearby
                    for kw in keywords:
                        if kw in source[node.start_byte:node.end_byte].lower():
                            rel_path = str(py_file.relative_to(self.workspace_path))
                            ev = CodeEvidence(
                                evidence_type="error_location",
                                location=f"{rel_path}:{line_num}",
                                description=f"Raise statement with keyword '{kw}'",
                                relevance_score=0.7,
                                content=source[node.start_byte:node.end_byte].strip(),
                                metadata={"keyword": kw},
                            )
                            evidence.append(ev)
                            
                            if len(evidence) >= max_items:
                                return evidence
        
        return evidence
    
    def _find_raise_nodes(
        self,
        node: Node,
        source: str,
        file: str,
    ) -> list[tuple[Node, int]]:
        """Find raise statement nodes."""
        raises = []
        
        if node.type == "raise_statement":
            line_num = node.start_point[0] + 1
            raises.append((node, line_num))
        
        for child in node.children:
            raises.extend(self._find_raise_nodes(child, source, file))
        
        return raises
    
    def _collect_relevant_files(
        self,
        keywords: list[str],
        max_items: int,
    ) -> list[CodeEvidence]:
        """Collect relevant files based on keywords.
        
        Args:
            keywords: Keywords to search for
            max_items: Maximum items to return
            
        Returns:
            List of relevant file evidence
        """
        evidence = []
        seen_files = set()
        
        for keyword in keywords:
            # Search file names
            for py_file in self.workspace_path.rglob(f"*{keyword}*.py"):
                if py_file in seen_files:
                    continue
                seen_files.add(py_file)
                
                rel_path = str(py_file.relative_to(self.workspace_path))
                ev = CodeEvidence(
                    evidence_type="relevant_file",
                    location=rel_path,
                    description=f"File name contains keyword '{keyword}'",
                    relevance_score=0.6,
                    metadata={"keyword": keyword},
                )
                evidence.append(ev)
                
                if len(evidence) >= max_items:
                    return evidence
        
        return evidence
    
    def collect_for_function(
        self,
        function_name: str,
    ) -> list[CodeEvidence]:
        """Collect evidence for a specific function.
        
        Args:
            function_name: Name of the function
            
        Returns:
            List of CodeEvidence objects
        """
        evidence = []
        
        # Find function definition
        defs = self.resolver.find_definition(function_name)
        
        for defn in defs:
            ev = CodeEvidence(
                evidence_type="code_path",
                location=f"{defn.file}:{defn.location.line}",
                description=f"Function '{function_name}' definition",
                relevance_score=0.9,
                metadata={
                    "function_name": function_name,
                    "symbol_kind": "function",
                },
            )
            evidence.append(ev)
        
        # Find all references
        refs = self.resolver.find_references(function_name)
        
        for ref in refs[:20]:  # Limit references
            ev = CodeEvidence(
                evidence_type="code_path",
                location=f"{ref.file}:{ref.line}",
                description=f"Reference to '{function_name}'",
                relevance_score=0.5,
                metadata={"function_name": function_name},
            )
            evidence.append(ev)
        
        return evidence
    
    def get_evidence_summary(self, evidence_list: list[CodeEvidence]) -> dict:
        """Get summary of collected evidence.
        
        Args:
            evidence_list: List of evidence
            
        Returns:
            Summary dictionary
        """
        by_type = {}
        for ev in evidence_list:
            if ev.evidence_type not in by_type:
                by_type[ev.evidence_type] = []
            by_type[ev.evidence_type].append(ev)
        
        return {
            "total_evidence": len(evidence_list),
            "by_type": {k: len(v) for k, v in by_type.items()},
            "avg_relevance": sum(e.relevance_score for e in evidence_list) / len(evidence_list) if evidence_list else 0,
            "top_evidence": [e.to_dict() for e in evidence_list[:5]],
        }

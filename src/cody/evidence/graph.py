"""Evidence graph for connecting and proving root cause."""

from dataclasses import dataclass, field
from typing import Optional
import uuid


@dataclass(frozen=True)
class EvidenceNode:
    """A node in the evidence graph."""
    id: str
    evidence_type: str  # "code", "git", "test", "symptom"
    description: str
    data: dict
    confidence: float  # 0.0 to 1.0
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "evidence_type": self.evidence_type,
            "description": self.description,
            "data": self.data,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class EvidenceEdge:
    """An edge connecting evidence nodes."""
    source: str  # Node ID
    target: str  # Node ID
    relationship: str  # "causes", "related_to", "precedes", "proves"
    strength: float  # 0.0 to 1.0
    
    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "target": self.target,
            "relationship": self.relationship,
            "strength": self.strength,
        }


@dataclass
class Proof:
    """A proof connecting evidence to root cause."""
    root_cause: str
    confidence: float
    evidence_chain: list[str]  # Node IDs
    reasoning: str
    alternative_causes: list[dict] = field(default_factory=list)
    
    def to_dict(self) -> dict:
        return {
            "root_cause": self.root_cause,
            "confidence": self.confidence,
            "evidence_chain": self.evidence_chain,
            "reasoning": self.reasoning,
            "alternative_causes": self.alternative_causes,
        }


class EvidenceGraph:
    """Graph connecting all evidence for root cause analysis.
    
    Usage:
        graph = EvidenceGraph()
        graph.add_code_evidence(...)
        graph.add_git_evidence(...)
        graph.add_test_evidence(...)
        proof = graph.build_proof()
    """
    
    def __init__(self):
        self.nodes: dict[str, EvidenceNode] = {}
        self.edges: list[EvidenceEdge] = []
        self.symptom_node_id: Optional[str] = None
        self.root_cause_node_id: Optional[str] = None
    
    def add_code_evidence(
        self,
        description: str,
        location: str,
        content: str,
        confidence: float,
    ) -> str:
        """Add code evidence to the graph.
        
        Args:
            description: Description of the evidence
            location: File:line location
            content: Code content
            confidence: Confidence score
            
        Returns:
            Node ID
        """
        node_id = f"code_{uuid.uuid4().hex[:8]}"
        node = EvidenceNode(
            id=node_id,
            evidence_type="code",
            description=description,
            data={"location": location, "content": content[:500]},
            confidence=confidence,
        )
        self.nodes[node_id] = node
        return node_id
    
    def add_git_evidence(
        self,
        commit_hash: str,
        author: str,
        message: str,
        files: list[str],
        confidence: float,
    ) -> str:
        """Add git evidence to the graph.
        
        Args:
            commit_hash: Commit hash
            author: Author name
            message: Commit message
            files: Files changed
            confidence: Confidence score
            
        Returns:
            Node ID
        """
        node_id = f"git_{uuid.uuid4().hex[:8]}"
        node = EvidenceNode(
            id=node_id,
            evidence_type="git",
            description=f"Commit {commit_hash[:8]} by {author}",
            data={
                "commit_hash": commit_hash,
                "author": author,
                "message": message,
                "files": files,
            },
            confidence=confidence,
        )
        self.nodes[node_id] = node
        return node_id
    
    def add_test_evidence(
        self,
        test_name: str,
        status: str,
        output: str,
        confidence: float,
    ) -> str:
        """Add test evidence to the graph.
        
        Args:
            test_name: Test name
            status: Test status
            output: Test output
            confidence: Confidence score
            
        Returns:
            Node ID
        """
        node_id = f"test_{uuid.uuid4().hex[:8]}"
        node = EvidenceNode(
            id=node_id,
            evidence_type="test",
            description=f"Test {test_name} {status}",
            data={
                "test_name": test_name,
                "status": status,
                "output": output[:500],
            },
            confidence=confidence,
        )
        self.nodes[node_id] = node
        return node_id
    
    def add_symptom(
        self,
        symptom: str,
    ) -> str:
        """Add symptom node to the graph.
        
        Args:
            symptom: Symptom description
            
        Returns:
            Node ID
        """
        node_id = f"symptom_{uuid.uuid4().hex[:8]}"
        node = EvidenceNode(
            id=node_id,
            evidence_type="symptom",
            description=symptom,
            data={},
            confidence=1.0,
        )
        self.nodes[node_id] = node
        self.symptom_node_id = node_id
        return node_id
    
    def connect_nodes(
        self,
        source: str,
        target: str,
        relationship: str,
        strength: float,
    ) -> None:
        """Connect two nodes with an edge.
        
        Args:
            source: Source node ID
            target: Target node ID
            relationship: Relationship type
            strength: Edge strength
        """
        edge = EvidenceEdge(
            source=source,
            target=target,
            relationship=relationship,
            strength=strength,
        )
        self.edges.append(edge)
    
    def build_proof(self) -> Optional[Proof]:
        """Build a proof connecting evidence to root cause.
        
        Returns:
            Proof object or None if not enough evidence
        """
        if len(self.nodes) < 2:
            return None
        
        # Find the most likely root cause
        root_cause = self._find_most_likely_cause()
        
        if not root_cause:
            return None
        
        # Build evidence chain
        evidence_chain = self._build_evidence_chain(root_cause[0])
        
        # Calculate confidence
        confidence = self._calculate_confidence(evidence_chain)
        
        # Generate reasoning
        reasoning = self._generate_reasoning(root_cause, evidence_chain)
        
        # Find alternative causes
        alternatives = self._find_alternative_causes(root_cause)
        
        return Proof(
            root_cause=root_cause[1],
            confidence=confidence,
            evidence_chain=evidence_chain,
            reasoning=reasoning,
            alternative_causes=alternatives,
        )
    
    def _find_most_likely_cause(self) -> Optional[tuple[str, str]]:
        """Find the most likely root cause node.
        
        Returns:
            Tuple of (node_id, description) or None
        """
        # Score each node based on evidence type and connections
        scores = {}
        
        for node_id, node in self.nodes.items():
            score = node.confidence
            
            # Git evidence about recent changes is strong
            if node.evidence_type == "git":
                score += 0.2
            
            # Failed tests are strong evidence
            if node.evidence_type == "test":
                if node.data.get("status") == "failed":
                    score += 0.3
            
            # Count incoming edges
            incoming = sum(1 for e in self.edges if e.target == node_id)
            score += incoming * 0.1
            
            scores[node_id] = (score, node.description)
        
        if not scores:
            return None
        
        # Return highest scoring node
        best_id = max(scores.keys(), key=lambda k: scores[k][0])
        return (best_id, scores[best_id][1])
    
    def _build_evidence_chain(self, root_cause_id: str) -> list[str]:
        """Build chain of evidence leading to root cause.
        
        Args:
            root_cause_id: Root cause node ID
            
        Returns:
            List of node IDs in the chain
        """
        chain = [root_cause_id]
        current = root_cause_id
        
        # Follow edges backwards
        while True:
            incoming = [e for e in self.edges if e.target == current]
            
            if not incoming:
                break
            
            # Take strongest edge
            best = max(incoming, key=lambda e: e.strength)
            chain.append(best.source)
            current = best.source
            
            # Limit chain length
            if len(chain) >= 10:
                break
        
        # Add symptom at the end if available
        if self.symptom_node_id and self.symptom_node_id not in chain:
            chain.append(self.symptom_node_id)
        
        return list(reversed(chain))
    
    def _calculate_confidence(self, evidence_chain: list[str]) -> float:
        """Calculate confidence in the proof.
        
        Args:
            evidence_chain: List of node IDs
            
        Returns:
            Confidence score 0.0 to 1.0
        """
        if not evidence_chain:
            return 0.0
        
        # Average confidence of nodes in chain
        confidences = [
            self.nodes[nid].confidence
            for nid in evidence_chain
            if nid in self.nodes
        ]
        
        if not confidences:
            return 0.0
        
        base_confidence = sum(confidences) / len(confidences)
        
        # Bonus for longer chains (more evidence)
        length_bonus = min(len(evidence_chain) * 0.05, 0.2)
        
        # Bonus for multiple evidence types
        types = set(self.nodes[nid].evidence_type for nid in evidence_chain if nid in self.nodes)
        type_bonus = min(len(types) * 0.1, 0.3)
        
        return min(base_confidence + length_bonus + type_bonus, 1.0)
    
    def _generate_reasoning(
        self,
        root_cause: tuple[str, str],
        evidence_chain: list[str],
    ) -> str:
        """Generate reasoning for the proof.
        
        Args:
            root_cause: Root cause tuple
            evidence_chain: Evidence chain
            
        Returns:
            Reasoning string
        """
        parts = []
        
        # Describe root cause
        parts.append(f"Root cause: {root_cause[1]}")
        
        # Describe evidence
        for node_id in evidence_chain[:5]:  # Limit
            if node_id in self.nodes:
                node = self.nodes[node_id]
                parts.append(f"- {node.evidence_type}: {node.description}")
        
        return "\n".join(parts)
    
    def _find_alternative_causes(
        self,
        root_cause: tuple[str, str],
    ) -> list[dict]:
        """Find alternative possible causes.
        
        Args:
            root_cause: Primary root cause
            
        Returns:
            List of alternative cause dicts
        """
        alternatives = []
        
        # Find other high-confidence nodes
        for node_id, node in self.nodes.items():
            if node_id != root_cause[0] and node.confidence > 0.6:
                alternatives.append({
                    "cause": node.description,
                    "confidence": node.confidence,
                    "evidence_type": node.evidence_type,
                })
        
        # Sort by confidence and limit
        alternatives.sort(key=lambda a: -a["confidence"])
        return alternatives[:3]
    
    def get_graph_summary(self) -> dict:
        """Get summary of the evidence graph.
        
        Returns:
            Summary dictionary
        """
        by_type = {}
        for node in self.nodes.values():
            if node.evidence_type not in by_type:
                by_type[node.evidence_type] = 0
            by_type[node.evidence_type] += 1
        
        return {
            "total_nodes": len(self.nodes),
            "total_edges": len(self.edges),
            "by_type": by_type,
            "has_symptom": self.symptom_node_id is not None,
            "has_proof": self._find_most_likely_cause() is not None,
        }
    
    def to_dict(self) -> dict:
        """Serialize graph to dictionary.
        
        Returns:
            Dictionary representation
        """
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "symptom_node": self.symptom_node_id,
            "root_cause_node": self.root_cause_node_id,
        }

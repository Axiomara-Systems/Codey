"""Evidence collection for bug investigation.

This module provides:
- Evidence collector for gathering code paths
- Git evidence for finding introducing commits
- Test evidence for running related tests
- Evidence graph for connecting all evidence

Usage:
    from cody.evidence import EvidenceCollector, EvidenceGraph
    
    collector = EvidenceCollector("/path/to/codebase")
    evidence = collector.collect("crash in offline mode")
    
    graph = EvidenceGraph()
    graph.add_evidence(evidence)
    graph.build_proof()
"""

from .collector import EvidenceCollector, CodeEvidence
from .git_evidence import GitEvidenceCollector, CommitEvidence
from .test_runner import TestEvidenceCollector, TestEvidence
from .graph import EvidenceGraph, EvidenceNode, Proof

__all__ = [
    "EvidenceCollector",
    "CodeEvidence",
    "GitEvidenceCollector",
    "CommitEvidence",
    "TestEvidenceCollector",
    "TestEvidence",
    "EvidenceGraph",
    "EvidenceNode",
    "Proof",
]

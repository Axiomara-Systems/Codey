"""Patch generation and execution for Codey Slice 7.

This module provides:
- Patch generation from fix plans
- Safe file write with boundary enforcement
- Patch application in workspace
- Verification command execution

Slice 7: Write capability is bounded and supervised.
"""

from .patches import PatchGenerator, PatchExecutor, PatchOperation
from .verification import VerificationRunner, VerificationResult

__all__ = [
    "PatchGenerator",
    "PatchExecutor",
    "PatchOperation",
    "VerificationRunner",
    "VerificationResult",
]

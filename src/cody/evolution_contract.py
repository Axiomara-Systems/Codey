"""Evolution Contract enforcement for Codey tasks.

This module ensures all Codey tasks comply with the Orty Evolution Contract:
- User precedence (user instructions > Orty preferences)
- Safe evolution (propose don't apply, atomic changes)
- Testing requirements (tests must pass)
- Security (no secrets, least privilege)
- Audit trail (all changes logged)

Reference: /home/ortluk/ortluk-hub/orty/Orty/EvolutionContract.md
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import logging


logger = logging.getLogger(__name__)


class EvolutionMode(Enum):
    """Evolution modes from the contract."""
    ADVISORY = "mode_0"  # Default: propose only, human applies
    ASSISTED_PR = "mode_1"  # Create PR, cannot merge
    AUTONOMOUS_PR = "mode_2"  # Iterate on PR until CI passes
    LIMITED_AUTO_MERGE = "mode_3"  # Auto-merge pre-approved categories only


class ContractViolation(Enum):
    """Types of contract violations."""
    USER_CONSTRAINT = "user_constraint_violation"
    SAFETY = "safety_violation"
    SECURITY = "security_violation"
    TESTING = "testing_violation"
    AUDIT = "audit_violation"
    ARCHITECTURE = "architecture_violation"
    ATOMIC = "atomic_change_violation"
    SLICE_PLAN = "slice_plan_violation"  # Must follow sliced plan format
    INCOMPLETE_ANALYSIS = "incomplete_analysis_violation"  # MUST trace full context


@dataclass
class ContractCompliance:
    """Contract compliance check result."""
    compliant: bool
    mode: EvolutionMode = EvolutionMode.ADVISORY
    violations: list[ContractViolation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    gates_passed: dict[str, bool] = field(default_factory=dict)
    rollback_plan: str | None = None
    
    def to_dict(self) -> dict:
        return {
            "compliant": self.compliant,
            "mode": self.mode.value,
            "violations": [v.value for v in self.violations],
            "warnings": self.warnings,
            "gates_passed": self.gates_passed,
            "rollback_plan": self.rollback_plan,
        }


class EvolutionContract:
    """Enforces the Orty Evolution Contract for all code changes.
    
    Contract sections:
    - §1 User Precedence Rules
    - §2 Self-Evolution Rules
    - §3 Testing and Reliability Rules
    - §4 Security Rules
    - §5 Audit and Change Ledger
    """
    
    def __init__(
        self,
        user_constraints: list[str] | None = None,
        evolution_mode: EvolutionMode = EvolutionMode.ADVISORY,
        allowed_categories: list[str] | None = None,
        current_slice: int | None = None,
        slice_plan: dict | None = None,
    ):
        """Initialize contract enforcement.
        
        Args:
            user_constraints: User's hard constraints (e.g., "no cloud calls")
            evolution_mode: Current evolution mode (default: advisory)
            allowed_categories: Categories allowed for auto-merge (mode 3 only)
            current_slice: Current slice number being worked on
            slice_plan: The approved slice plan with goal, build, tests, exit criteria
        """
        self.user_constraints = user_constraints or []
        self.evolution_mode = evolution_mode
        self.allowed_categories = allowed_categories or ["docs", "formatting"]
        self.current_slice = current_slice
        self.slice_plan = slice_plan or {}
        
        # Architecture invariants (must not be violated)
        self.architecture_invariants = [
            "API layer does not contain business logic",
            "Managers orchestrate, repositories persist",
            "Storage access is behind an interface",
            "LLM providers are pluggable behind an interface",
            "Configuration via environment/settings layer",
        ]
        
        # Slice gates (must be green before advancing)
        self.slice_gates = {
            "tests_green": False,
            "goal_achieved": False,
            "exit_criteria_met": False,
            "operator_checkpoint_cleared": False,
        }
    
    def check_compliance(
        self,
        task_type: str,
        task_payload: dict,
        proposed_changes: dict | None = None,
    ) -> ContractCompliance:
        """Check if a task/compliance with the Evolution Contract.
        
        Args:
            task_type: Type of task (bug_report, feature_request, etc.)
            task_payload: Task payload with requirements, constraints
            proposed_changes: Optional dict of proposed code changes
            
        Returns:
            ContractCompliance result
        """
        compliance = ContractCompliance(
            compliant=True,
            mode=self.evolution_mode,
        )
        
        # Check all contract sections
        self._check_user_precedence(task_payload, compliance)
        self._check_evolution_rules(task_type, proposed_changes, compliance)
        self._check_testing_rules(task_type, task_payload, proposed_changes, compliance)
        self._check_security_rules(task_payload, proposed_changes, compliance)
        self._check_audit_rules(task_payload, compliance)
        self._check_slice_plan_rules(task_type, task_payload, compliance)
        self._check_complete_analysis(task_type, task_payload, proposed_changes, compliance)
        
        # Run non-negotiable gates
        self._run_gates(proposed_changes, compliance)
        
        compliance.compliant = len(compliance.violations) == 0
        return compliance
    
    def _check_user_precedence(
        self,
        task_payload: dict,
        compliance: ContractCompliance,
    ) -> None:
        """§1 User Precedence Rules."""
        # Check task doesn't violate user constraints
        task_constraints = task_payload.get("constraints", [])
        
        for constraint in self.user_constraints:
            constraint_lower = constraint.lower()
            
            # Check if task violates constraint
            if "no cloud" in constraint_lower or "local only" in constraint_lower:
                if any(
                    kw in str(task_payload).lower()
                    for kw in ["cloud", "aws", "gcp", "azure", "external api"]
                ):
                    compliance.violations.append(
                        ContractViolation.USER_CONSTRAINT
                    )
                    compliance.warnings.append(
                        f"Task may violate user constraint: {constraint}"
                    )
    
    def _check_evolution_rules(
        self,
        task_type: str,
        proposed_changes: dict | None,
        compliance: ContractCompliance,
    ) -> None:
        """§2 Self-Evolution Rules."""
        # Mode 0 (Advisory) is default - no special checks
        # Mode 3 (Auto-merge) requires pre-approved category
        if self.evolution_mode == EvolutionMode.LIMITED_AUTO_MERGE:
            category = task_payload.get("category", "general")
            if category not in self.allowed_categories:
                compliance.violations.append(
                    ContractViolation.SAFETY
                )
                compliance.warnings.append(
                    f"Auto-merge not allowed for category: {category}"
                )
        
        # Check atomic changes (no "rewrite everything")
        if proposed_changes:
            change_size = proposed_changes.get("diff_size", 0)
            if change_size > 500:  # More than 500 lines
                compliance.warnings.append(
                    "Large change detected. Consider breaking into smaller PRs."
                )
    
    def _check_testing_rules(
        self,
        task_type: str,
        task_payload: dict,
        proposed_changes: dict | None,
        compliance: ContractCompliance,
    ) -> None:
        """§3 Testing and Reliability Rules."""
        # New subsystems require tests
        if task_type in ["feature_implementation", "new_project"]:
            has_tests = task_payload.get("has_tests", False)
            if not has_tests:
                compliance.violations.append(
                    ContractViolation.TESTING
                )
                compliance.warnings.append(
                    "New features/subsystems require unit tests"
                )
        
        # Check test gate
        if proposed_changes:
            tests_pass = proposed_changes.get("tests_pass", True)
            if not tests_pass:
                compliance.violations.append(
                    ContractViolation.TESTING
                )
                compliance.warnings.append(
                    "Tests must pass before merge"
                )
    
    def _check_security_rules(
        self,
        task_payload: dict,
        proposed_changes: dict | None,
        compliance: ContractCompliance,
    ) -> None:
        """§4 Security Rules."""
        # Check for secrets in proposed changes
        if proposed_changes:
            diff = proposed_changes.get("diff", "")
            secret_patterns = [
                "api_key",
                "api_key",
                "password",
                "secret",
                "token",
                "credential",
            ]
            
            for pattern in secret_patterns:
                if pattern.lower() in diff.lower():
                    # Check if it's actually a secret value (not just variable name)
                    if "=" in diff and pattern.lower() in diff.lower():
                        compliance.violations.append(
                            ContractViolation.SECURITY
                        )
                        compliance.warnings.append(
                            f"Potential secret detected: {pattern}"
                        )
    
    def _check_audit_rules(
        self,
        task_payload: dict,
        compliance: ContractCompliance,
    ) -> None:
        """§5 Audit and Change Ledger."""
        # All changes must have rollback plan
        if not task_payload.get("rollback_plan"):
            compliance.warnings.append(
                "Rollback plan recommended for traceability"
            )
    
    def _check_slice_plan_rules(
        self,
        task_type: str,
        task_payload: dict,
        compliance: ContractCompliance,
    ) -> None:
        """Enforce sliced project plan format."""
        # Check if task is within current slice scope
        if self.slice_plan:
            slice_scope = self.slice_plan.get("scope", [])
            task_scope = task_payload.get("scope", "")
            
            # Task should align with slice goal
            if task_scope and slice_scope:
                if task_scope not in slice_scope:
                    compliance.warnings.append(
                        f"Task scope '{task_scope}' may be outside current slice scope"
                    )
            
            # Check slice gate status
            if not self.slice_gates.get("tests_green", False):
                compliance.violations.append(
                    ContractViolation.SLICE_PLAN
                )
                compliance.warnings.append(
                    "Current slice tests not green - must fix before advancing"
                )
            
            # Check if operator checkpoint needed
            checkpoint = self.slice_plan.get("checkpoint_after_slice")
            if self.current_slice and checkpoint and self.current_slice >= checkpoint:
                if not self.slice_gates.get("operator_checkpoint_cleared", False):
                    compliance.violations.append(
                        ContractViolation.SLICE_PLAN
                    )
                    compliance.warnings.append(
                        f"Operator checkpoint {checkpoint} required before continuing"
                    )
    
    def _check_complete_analysis(
        self,
        task_type: str,
        task_payload: dict,
        proposed_changes: dict | None,
        compliance: ContractCompliance,
    ) -> None:
        """CRITICAL: Agents MUST trace full context before changes.
        
        This is non-negotiable:
        - If understanding requires 1M lines, trace 1M lines
        - No shortcuts, no "likely subsystems" without proof
        - No changes without complete context
        """
        # For bug reports, check if tracing was done
        if task_type == "bug_report":
            triage_artifact = task_payload.get("triage_artifact", {})
            tracing_plan = triage_artifact.get("tracing_plan")
            confidence = triage_artifact.get("confidence", 0)
            
            # If confidence is low, tracing plan MUST exist and be executed
            if confidence < 0.75 and not tracing_plan:
                compliance.violations.append(
                    ContractViolation.INCOMPLETE_ANALYSIS
                )
                compliance.warnings.append(
                    "⚠️ CRITICAL: Low confidence bug MUST have explicit tracing plan. "
                    "No changes allowed without complete analysis."
                )
            
            # Check if tracing was actually performed
            if tracing_plan and tracing_plan.get("requires_investigation"):
                steps_executed = tracing_plan.get("steps_executed", 0)
                total_steps = tracing_plan.get("total_steps", 0)
                
                if steps_executed < total_steps:
                    compliance.violations.append(
                        ContractViolation.INCOMPLETE_ANALYSIS
                    )
                    compliance.warnings.append(
                        f"⚠️ CRITICAL: Tracing plan incomplete. "
                        f"Executed {steps_executed}/{total_steps} steps. "
                        "MUST complete full tracing before changes."
                    )
        
        # For any task type, check if workspace context was gathered
        workspace_ref = task_payload.get("workspace_ref")
        if workspace_ref:
            # Agent MUST inspect workspace before changes
            workspace_inspected = task_payload.get("workspace_inspected", False)
            if not workspace_inspected and proposed_changes:
                compliance.violations.append(
                    ContractViolation.INCOMPLETE_ANALYSIS
                )
                compliance.warnings.append(
                    "⚠️ CRITICAL: Workspace not inspected before proposing changes. "
                    "MUST understand full context before modifications."
                )
    
    def _run_gates(
        self,
        proposed_changes: dict | None,
        compliance: ContractCompliance,
    ) -> None:
        """Run non-negotiable gates (§2.3)."""
        if not proposed_changes:
            return
        
        gates = {
            "tests_pass": proposed_changes.get("tests_pass", True),
            "lint_pass": proposed_changes.get("lint_pass", True),
            "no_secrets": proposed_changes.get("no_secrets", True),
            "migration_documented": proposed_changes.get(
                "migration_documented", True
            ),
            "rollback_exists": bool(proposed_changes.get("rollback_plan")),
        }
        
        compliance.gates_passed = gates
        
        # Mark violations for failed gates
        for gate, passed in gates.items():
            if not passed:
                if gate == "no_secrets":
                    compliance.violations.append(
                        ContractViolation.SECURITY
                    )
                else:
                    compliance.violations.append(
                        ContractViolation.TESTING
                    )
    
    def can_auto_merge(self, task_type: str, category: str) -> bool:
        """Check if task can be auto-merged.
        
        Args:
            task_type: Type of task
            category: Change category (docs, feature, refactor, etc.)
            
        Returns:
            True if auto-merge is allowed
        """
        if self.evolution_mode != EvolutionMode.LIMITED_AUTO_MERGE:
            return False
        
        return category in self.allowed_categories
    
    def get_required_approvals(self, task_type: str) -> int:
        """Get number of approvals required for merge.
        
        Args:
            task_type: Type of task
            
        Returns:
            Number of human approvals required
        """
        if self.evolution_mode == EvolutionMode.ADVISORY:
            return 1  # Human must apply changes
        
        if self.evolution_mode == EvolutionMode.LIMITED_AUTO_MERGE:
            return 0  # Auto-merge for pre-approved
        
        return 1  # PR requires review


# Global contract instance
_contract: EvolutionContract | None = None


def get_contract() -> EvolutionContract:
    """Get global contract instance."""
    global _contract
    if _contract is None:
        _contract = EvolutionContract()
    return _contract


def set_contract(contract: EvolutionContract) -> None:
    """Set global contract instance."""
    global _contract
    _contract = contract


def check_task_compliance(
    task_type: str,
    task_payload: dict,
    proposed_changes: dict | None = None,
) -> ContractCompliance:
    """Check task compliance with Evolution Contract.
    
    Args:
        task_type: Type of task
        task_payload: Task payload
        proposed_changes: Optional proposed changes
        
    Returns:
        ContractCompliance result
    """
    return get_contract().check_compliance(
        task_type,
        task_payload,
        proposed_changes,
    )

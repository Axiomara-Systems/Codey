"""Supervised fix planning helpers for Codey Slice 6.

All plans must comply with the Orty Evolution Contract:
- §1 User Precedence
- §2 Self-Evolution Rules  
- §3 Testing Requirements
- §4 Security Rules
- §5 Audit Trail
"""

from dataclasses import dataclass, field
import time
import uuid

from .evolution_contract import check_task_compliance, EvolutionMode


@dataclass(frozen=True)
class PlanStep:
    """A single step in a fix plan."""

    step_number: int
    action: str
    description: str
    target_files: list[str]
    expected_outcome: str
    risk_level: str  # "low", "medium", "high"
    validation_method: str


@dataclass(frozen=True)
class FixPlan:
    """Structured fix plan artifact for supervised engineering work."""

    plan_id: str
    task_id: str
    artifact_type: str
    created_at: int
    updated_at: int
    summary: str
    confidence: float
    likely_root_cause: str
    ordered_steps: list[dict]
    likely_files: list[str]
    likely_tests: list[str]
    risk_notes: list[str]
    estimated_complexity: str  # "trivial", "small", "medium", "large"
    requires_approval: bool
    approval_status: str  # "pending", "approved", "rejected"
    read_only: bool = True
    contract_compliance: dict = field(default_factory=dict)


def create_fix_plan(
    task: dict,
    triage_artifact: dict,
    workspace_context: dict | None = None,
) -> FixPlan:
    """Create a structured fix plan from triage output.

    This is Slice 6: read-only planning with no write capability.
    The plan identifies likely files, tests, and risks but requires
    explicit approval before any write actions.
    """
    now = _now_ms()
    plan_id = uuid.uuid4().hex

    # Extract information from triage
    likely_subsystems = triage_artifact.get("likely_subsystems", [])
    related_files = triage_artifact.get("related_files", [])
    relevant_tests = triage_artifact.get("relevant_tests", [])
    confidence = triage_artifact.get("confidence", 0.5)
    reproduction_plan = triage_artifact.get("reproduction_plan", [])
    evidence_gaps = triage_artifact.get("evidence_gaps", [])
    recommended_next_step = triage_artifact.get("recommended_next_step", "")

    # Build ordered steps based on triage analysis
    ordered_steps = _build_ordered_steps(
        task=task,
        triage_artifact=triage_artifact,
        workspace_context=workspace_context,
    )

    # Assess complexity based on subsystem confidence and file count
    estimated_complexity = _assess_complexity(
        confidence=confidence,
        file_count=len(related_files),
        evidence_gaps=len(evidence_gaps),
    )

    # Build risk notes
    risk_notes = _build_risk_notes(
        subsystems=likely_subsystems,
        complexity=estimated_complexity,
        evidence_gaps=evidence_gaps,
    )

    # Build summary
    top_subsystem = likely_subsystems[0]["label"] if likely_subsystems else "Unknown"
    summary = (
        f"Fix plan for {task.get('title', 'bug report')}. "
        f"Likely root cause in {top_subsystem.lower()}. "
        f"Confidence: {confidence:.0%}. "
        f"Complexity: {estimated_complexity}. "
        f"{len(ordered_steps)} steps to resolution."
    )

    # Infer likely root cause from triage
    likely_root_cause = _infer_root_cause(triage_artifact, task)

    # Check Evolution Contract compliance
    task_type = task.get("task_type", "bug_report")
    task_payload = task.get("task_payload", {})
    compliance = check_task_compliance(
        task_type=task_type,
        task_payload=task_payload,
        proposed_changes=None,  # No changes yet, just planning
    )

    return FixPlan(
        plan_id=plan_id,
        task_id=task["task_id"],
        artifact_type="fix_plan",
        created_at=now,
        updated_at=now,
        summary=summary,
        confidence=confidence,
        likely_root_cause=likely_root_cause,
        ordered_steps=ordered_steps,
        likely_files=related_files[:8],
        likely_tests=relevant_tests[:6],
        risk_notes=risk_notes,
        estimated_complexity=estimated_complexity,
        requires_approval=True,
        approval_status="pending",
        read_only=True,
        contract_compliance=compliance.to_dict(),
    )


def _build_ordered_steps(
    task: dict,
    triage_artifact: dict,
    workspace_context: dict | None = None,
) -> list[dict]:
    """Build ordered steps for the fix plan."""
    steps: list[dict] = []
    step_num = 0

    likely_subsystems = triage_artifact.get("likely_subsystems", [])
    related_files = triage_artifact.get("related_files", [])
    relevant_tests = triage_artifact.get("relevant_tests", [])
    reproduction_plan = triage_artifact.get("reproduction_plan", [])
    top_subsystem_id = likely_subsystems[0]["subsystem_id"] if likely_subsystems else "general_triage"

    # Step 1: Reproduce the issue
    step_num += 1
    steps.append(
        {
            "step_number": step_num,
            "action": "reproduce",
            "description": "Reproduce the reported issue to confirm understanding and establish baseline.",
            "target_files": [],
            "expected_outcome": "Clear reproduction steps with observable failure.",
            "risk_level": "low",
            "validation_method": "Manual verification of reported behavior.",
        }
    )

    # Step 2: Inspect likely files
    if related_files:
        step_num += 1
        steps.append(
            {
                "step_number": step_num,
                "action": "inspect",
                "description": f"Inspect {len(related_files[:5])} likely files for root cause analysis.",
                "target_files": related_files[:5],
                "expected_outcome": "Identify specific code paths responsible for the issue.",
                "risk_level": "low",
                "validation_method": "Code review and static analysis.",
            }
        )

    # Step 3: Review existing tests
    if relevant_tests:
        step_num += 1
        steps.append(
            {
                "step_number": step_num,
                "action": "review_tests",
                "description": f"Review {len(relevant_tests[:4])} relevant tests to understand expected behavior.",
                "target_files": relevant_tests[:4],
                "expected_outcome": "Understand test coverage and identify gaps.",
                "risk_level": "low",
                "validation_method": "Run existing tests to establish baseline.",
            }
        )

    # Step 4: Add reproduction test
    step_num += 1
    steps.append(
        {
            "step_number": step_num,
            "action": "add_test",
            "description": "Create a test that reproduces the reported issue.",
            "target_files": relevant_tests[:1] if relevant_tests else [],
            "expected_outcome": "Failing test that captures the bug.",
            "risk_level": "low",
            "validation_method": "Test fails before fix, passes after.",
        }
    )

    # Step 5: Implement fix (requires approval)
    step_num += 1
    steps.append(
        {
            "step_number": step_num,
            "action": "implement_fix",
            "description": "Implement the fix based on root cause analysis.",
            "target_files": related_files[:3] if related_files else [],
            "expected_outcome": "Code changes that resolve the issue.",
            "risk_level": "medium",
            "validation_method": "All existing tests pass, new test passes.",
        }
    )

    # Step 6: Verify fix
    step_num += 1
    steps.append(
        {
            "step_number": step_num,
            "action": "verify",
            "description": "Verify the fix resolves the issue without regressions.",
            "target_files": related_files[:3] if related_files else [],
            "expected_outcome": "Issue resolved, no new failures.",
            "risk_level": "low",
            "validation_method": "Run full test suite and manual reproduction.",
        }
    )

    return steps


def _assess_complexity(
    confidence: float,
    file_count: int,
    evidence_gaps: int,
) -> str:
    """Assess estimated complexity based on triage signals."""
    # High confidence + few files + few gaps = simple
    if confidence >= 0.7 and file_count <= 3 and evidence_gaps <= 2:
        return "small"
    # Low confidence + many files + many gaps = complex
    if confidence < 0.5 or file_count > 8 or evidence_gaps > 4:
        return "medium"
    # Middle ground
    if confidence >= 0.6 and file_count <= 5:
        return "small"
    return "medium"


def _build_risk_notes(
    subsystems: list[dict],
    complexity: str,
    evidence_gaps: list[str],
) -> list[str]:
    """Build risk notes for the plan."""
    notes: list[str] = []

    top_subsystem = subsystems[0]["label"] if subsystems else "Unknown"

    # Subsystem-specific risks
    if top_subsystem in ("Speech Recognition", "Overlay UI"):
        notes.append("UI timing-sensitive code - changes may have cascading effects.")
    if top_subsystem in ("Local LLM Runtime", "Runtime and Status"):
        notes.append("Core runtime code - thorough testing required before deployment.")
    if top_subsystem in ("Orty Integration", "Bug Reporting"):
        notes.append("Integration code - verify external service contracts remain stable.")

    # Complexity-based risks
    if complexity == "medium":
        notes.append("Medium complexity - consider breaking into smaller changes.")
    if complexity == "large":
        notes.append("Large complexity - recommend phased rollout with monitoring.")

    # Evidence gap risks
    if evidence_gaps:
        notes.append(f"Evidence gaps present ({len(evidence_gaps)}): may need additional investigation.")

    if not notes:
        notes.append("No significant risks identified from triage analysis.")

    return notes


def _infer_root_cause(triage_artifact: dict, task: dict) -> str:
    """Infer likely root cause from triage analysis."""
    likely_subsystems = triage_artifact.get("likely_subsystems", [])
    top_subsystem = likely_subsystems[0] if likely_subsystems else {}
    subsystem_label = top_subsystem.get("label", "Unknown subsystem")

    # Build root cause hypothesis from triage signals
    signals = top_subsystem.get("signals", [])
    if signals:
        signal_summary = ", ".join(signals[:3])
        return f"Issue in {subsystem_label.lower()} indicated by: {signal_summary}."

    return f"Root cause likely in {subsystem_label.lower()} based on bug report analysis."


def _now_ms() -> int:
    return int(time.time() * 1000)

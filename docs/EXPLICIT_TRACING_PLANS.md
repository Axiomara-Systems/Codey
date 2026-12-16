# Explicit Bug Tracing Plans

## Overview

When Codey's confidence in locating a bug is **below 75%**, he MUST generate an **explicit tracing plan**. Vague "unknown subsystem" analysis is NOT acceptable.

## The Rule

```
IF confidence < 75% OR no related files found:
    THEN tracing_plan is REQUIRED
```

## Tracing Plan Structure

```json
{
  "confidence_level": "low",
  "requires_investigation": true,
  "total_steps": 6,
  "steps": [
    {
      "step": 1,
      "action": "trace_subsystem",
      "target": "local_llm_runtime",
      "files_to_check": ["llm.py", "runtime.py"],
      "reason": "Most likely subsystem based on keywords: crash, offline",
      "looking_for": "Code paths related to Local LLM Runtime",
      "expected_outcome": "Identify specific files that handle offline mode"
    },
    ...
  ],
  "summary": "Systematic investigation plan with 6 steps"
}
```

## Required Elements

Every tracing step MUST have:

| Field | Purpose |
|-------|---------|
| `step` | Step number (ordered) |
| `action` | What Codey will do |
| `target` | What he'll trace |
| `files_to_check` | Specific files to examine |
| `reason` | Why this trace is relevant |
| `looking_for` | What evidence he expects |
| `expected_outcome` | What success looks like |

## Tracing Actions

### 1. `trace_subsystem`
Start with most likely subsystem based on keyword analysis.

### 2. `trace_entry_points`
Trace from user actions mentioned in bug report.

### 3. `search_error_patterns`
Search for code that generates errors/crashes mentioned.

### 4. `check_recent_changes`
Look at recent git commits that may have introduced the bug.

### 5. `check_related_tests`
Find and run tests covering affected functionality.

### 6. `isolate_bug`
Create minimal reproduction to narrow down root cause.

## Example Output

### Bug Report
```
Title: "sometimes you crash when you're in offline mode"
Description: "The app crashes randomly when offline"
```

### Triage Result (BEFORE - NOT ACCEPTABLE)
```json
{
  "confidence": 0.50,
  "likely_subsystems": [{"subsystem_id": "general_triage"}],
  "related_files": [],
  "recommended_next_step": "Review the report"
}
```

### Triage Result (AFTER - REQUIRED)
```json
{
  "confidence": 0.50,
  "likely_subsystems": [{"subsystem_id": "local_llm_runtime"}],
  "related_files": [],
  "tracing_plan": {
    "confidence_level": "low",
    "requires_investigation": true,
    "total_steps": 5,
    "steps": [
      {
        "step": 1,
        "action": "trace_subsystem",
        "target": "local_llm_runtime",
        "files_to_check": ["llm.py", "runtime.py", "ollama.py"],
        "reason": "Most likely subsystem based on keywords: crash, offline",
        "looking_for": "Code paths related to offline mode handling",
        "expected_outcome": "Identify files that handle offline LLM requests"
      },
      {
        "step": 2,
        "action": "search_error_patterns",
        "target": ["crash"],
        "files_to_check": [],
        "reason": "Search for crash-related code",
        "looking_for": "Exception handling, error logging",
        "expected_outcome": "Locate crash source"
      },
      {
        "step": 3,
        "action": "check_recent_changes",
        "target": "git_log",
        "files_to_check": [],
        "reason": "Bugs often introduced in recent changes",
        "looking_for": "Recent commits modifying offline handling",
        "expected_outcome": "Identify introducing commit"
      },
      {
        "step": 4,
        "action": "check_related_tests",
        "target": "test_files",
        "files_to_check": [],
        "reason": "Tests document expected behavior",
        "looking_for": "Offline mode tests",
        "expected_outcome": "Run tests to confirm bug"
      },
      {
        "step": 5,
        "action": "isolate_bug",
        "target": "minimal_reproduction",
        "files_to_check": [],
        "reason": "Isolate minimal reproduction",
        "looking_for": "Minimal code path that crashes",
        "expected_outcome": "Reproducible test case"
      }
    ]
  }
}
```

## Implementation

### In Triage Function

```python
def triage_bug_report(task, ...):
    ...
    confidence = _compute_confidence(...)
    
    # CRITICAL: Generate tracing plan if confidence low
    tracing_plan = None
    if confidence < 0.75 or not related_files:
        tracing_plan = _generate_tracing_plan(
            normalized=normalized,
            top_candidates=top_candidates,
            workspace_context=workspace_context,
            evidence_gaps=evidence_gaps,
        )
    
    return {
        ...
        "tracing_plan": tracing_plan,  # REQUIRED when confidence < 75%
    }
```

### Plan Generation Logic

```python
def _generate_tracing_plan(...):
    # 1. Extract symptoms from bug report
    symptoms = _extract_symptoms(title, description)
    
    # 2. Build ordered tracing steps
    tracing_steps = []
    
    # Step 1: Most likely subsystem
    if top_candidates:
        tracing_steps.append({...})
    
    # Step 2: Entry points
    if symptoms.get("entry_points"):
        tracing_steps.append({...})
    
    # Step 3: Error patterns
    if symptoms.get("error_patterns"):
        tracing_steps.append({...})
    
    # Step 4-6: Standard investigation
    tracing_steps.append(check_recent_changes)
    tracing_steps.append(check_related_tests)
    tracing_steps.append(isolate_bug)
    
    return {
        "confidence_level": "low",
        "requires_investigation": True,
        "steps": tracing_steps,
    }
```

## Enforcement

### Contract Compliance Check

```python
from cody.evolution_contract import check_task_compliance

compliance = check_task_compliance(
    task_type="bug_report",
    task_payload=task_payload,
)

# Check if tracing plan required
if triage.confidence < 0.75 and not triage.tracing_plan:
    compliance.violations.append(TRACING_PLAN_MISSING)
    compliance.warnings.append(
        "Low confidence bug MUST have explicit tracing plan"
    )
```

### User Review

When presenting triage to user:

```
Bug Triage Result
=================
Confidence: 50% (LOW)
Subsystem: Local LLM Runtime (likely)

⚠️  Low confidence - Investigation required

Tracing Plan (5 steps):
1. trace_subsystem: local_llm_runtime
   Files: llm.py, runtime.py, ollama.py
   Looking for: Offline mode handling code

2. search_error_patterns: crash
   Looking for: Exception handling code

3. check_recent_changes: git_log
   Looking for: Recent commits

4. check_related_tests: test_files
   Looking for: Offline mode tests

5. isolate_bug: minimal_reproduction
   Looking for: Minimal repro case

Approve this tracing plan? [yes/no]
```

## Benefits

### For Users
- ✅ Clear visibility into Codey's investigation process
- ✅ Can approve/reject tracing approach
- ✅ Understands what Codey is doing and why

### For Codey
- ✅ Structured approach to debugging
- ✅ No vague "unknown subsystem" cop-outs
- ✅ Systematic investigation methodology

### For Audit Trail
- ✅ Tracing plan logged
- ✅ Can compare plan vs actual findings
- ✅ Improves future triage accuracy

## Summary

**NO MORE VAGUE TRIAGE!**

When Codey doesn't know where a bug is:
1. Admit low confidence
2. Generate EXPLICIT tracing plan
3. State WHAT he'll trace and in WHAT ORDER
4. Explain WHY each trace is relevant
5. Describe WHAT evidence he's looking for

**This is now enforced by the Evolution Contract!**

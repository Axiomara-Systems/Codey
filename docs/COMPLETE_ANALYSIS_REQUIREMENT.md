# Complete Analysis Requirement

## CRITICAL CONTRACT REQUIREMENT

**ANY AGENT THAT TOUCHES CODE IN THE ORTY ECOSYSTEM MUST FULLY UNDERSTAND ALL PARTS.**

This is non-negotiable. If understanding requires tracing 1 million lines of code, the agent MUST trace 1 million lines.

## The Rule

```
BEFORE any code change:
    1. Trace FULL context
    2. Understand ALL affected parts
    3. No shortcuts
    4. No "likely subsystems" without proof
```

## What This Means

### ❌ NOT ACCEPTABLE

```json
{
  "confidence": 0.50,
  "likely_subsystems": [{"subsystem_id": "general_triage"}],
  "recommended_next_step": "Review and fix"
}
```

This is LAZY. Codey is saying "I don't know, but I'll guess."

### ✅ REQUIRED

```json
{
  "confidence": 0.50,
  "tracing_plan": {
    "total_steps": 10,
    "steps": [
      {
        "step": 1,
        "action": "trace_subsystem",
        "target": "local_llm_runtime",
        "files_to_check": ["llm.py", "runtime.py", "ollama.py", "provider.py", ...],
        "reason": "Keywords indicate offline mode crash",
        "looking_for": "All code paths handling offline requests",
        "expected_outcome": "Complete map of offline handling"
      },
      {
        "step": 2,
        "action": "trace_entry_points",
        "target": "user actions mentioned in bug",
        "files_to_check": ["all files calling these functions"],
        "reason": "Bug triggered by specific user actions",
        "looking_for": "Full call chain from entry to failure",
        "expected_outcome": "Complete call graph"
      },
      ...
    ],
    "steps_executed": 0,
    "status": "pending"
  },
  "analysis_status": "INCOMPLETE - tracing required before changes"
}
```

This is HONEST. Codey admits he doesn't know YET, and shows EXACTLY what he'll trace.

## Enforcement

### Contract Violation

```python
from cody.evolution_contract import ContractViolation

# Violation if tracing plan missing for low-confidence bug
if confidence < 0.75 and not tracing_plan:
    violations.append(ContractViolation.INCOMPLETE_ANALYSIS)
    # BLOCKS all changes until tracing complete

# Violation if tracing plan not fully executed
if steps_executed < total_steps:
    violations.append(ContractViolation.INCOMPLETE_ANALYSIS)
    # BLOCKS all changes until tracing complete

# Violation if workspace not inspected
if not workspace_inspected and proposed_changes:
    violations.append(ContractViolation.INCOMPLETE_ANALYSIS)
    # BLOCKS all changes
```

### Gates

**NO changes allowed until:**

```
┌─────────────────────────────────────────┐
│  COMPLETE ANALYSIS GATE                  │
├─────────────────────────────────────────┤
│  ✓ Tracing plan created (if needed)     │
│  ✓ All tracing steps executed           │
│  ✓ Workspace fully inspected            │
│  ✓ Full context understood              │
│  ✓ Root cause identified with proof     │
└─────────────────────────────────────────┘
```

## Example: 1 Million Lines

### Scenario

Bug: "Offline mode crashes randomly"

Codebase:
- Alfred Android app: 500K lines
- Orty server: 200K lines  
- Codey agent: 100K lines
- Dependencies: 200K lines
- **Total: 1 MILLION lines**

### WRONG Approach

```
Codey: "Looks like an offline issue. Probably in llm.py. I'll fix it."
[Changes llm.py without tracing]
Result: Bug not fixed, new bugs introduced
```

### REQUIRED Approach

```
Codey: "This bug could be anywhere in the 1M line codebase.
        I need to trace systematically."

[Tracing Plan - 50 steps]
1. Trace all offline mode entry points (200 files)
2. Trace all LLM provider calls (150 files)
3. Trace all error handling paths (300 files)
4. Trace all network state changes (100 files)
5. Check recent changes in all repos (500 commits)
...
50. Create minimal reproduction

[After tracing 500K lines]
Codey: "Root cause found in offline_handler.py:347
        Race condition between network state and LLM queue.
        Here's the complete call graph proving it."

[Now changes are allowed]
```

## Implementation

### In Triage

```python
def triage_bug_report(task):
    confidence = compute_confidence(...)
    
    if confidence < 0.75:
        # MUST create tracing plan
        tracing_plan = generate_tracing_plan(...)
        
        return {
            "confidence": confidence,
            "tracing_plan": tracing_plan,
            "analysis_status": "INCOMPLETE",
            "changes_allowed": False,  # BLOCKED
        }
    
    # Only if confidence HIGH can we proceed
    return {
        "confidence": confidence,
        "analysis_status": "COMPLETE",
        "changes_allowed": True,
    }
```

### In Planning

```python
def create_fix_plan(task, triage):
    # Check if analysis complete
    if triage.get("analysis_status") == "INCOMPLETE":
        raise ValueError(
            "⚠️ CANNOT create fix plan - analysis incomplete. "
            "MUST complete tracing first."
        )
    
    # Check if tracing plan executed
    tracing_plan = triage.get("tracing_plan")
    if tracing_plan:
        if tracing_plan["steps_executed"] < tracing_plan["total_steps"]:
            raise ValueError(
                f"⚠️ CANNOT create fix plan - tracing incomplete. "
                f"Executed {tracing_plan['steps_executed']}/{tracing_plan['total_steps']} steps."
            )
    
    # Now we can create plan
    plan = build_plan(...)
    return plan
```

### In Contract Check

```python
def check_complete_analysis(...):
    # Bug reports MUST have complete tracing
    if task_type == "bug_report":
        if confidence < 0.75 and not tracing_plan:
            violations.append(INCOMPLETE_ANALYSIS)
            return "BLOCKED"
        
        if tracing_plan and steps_executed < total_steps:
            violations.append(INCOMPLETE_ANALYSIS)
            return "BLOCKED"
    
    # ALL tasks MUST inspect workspace
    if workspace_ref and not workspace_inspected:
        violations.append(INCOMPLETE_ANALYSIS)
        return "BLOCKED"
    
    return "ALLOWED"
```

## User Review

When presenting to user:

```
═══════════════════════════════════════════
⚠️  INCOMPLETE ANALYSIS - CHANGES BLOCKED
═══════════════════════════════════════════

Bug: "Offline mode crashes randomly"
Confidence: 50% (LOW)

Status: TRACING REQUIRED before any changes

Tracing Plan (50 steps):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Step 1-10:  ✓ Complete (offline entry points)
Step 11-20: ✓ Complete (LLM provider calls)
Step 21-30: 🔄 In Progress (error handling)
Step 31-40: ⏳ Pending (network state)
Step 41-50: ⏳ Pending (reproduction)

Progress: 20/50 steps (40%)

Changes Allowed: NO
Reason: Incomplete analysis - Evolution Contract §3
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Continue tracing? [yes/no/skip_step]
```

## Benefits

### For Users
- ✅ No more guesswork
- ✅ Agent MUST understand before changing
- ✅ Full visibility into investigation
- ✅ Can see progress of tracing

### For Agents
- ✅ Clear methodology
- ✅ No pressure to "just guess"
- ✅ Systematic approach rewarded
- ✅ Proof required before changes

### For System
- ✅ Fewer bugs from incomplete fixes
- ✅ Better root cause identification
- ✅ Complete audit trail
- ✅ Higher quality changes

## Summary

**THE RULE IS SIMPLE:**

```
┌─────────────────────────────────────────┐
│  UNDERSTAND FIRST, CHANGE SECOND        │
├─────────────────────────────────────────┤
│  If it takes 1 line → trace 1 line      │
│  If it takes 1M lines → trace 1M lines  │
│                                         │
│  NO EXCEPTIONS                          │
└─────────────────────────────────────────┘
```

**This is now ENFORCED by the Evolution Contract!**

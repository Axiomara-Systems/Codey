# Sliced Project Plan Format

## Overview

All Codey development MUST follow the **sliced project plan format** that created Codey. This ensures:

- Small, testable, verifiable components
- Clear gates between slices
- Operator checkpoints at key milestones
- Truthful progress tracking
- Easy rollback if a slice fails

Reference: `/home/ortluk/ortluk-hub/Codey/Projectplan.md`

## Plan Structure

### 1. Current Snapshot

```markdown
### Current Snapshot
- Bookmark date: 2026-03-16
- Current milestone: Milestone 1
- Current slice: Slice 10 - Orty Integration
- Slice status: Green
- Last green slice: Slice 9 - Operator Web UI
- Last yellow slice: none
- Last red slice: none
- Next operator checkpoint: Checkpoint 5 review
```

**Fields:**
- **Bookmark date**: Last work session date
- **Current slice**: Slice being worked on
- **Slice status**: Green (on track), Yellow (blocked), Red (failed)
- **Last green/yellow/red slice**: Track progress history
- **Next operator checkpoint**: Which checkpoint needs review

### 2. Current Reality

```markdown
### Current Reality
- Codey is cloned at `/path/to/Codey` on `branch-name`
- [Feature 1] now works...
- [Feature 2] added...
- [Integration] complete...
- Test suite: N passing tests
```

**Purpose**: Single source of truth for what actually works

### 3. Active Blockers

```markdown
### Active Blockers
- [Blocker 1] - description
- [Blocker 2] - description
```

**Purpose**: Transparent about what's preventing progress

### 4. Next Resume Action

```markdown
### Next Resume Action
1. [Action 1]
2. [Action 2]
3. [Action 3]
```

**Purpose**: Clear next steps when resuming work

### 5. Gate To Clear

```markdown
### Gate To Clear Before Advancing
Slice N is not clear until:
- [Criterion 1]
- [Criterion 2]
- [Criterion 3]
```

**Purpose**: Explicit completion criteria

### 6. Progress Log

```markdown
### Progress Log
- 2026-03-16: Slice 10 completed; Orty integration with task API...
- 2026-03-15: Slice 9 completed; Operator Web UI with dashboard...
```

**Purpose**: Historical record of completed work

## Slice Definition

### Required Elements

Every slice MUST have:

1. **Slice Number**: Sequential (Slice 1, Slice 2, ...)
2. **Slice Title**: Descriptive name
3. **Goal**: What this slice achieves
4. **Build**: Specific deliverables
5. **Testing Gate**: How we verify it works
6. **Exit Criteria**: When slice is "done"

### Example Slice

```markdown
### Slice 1: Identity, Packaging, and Fresh-Clone Reliability

**Goal:**
Make Codey install, test, and run from a fresh clone without hidden setup tricks.

**Build:**
- Choose one canonical public identity for the project
- Keep compatibility aliases only where needed
- Make editable install the default development path
- Make root `pytest` work without manual `PYTHONPATH`
- Align README, scripts, package names, and changelog versioning

**Testing gate:**
- In a fresh virtual environment, `pip install -e ".[dev]"` succeeds
- `pytest -q` succeeds from repo root with no extra environment hacks
- `python -m codey.api_ui` starts successfully
- README setup steps work exactly as written

**Exit criteria:**
- Fresh clone works
- One documented install path
- One documented test command
- One canonical identity
```

## Decision Checkpoints

### Checkpoint Schedule

| Checkpoint | After Slice | Decision Required |
|------------|-------------|-------------------|
| Checkpoint 1 | Slice 3 | Continue from task API to repo-attached work? |
| Checkpoint 2 | Slice 5 | Continue from read-only to write-capable? |
| Checkpoint 3 | Slice 7 | Allow Orty integration? |
| Checkpoint 4 | Slice 9 | Beta release go/no-go? |
| Checkpoint 5 | Slice 11 | Production readiness? |

### Auto-Advance Rules

**May auto-advance when:**
- Current slice gate is green
- Work stays inside approved slice scope
- No new trust boundaries introduced
- Previous slice not left yellow
- Decision confidence ≥ 75%

**Must pause for operator approval when:**
- Explicit decision checkpoint reached
- Slice ends yellow or red
- Confidence < 75%
- New write capability introduced
- Service contracts change
- Security/isolation assumptions change

## Slice Status Colors

| Color | Meaning | Action |
|-------|---------|--------|
| 🟢 Green | On track, tests pass | May advance (if rules met) |
| 🟡 Yellow | Blocked, needs decision | Pause, request operator input |
| 🔴 Red | Failed, tests fail | Fix or retreat to last green slice |

## Testing Requirements

### Every Slice Must Have:

1. **Unit tests** for new functionality
2. **Integration tests** for boundaries
3. **Green test suite** before marking complete
4. **Test count tracked** in progress log

### Example Test Gate

```markdown
**Testing gate:**
- Unit tests cover successful sandbox run
- Unit tests cover timeout, Docker missing, non-zero exit
- Health endpoint shows degraded state when Docker unavailable
- No endpoint reports `ok` for failed tool execution
- Test suite: 144 passing tests
```

## Session Update Rule

At the end of each work session, update ONLY these fields:

```markdown
### Session Update
- Bookmark date: [today's date]
- Current slice: [slice number]
- Slice status: [green/yellow/red]
- Last green slice: [last known green]
- Last yellow slice: [if any]
- Last red slice: [if any]
- Active blockers: [any new blockers]
- Next resume action: [clear next steps]
```

## Contract Integration

### Evolution Contract Compliance

All slices MUST comply with Evolution Contract:

- §1 User Precedence (user constraints respected)
- §2 Self-Evolution (sliced approach IS the compliance method)
- §3 Testing (green tests required)
- §4 Security (no secrets, isolation maintained)
- §5 Audit (progress log is the audit trail)

### Slice Plan as Contract

The project plan IS part of the Evolution Contract:

```python
# Before starting new slice
compliance = check_slice_compliance(
    slice_number=10,
    slice_plan=plan,
    test_results=results,
)

if not compliance.compliant:
    return f"⚠️ Slice {slice_number} not ready: {compliance.warnings}"
```

## Usage Examples

### Creating New Slice Plan

```markdown
### Slice N: [Title]

**Goal:**
[One paragraph describing what this slice achieves]

**Build:**
- [Deliverable 1]
- [Deliverable 2]
- [Deliverable 3]

**Testing gate:**
- [Test criterion 1]
- [Test criterion 2]
- [Test criterion 3]
- Test suite: N+ passing tests

**Exit criteria:**
- [Exit criterion 1]
- [Exit criterion 2]
```

### Updating Progress

```markdown
### Progress Log
- 2026-03-16: Slice N completed; [description of what was built]. Test suite grew to N passing tests.
```

### Updating Snapshot

```markdown
### Current Snapshot
- Bookmark date: 2026-03-16
- Current slice: Slice N
- Slice status: Green
- Last green slice: Slice N
```

## Benefits

### For Developers
- ✅ Clear progress tracking
- ✅ Easy to resume after break
- ✅ Small, manageable chunks
- ✅ Test-everything discipline

### For Operators
- ✅ Transparent progress
- ✅ Clear decision points
- ✅ Easy to audit
- ✅ Safe rollback points

### For Evolution Contract
- ✅ Atomic changes (one slice at a time)
- ✅ Testing enforced (green gates)
- ✅ Audit trail (progress log)
- ✅ User control (checkpoints)

## Summary

**The sliced project plan format IS the Evolution Contract in action:**

```
Small slices → Testable → Verifiable → Auditable → Safe
```

**NO development proceeds without a slice plan!**

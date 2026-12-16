# Evolution Contract Enforcement

## Overview

All code changes in the Orty ecosystem MUST comply with the **Evolution Contract** - this is non-negotiable. The contract ensures:

- User control preserved
- System reliability maintained
- Auditability guaranteed
- Bounded autonomy enforced

Reference: `/home/ortluk/ortluk-hub/orty/Orty/EvolutionContract.md`

## Contract Integration

### Codey Task Workflow

```
Task Created
    ↓
Triage (analyze requirements)
    ↓
Plan Creation
    ↓
[Contract Compliance Check] ← ENFORCED HERE
    ↓
Plan Review (Orty/User)
    ↓
Approval
    ↓
Execution (isolated branch)
    ↓
Verification (tests pass)
    ↓
[Contract Gates] ← ENFORCED HERE
    ↓
Complete (PR ready)
```

### Compliance Checks

Every task plan includes contract compliance:

```json
{
  "plan_id": "abc123",
  "task_type": "feature_request",
  "contract_compliance": {
    "compliant": true,
    "mode": "mode_0",
    "violations": [],
    "warnings": [],
    "gates_passed": {
      "tests_pass": true,
      "lint_pass": true,
      "no_secrets": true,
      "migration_documented": true,
      "rollback_exists": true
    },
    "rollback_plan": "Revert commit abc123"
  }
}
```

## Contract Sections

### §1 User Precedence Rules

**Enforcement:**
- User constraints checked against task payload
- "Local only" → blocks cloud API calls
- "No GitHub write" → blocks PR creation

**Example:**
```python
# User constraint: "No cloud calls"
task = {
    "task_type": "feature_request",
    "constraints": ["Must work offline"],
}

# Contract check
compliance = check_task_compliance(task_type, task_payload)
if "cloud" in str(task_payload) and "local only" in user_constraints:
    compliance.violations.append(USER_CONSTRAINT)
```

### §2 Self-Evolution Rules

**Evolution Modes:**

| Mode | Name | Description |
|------|------|-------------|
| `mode_0` | Advisory (default) | Propose only, human applies |
| `mode_1` | Assisted PR | Create PR, cannot merge |
| `mode_2` | Autonomous PR | Iterate until CI passes |
| `mode_3` | Limited Auto-Merge | Auto-merge pre-approved |

**Enforcement:**
- Mode 0: No write access
- Mode 3: Only allowed categories (docs, formatting)
- All modes: Atomic changes only (<500 lines)

### §3 Testing and Reliability Rules

**Non-Negotiable Gates:**

```python
gates = {
    "tests_pass": True,       # pytest green
    "lint_pass": True,        # type/lint checks
    "no_secrets": True,       # no credentials
    "migration_documented": True,  # schema changes
    "rollback_exists": True,  # revert path
}
```

**Enforcement:**
- New features → must have tests
- All changes → tests must pass
- Schema changes → migration documented

### §4 Security Rules

**Secret Detection:**
```python
secret_patterns = [
    "api_key=",
    "password=",
    "secret=",
    "token=",
    "credential=",
]

for pattern in secret_patterns:
    if pattern in diff:
        violations.append(SECRET_DETECTED)
```

**Enforcement:**
- Scan all diffs for secrets
- Block merge if secrets found
- Alert user immediately

### §5 Audit and Change Ledger

**Requirements:**
- All changes traceable via git
- PR description includes "Why/What/Risk/Rollback"
- Rollback plan for every change

**Example:**
```markdown
## Why
Fix authentication bypass vulnerability

## What
- Add token validation
- Update auth middleware

## Risk
Low - isolated to auth module

## Rollback
Revert commit abc123
```

## Architecture Invariants

Codey must NOT violate these invariants:

1. **API layer does not contain business logic**
2. **Managers orchestrate, repositories persist**
3. **Storage access is behind an interface**
4. **LLM providers are pluggable behind an interface**
5. **Configuration via environment/settings layer**

If an invariant must change → Design proposal first, NOT code PR.

## Usage Examples

### Check Compliance Before Planning

```python
from cody.evolution_contract import check_task_compliance

# Before creating plan
compliance = check_task_compliance(
    task_type="feature_request",
    task_payload={
        "requirements": ["OAuth 2.0"],
        "constraints": ["No cloud calls"],
    },
)

if not compliance.compliant:
    return f"Task violates contract: {compliance.warnings}"

# Proceed with planning
plan = create_fix_plan(task, triage_artifact)
```

### Check Gates Before Merge

```python
from cody.evolution_contract import get_contract

contract = get_contract()

# Check if auto-merge allowed
if contract.can_auto_merge(task_type, category):
    # Auto-merge (mode 3 only)
    merge_pr()
else:
    # Require human approval
    request_review()
```

### Get Required Approvals

```python
# How many human approvals needed?
approvals = contract.get_required_approvals(task_type)

if approvals > 0:
    # Wait for human review
    await_review(approvals)
else:
    # Can auto-merge (rare)
    merge_pr()
```

## Violation Handling

### Contract Violation Detected

```
1. Refuse unsafe portion
2. Explain in plain language
3. Propose safe alternative
4. Log violation for audit
```

**Example:**
```
User: "Add this API key to the config"

Codey: ⚠️ This violates §4 Security Rules.
       
       Secrets must not be committed.
       
       Alternative: Use environment variable
       ```
       export API_KEY=your_key
       ```
       
       I can update the config to read from env.
```

### User Dispute Resolution (§7)

If user requests something that violates contract:

```
1. Refuse unsafe portion
2. Explain reason plainly
3. Propose safe alternative preserving intent
4. NOT evasive or silently noncompliant
```

## Monitoring

### Contract Compliance Dashboard

```bash
# View compliance for all tasks
GET /v1/tasks/list?compliance=check

# View violations
GET /v1/tasks/violations

# View gate status
GET /v1/tasks/{id}/gates
```

### Audit Log

All contract checks logged:
```json
{
  "timestamp": "2026-03-16T10:00:00Z",
  "task_id": "abc123",
  "check_type": "planning",
  "compliant": true,
  "mode": "mode_0",
  "violations": [],
  "warnings": ["Large change detected"]
}
```

## Configuration

### Set Evolution Mode

```python
from cody.evolution_contract import EvolutionContract, EvolutionMode

contract = EvolutionContract(
    evolution_mode=EvolutionMode.ADVISORY,  # Default
    user_constraints=["No cloud calls", "Local only"],
    allowed_categories=["docs", "formatting"],  # For mode 3
)

set_contract(contract)
```

### Mode Change (Requires User Approval)

```
User: "Enable auto-merge for docs"

Orty: This will enable Mode 3 (Limited Auto-Merge).
      
      Allowed categories: docs, formatting
      All other changes require review.
      
      Confirm? [yes/no]
```

## Summary

The Evolution Contract is **enforced at multiple points**:

1. **Task Creation** - Check user constraints
2. **Planning** - Check compliance, run gates
3. **Execution** - Isolated branches only
4. **Verification** - Tests must pass
5. **Merge** - Gates must pass, approvals required

**No code touches the Orty ecosystem without contract compliance!**

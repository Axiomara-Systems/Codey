# Codey Git Isolation Workflow

## Overview

Codey now uses **git branch isolation** for all bug fixes to ensure:

1. **Safe execution** - Changes are made on isolated branches, never on `main`
2. **Reviewable changes** - Diffs are generated for human review before merge
3. **Easy rollback** - Failed fixes can be cleanly discarded
4. **Audit trail** - Each fix is committed with bug/task references

## Workflow

### 1. Task Approval → Branch Creation

When a task is approved and execution starts:

```bash
# Codey creates an isolated branch
git checkout main
git pull --rebase
git checkout -b fix/{bug_id}-{task_id[:8]}
```

Branch naming: `fix/93c4c855-e0734618` (bug_id + task_id prefix)

### 2. Patch Execution

Patches are applied to the isolated branch:

```python
# Patches applied via PatchExecutor
executor.apply_patch(
    operation_type="modify",
    file_path="src/file.py",
    new_content="...",
)
```

### 3. Commit Changes

If patches succeed, changes are committed:

```bash
git add -A
git commit -m "Fix bug {bug_id}: {title}

Codey task: {task_id}"
```

### 4. Verification

Tests/run verification on the branch:

```bash
# Run tests in the workspace
./gradlew test  # or pytest, npm test, etc.
```

### 5. Outcomes

#### Success → PR Ready
```
Branch: fix/93c4c855-e0734618
Status: completed
Artifact: diff_summary, git_branch, git_commits

Next: Human reviews diff, merges via PR
```

#### Failure → Rollback
```
Branch: fix/93c4c855-e0734618 (deleted)
Status: execution_failed
Workspace: Clean (back to main)

Next: Investigate failure, retry or mark as blocked
```

## Artifacts

### Patch Execution Artifact

```json
{
  "artifact_type": "patch_execution",
  "executed_at": 1773653684468,
  "patches": [...],
  "result": {"ok": true, "summary": {...}},
  "git_branch": "fix/93c4c855-e0734618",
  "git_commits": 1,
  "diff_summary": "3 files changed, 15 insertions(+), 5 deletions(-)"
}
```

### Task Events

```json
{
  "event_type": "EXECUTION_STARTED",
  "message": "Executing approved patch on branch fix/93c4c855-e0734618.",
  "payload": {
    "status": "executing",
    "patch_count": 3,
    "branch_name": "fix/93c4c855-e0734618"
  }
}
```

## Configuration

### Workspace Requirements

- Workspace must be a git repository
- `main` or `master` branch must exist
- User running Codey must have git permissions

### Allowed Roots

Configure allowed workspace roots to prevent unauthorized modifications:

```python
TASK_STORE = TaskStore(
    base_path="/home/ortluk/ortluk-hub/Codey/data/tasks",
    allowed_workspace_roots=[
        "/home/ortluk/ortluk-hub/Alfred/Alfred",
        # Add other allowed workspace roots
    ],
)
```

## API Extensions

### Get Branch Info

```bash
GET /tasks/{task_id}/artifacts/git_branch

Response:
{
  "branch_name": "fix/93c4c855-e0734618",
  "base_branch": "main",
  "commits": 1,
  "diff_summary": "3 files changed, 15 insertions(+)",
  "diff": "..."
}
```

### Generate PR Description

```bash
POST /tasks/{task_id}/pr_description

Response:
{
  "title": "Fix bug 93c4c855: offline mode crash",
  "body": "## Summary\n...\n## Changes\n...\n## Testing\n...",
  "branch": "fix/93c4c855-e0734618",
  "base": "main"
}
```

## Security Model

### Workspace Boundary Enforcement

- Patches cannot escape workspace root
- Git operations restricted to allowed roots
- Branch naming enforced (fix/* prefix)

### Rollback Safety

- Failed executions automatically rollback
- Branch deleted on rollback
- Workspace restored to clean state

### Audit Trail

- All changes committed with bug/task ID
- Events logged for each git operation
- Diff artifacts preserved for review

## Future Enhancements

1. **Automatic PR Creation** - Integrate with GitHub/GitLab APIs
2. **Branch Protection** - Require review before merge
3. **CI Integration** - Run CI on fix branches
4. **Multi-commit Plans** - Support complex multi-step fixes
5. **Conflict Detection** - Detect and report merge conflicts early

## Troubleshooting

### "Failed to create branch"

- Check workspace is a git repo: `git status`
- Check base branch exists: `git branch -a`
- Check permissions: `ls -la .git`

### "Patch escaped workspace boundary"

- Patch file paths must be relative to workspace root
- No `../` paths allowed
- Configure `allowed_workspace_roots` correctly

### "Git returned non-zero"

- Check git config: `git config --list`
- Check for uncommitted changes: `git status`
- Check disk space: `df -h`

## Migration Notes

### For Existing Tasks

Tasks created before git isolation:
- Will execute on `main` branch (no isolation)
- Recommend re-processing important bugs

### For Workspace Setup

Ensure Alfred workspace is a git repo:

```bash
cd /home/ortluk/ortluk-hub/Alfred/Alfred
git init
git add -A
git commit -m "Initial commit"
git checkout -b main  # Rename to main if needed
```

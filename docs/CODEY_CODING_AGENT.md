# Codey - The Coding Arm of the Orty Ecosystem

## Vision

Codey is the **general-purpose coding agent** for the entire Orty ecosystem, not just a bug fixer. He can:

### Task Types
- 🐛 **Bug fixes** - Alfred, Orty, Codey, any project
- ✨ **Feature development** - New features from spec
- ♻️ **Refactoring** - Code quality improvements  
- 📝 **Documentation** - Docs, comments, READMEs
- ✅ **Test writing** - Unit tests, integration tests
- 🏗️ **New projects** - Scaffold from scratch
- 🔧 **General coding** - Any coding task

### Supported Repositories
- **Local repos** - Alfred, Orty, Codey, any local path
- **Remote repos** - GitHub, GitLab, any git URL
- **New projects** - Initialize empty projects

## Workspace Resolution

| Input Format | Example | Repo Type | Workspace |
|--------------|---------|-----------|-----------|
| Known repo name | `alfred` | alfred | Clone Alfred |
| Known repo name | `codey` | codey | Clone Codey |
| Known repo name | `orty` | orty | Clone Orty |
| Full path | `/home/.../Alfred` | alfred | Clone Alfred |
| Product name | `alfred-android` | alfred | Clone as alfred-android |
| GitHub shortcut | `github:user/repo` | remote | Clone from GitHub |
| GitLab shortcut | `gitlab:user/repo` | remote | Clone from GitLab |
| Direct URL | `https://...` | remote | Clone from URL |
| New project | `new:my-app` | new | Create new project |
| Custom | `my-repo` | custom | Local path |

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    CODEY WORKSPACES                              │
│              /home/codey/workspaces/                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  alfred/              ← Clone of Alfred Android app             │
│    fix/93c4c855-...   ← Bug fix branch                          │
│    fix/abc12345-...   ← Another bug fix                         │
│    feature/voice-...  ← Feature branch                          │
│                                                                  │
│  codey/               ← Clone of Codey itself                   │
│    fix/self-improve   ← Self-improvement task                   │
│                                                                  │
│  orty/                ← Clone of Orty server                    │
│    fix/api-bug        ← Orty bug fix                            │
│                                                                  │
│  google-gson/         ← External GitHub repo                    │
│    fix/issue-123      ← External contribution                   │
│                                                                  │
│  my-awesome-app/      ← New project (created by Codey)          │
│    main               ← Fresh project                           │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Usage Examples

### Bug Fix (Alfred)
```python
task = {
    "task_type": "bug_report",
    "source_product": "alfred",
    "workspace_ref": "alfred",  # or "alfred-android"
    "title": "Fix offline mode crash",
}
# → Clones Alfred to /home/codey/workspaces/alfred/
# → Creates branch fix/93c4c855-task_id
# → Applies fix, commits, generates diff
```

### Feature Development (Orty)
```python
task = {
    "task_type": "feature_request",
    "source_product": "orty",
    "workspace_ref": "orty",
    "title": "Add user authentication",
}
# → Clones Orty to /home/codey/workspaces/orty/
# → Creates branch feature/auth-task_id
# → Implements feature
```

### External Contribution
```python
task = {
    "task_type": "contribution",
    "workspace_ref": "github:google/gson",
    "title": "Fix serialization bug",
}
# → Clones gson to /home/codey/workspaces/google-gson/
# → Creates branch fix/bug-task_id
# → Contributes upstream
```

### New Project
```python
task = {
    "task_type": "new_project",
    "workspace_ref": "new:my-api",
    "title": "Create REST API service",
}
# → Creates /home/codey/workspaces/my-api/
# → Initializes git, README
# → Scaffolds project structure
```

## Security Model

### Isolation Layers
1. **User isolation** - Runs as `codey` user
2. **Workspace cloning** - Never edits source directly
3. **Git branches** - Isolated per task
4. **Docker sandbox** - Code execution isolated

### Workspace Boundaries
```
Source: /home/ortluk/ortluk-hub/Alfred/   ← Read-only
              ↓ clone
Clone:  /home/codey/workspaces/alfred/    ← Editable
              ↓ fix branch
Branch: fix/93c4c855-task_id              ← Isolated
              ↓ diff review
PR:     Human reviews → merges to source
```

## Task Workflow

```
1. Task Received
   ↓
2. Resolve workspace_ref → repo type
   ↓
3. Clone/create workspace in /home/codey/workspaces/
   ↓
4. Create isolated branch (fix/..., feature/..., etc.)
   ↓
5. Execute task (edit files, run tests in Docker)
   ↓
6. Commit changes with task reference
   ↓
7. Generate diff for review
   ↓
8. Human reviews → approves → merges
```

## Branch Naming

| Task Type | Branch Pattern | Example |
|-----------|----------------|---------|
| Bug fix | `fix/{bug_id}-{task_id}` | `fix/93c4c855-e0734618` |
| Feature | `feature/{name}` | `feature/user-auth` |
| Refactor | `refactor/{name}` | `refactor/api-cleanup` |
| Docs | `docs/{name}` | `docs/readme-update` |
| Test | `test/{name}` | `test/unit-auth` |

## Configuration

### Environment
```bash
export CODEY_WORKSPACES_DIR=/home/codey/workspaces
```

### Task Payload
```json
{
  "task_type": "bug_report",
  "workspace_ref": "alfred",
  "title": "Fix crash",
  "description": "...",
  "task_payload": {
    "original_bug_id": "93c4c855",
    "repo_type": "alfred"
  }
}
```

## API Extensions

### Create Task with Workspace
```bash
POST /tasks
{
  "task_type": "feature",
  "workspace_ref": "github:fastapi/fastapi",
  "title": "Add WebSocket support",
  ...
}
```

### Get Workspace Info
```bash
GET /tasks/{task_id}/workspace
{
  "workspace_name": "fastapi",
  "workspace_path": "/home/codey/workspaces/fastapi",
  "repo_type": "remote",
  "source_url": "https://github.com/fastapi/fastapi",
  "current_branch": "feature/websocket-task_abc123"
}
```

## Benefits

### For Developers
- ✅ **Safe experimentation** - Isolated branches
- ✅ **Easy review** - Generated diffs
- ✅ **Rollback support** - Delete branch on failure
- ✅ **Audit trail** - Commits reference tasks

### For Ecosystem
- ✅ **Multi-project** - Works on any repo
- ✅ **External contributions** - Can contribute upstream
- ✅ **New projects** - Can scaffold from scratch
- ✅ **Consistent isolation** - Same safety for all tasks

## Future Enhancements

1. **PR Automation** - Auto-create GitHub/GitLab PRs
2. **Project Templates** - Scaffold from templates
3. **Dependency Management** - Auto-update dependencies
4. **CI Integration** - Run CI on branches
5. **Multi-repo Tasks** - Coordinate changes across repos

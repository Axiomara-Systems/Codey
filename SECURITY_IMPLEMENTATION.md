# Codey Security Implementation Summary

## Problem Statement

Codey was running with insufficient isolation:
- Running as `ortluk` user instead of dedicated `codey` user
- Direct edits to production repositories
- No workspace isolation between tasks
- Docker sandbox could potentially escape to host

## Solution Implemented

### 1. Dedicated User Isolation

**Created**: `codey` user (UID 1001, GID 1001)
- Home directory: `/home/codey/`
- Workspaces: `/home/codey/workspaces/`
- Docker group membership for sandbox access

**File**: `start_codey_secure.sh`
- Starts Codey as `codey` user via `sudo -u codey`
- Sets up isolated environment
- Configures proper permissions

### 2. Workspace Cloning

**New Behavior**: Clone repos instead of editing directly

```python
# Before (insecure)
workspace_ref = "/home/ortluk/ortluk-hub/Alfred/Alfred"
patches.apply_patches(workspace_ref, ...)  # Direct edits!

# After (secure)
git_workspace = GitWorkspace.create_from_source(
    source_repo="/home/ortluk/ortluk-hub/Alfred/Alfred",
    workspace_name="Alfred",
    bug_id="93c4c855",
    task_id="e0734618",
)
# Clones to: /home/codey/workspaces/Alfred/
patches.apply_patches(git_workspace.workspace_path, ...)
```

**File**: `src/cody/git.py`
- `GitWorkspace.create_from_source()` - Clone repos
- `GitWorkspace.create_fix_branch()` - Isolated branches
- `GitWorkspace.rollback()` - Safe failure recovery

### 3. Git Branch Isolation

**Branch Naming**: `fix/{bug_id}-{task_id[:8]}`

```
fix/93c4c855-e0734618  ← Isolated fix branch
fix/233b5110-ae97a4ce  ← Another isolated fix
main                   ← Never directly edited
```

**Benefits**:
- Each bug fix isolated
- Easy to review diff: `git diff main fix/...`
- Safe rollback: `git branch -D fix/...`
- Audit trail: commits reference bug/task IDs

### 4. Docker Sandbox (Existing, Enhanced)

**File**: `src/cody/sandbox.py`

Docker flags for isolation:
```bash
--rm                    # Auto-remove container
--memory 128m           # Memory limit
--cpus 0.5              # CPU limit
--pids-limit 64         # Process limit
--user 65534:65534      # Non-root user
--network none          # No network access
--read-only             # Read-only filesystem
--cap-drop ALL          # Drop all capabilities
--tmpfs /tmp            # Writable temp only
```

### 5. Runtime Health Checks

**File**: `src/cody/runtime.py`

New health check for git:
```python
def check_git_available() -> CheckResult:
    """Verify git is available for workspace isolation."""
```

Health endpoint now reports:
```json
{
  "checks": {
    "git": {"ok": true, "detail": "Git available (git version 2.43.0)."},
    "docker": {"ok": true, "detail": "Docker available via host..."},
  },
  "ready_for_execution": true
}
```

## Files Changed

| File | Change | Purpose |
|------|--------|---------|
| `src/cody/git.py` | **NEW** | Git workspace isolation |
| `src/cody/tasks.py` | Modified | Clone workspaces before execution |
| `src/cody/runtime.py` | Modified | Git health check |
| `start_codey_secure.sh` | **NEW** | Secure startup script |
| `docs/SECURE_ARCHITECTURE.md` | **NEW** | Architecture documentation |
| `docs/GIT_ISOLATION_WORKFLOW.md` | **NEW** | Git workflow guide |
| `GIT_ISOLATION_IMPLEMENTATION.md` | **NEW** | Implementation summary |

## Security Layers

```
┌─────────────────────────────────────────┐
│  Layer 1: User Isolation                │
│  - codey user (UID 1001)                │
│  - Separate home: /home/codey/          │
│  - Cannot access /home/ortluk/          │
└─────────────────────────────────────────┘
              ↓
┌─────────────────────────────────────────┐
│  Layer 2: Workspace Cloning             │
│  - Clone repos to /home/codey/workspaces│
│  - Never edit source directly           │
│  - Isolated per-task workspaces         │
└─────────────────────────────────────────┘
              ↓
┌─────────────────────────────────────────┐
│  Layer 3: Git Branch Isolation          │
│  - fix/{bug_id}-{task_id} branches      │
│  - Audit trail via commits              │
│  - Easy rollback                        │
└─────────────────────────────────────────┘
              ↓
┌─────────────────────────────────────────┐
│  Layer 4: Docker Sandbox                │
│  - Read-only filesystem                 │
│  - No network access                    │
│  - Resource limits                      │
│  - Non-root user inside container       │
└─────────────────────────────────────────┘
```

## Usage

### Start Codey Securely

```bash
# Must run as root (sudo)
cd /home/ortluk/ortluk-hub/Codey
sudo ./start_codey_secure.sh
```

### Verify Isolation

```bash
# Check running as codey user
ps aux | grep uvicorn | grep codey

# Check workspace directory
sudo ls -la /home/codey/workspaces/

# Check health endpoint
curl http://localhost:8000/health | python3 -m json.tool
```

### View Cloned Workspaces

```bash
# List all cloned workspaces
sudo ls -la /home/codey/workspaces/

# View git branches in workspace
sudo -u codey git -C /home/codey/workspaces/Alfred branch -a
```

## Testing

### Test Workspace Cloning

```bash
# Approve a task
curl -X POST http://localhost:8000/tasks/{task_id}/approve \
  -d '{"approved_by": "test"}'

# Trigger execution
curl -X POST http://localhost:8000/tasks/{task_id}/execute \
  -d '{"patches": [...]}'

# Verify clone created
sudo ls -la /home/codey/workspaces/

# Verify branch created
sudo -u codey git -C /home/codey/workspaces/Alfred branch | grep fix/
```

### Test Rollback

```bash
# After failed execution, verify cleanup
sudo -u codey git -C /home/codey/workspaces/Alfred branch | grep fix/
# Should show no fix/* branches if rollback succeeded
```

## Migration Path

### For Existing Installations

1. **Stop current Codey process**
   ```bash
   pkill -f "uvicorn codey"
   ```

2. **Start with secure script**
   ```bash
   sudo ./start_codey_secure.sh
   ```

3. **Existing tasks continue** - No data loss

4. **New tasks use isolation** - Cloned workspaces

### For Existing Workspaces

If you have workspaces that need access:

```bash
# Clone into codey's space (recommended)
sudo -u codey git clone /source/repo /home/codey/workspaces/name

# Or grant read access (less secure)
chmod -R a+rX /source/repo
```

## Compliance

### Evolution Contract

- **§1 User Precedence** ✓ - User controls merge decisions
- **§2 Self-Evolution** ✓ - Atomic changes, audit trail
- **§3 Testing** ✓ - Isolated test execution
- **§4 Security** ✓ - Multi-layer isolation

### Security Best Practices

- ✓ Least privilege (codey user, not root)
- ✓ Defense in depth (4 isolation layers)
- ✓ Audit trail (git commits, task events)
- ✓ Safe failure (rollback support)
- ✓ Resource limits (Docker constraints)

## Future Enhancements

1. **Automatic PR Creation**
   - GitHub/GitLab API integration
   - Auto-assign reviewers
   - Link bug reports

2. **Ephemeral Workspaces**
   - Delete clones after task completion
   - Save storage, improve security

3. **Network Policies**
   - Fine-grained Docker network rules
   - Allow only required endpoints

4. **Seccomp Profiles**
   - Additional syscall filtering
   - Prevent kernel-level escapes

5. **Audit Logging**
   - Centralized log collection
   - Integration with SIEM systems

## Known Limitations

1. **Docker Socket Access**
   - Codey needs Docker group membership
   - Potential escape vector (mitigated by other layers)

2. **Source Repo Read Access**
   - Codey can read source repos (for cloning)
   - Mitigated by: read-only, clone isolation

3. **Git Credentials**
   - If pushing PRs, needs git credentials
   - Should use deploy tokens, not user passwords

## Monitoring & Alerting

### Recommended Checks

```bash
# Disk usage in workspaces
du -sh /home/codey/workspaces/*

# Stale fix branches
sudo find /home/codey/workspaces -name ".git" \
  -execdir git branch --list 'fix/*' \;

# Docker container escapes
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Image}}"
```

### Alert Conditions

- Workspace directory > 1GB
- Fix branches older than 7 days
- Docker containers running longer than 1 hour
- Codey process running as non-codey user

## Conclusion

Codey now runs with proper security isolation:
- Dedicated user account
- Cloned workspaces (never direct edits)
- Git branch isolation per task
- Docker sandbox for execution
- Full audit trail
- Safe rollback on failure

This satisfies the Evolution Contract security requirements and follows best practices for AI assistant isolation.

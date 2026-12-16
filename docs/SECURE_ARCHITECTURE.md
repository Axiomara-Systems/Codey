# Codey Secure Architecture

## Security Model

Codey runs as an isolated user with proper boundaries:

```
┌─────────────────────────────────────────────────────────────────┐
│                         HOST SYSTEM                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │              /home/ortluk/ (main user)                   │    │
│  │  - Orty server                                           │    │
│  │  - Alfred workspace (source)                             │    │
│  │  - User files                                            │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │              /home/codey/ (codey user)                   │    │
│  │  - Codey server (runs as codey:codey)                    │    │
│  │  - /home/codey/workspaces/ (cloned repos)                │    │
│  │  - /home/codey/.local/ (Python packages)                 │    │
│  │  - Docker containers (sandbox execution)                 │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
├─────────────────────────────────────────────────────────────────┤
│  Docker Sandbox (per execution)                                  │
│  - Read-only filesystem                                          │
│  - No network access                                             │
│  - Resource limits (CPU, memory, PIDs)                           │
│  - Non-root user (65534:65534)                                   │
└─────────────────────────────────────────────────────────────────┘
```

## Isolation Layers

### 1. User Isolation
- Codey runs as `codey` user (UID 1001)
- Separate home directory: `/home/codey/`
- Cannot access `/home/ortluk/` files directly

### 2. Workspace Isolation
- Source repos **cloned** to `/home/codey/workspaces/`
- Never edits original repos
- Each workspace isolated in separate directory

### 3. Git Branch Isolation
- Fix branches: `fix/{bug_id}-{task_id}`
- Changes committed with audit trail
- Easy rollback by deleting branch

### 4. Docker Sandbox
- Code execution in containers
- Read-only filesystem
- No network access
- Resource limits enforced

## Startup

### Secure Startup (Recommended)

```bash
# Start Codey as codey user with full isolation
cd /home/ortluk/ortluk-hub/Codey
sudo ./start_codey_secure.sh
```

This script:
1. Verifies codey user exists
2. Creates workspace directory
3. Sets up Docker group access
4. Starts server as codey user
5. Clones repos into isolated workspace

### Development Startup (Less Secure)

```bash
# Start Codey as current user (for development)
cd /home/ortluk/ortluk-hub/Codey
./start_codey_server.sh
```

Note: This edits files directly. Use only for testing.

## File Permissions

### Codey User Access

| Path | Access | Purpose |
|------|--------|---------|
| `/home/codey/` | Full (codey:codey) | Home directory |
| `/home/codey/workspaces/` | Full (codey:codey) | Cloned repos |
| `/home/ortluk/ortluk-hub/Codey/` | Read-only | Source code |
| `/home/ortluk/ortluk-hub/Alfred/` | Read-only | Source repo (cloned) |
| `/var/run/docker.sock` | Group (docker) | Docker access |

### Workspace Cloning

When Codey receives a task with `workspace_ref`:

```python
# Source: /home/ortluk/ortluk-hub/Alfred/Alfred
# Clone target: /home/codey/workspaces/Alfred/

git clone /home/ortluk/ortluk-hub/Alfred/Alfred \
          /home/codey/workspaces/Alfred/
```

## Workflow Example

### 1. Bug Report Received

```
Bug ID: 93c4c855
Title: "Offline mode crash"
Workspace: /home/ortluk/ortluk-hub/Alfred/Alfred
```

### 2. Codey Clones Workspace

```bash
# As codey user
git clone /home/ortluk/ortluk-hub/Alfred/Alfred \
          /home/codey/workspaces/Alfred/
cd /home/codey/workspaces/Alfred/
```

### 3. Create Fix Branch

```bash
git checkout main
git checkout -b fix/93c4c855-e0734618
```

### 4. Apply Patches

```python
# Patches applied to:
# /home/codey/workspaces/Alfred/src/file.py
# NOT: /home/ortluk/ortluk-hub/Alfred/Alfred/src/file.py
```

### 5. Commit Changes

```bash
git add -A
git commit -m "Fix bug 93c4c855: offline mode crash

Codey task: e0734618"
```

### 6. Generate Diff for Review

```bash
git diff main fix/93c4c855-e0734618 > /tmp/fix.patch
```

### 7. Human Review → Merge

```bash
# Reviewer checks diff
# If approved:
git checkout main
git merge fix/93c4c855-e0734618
git push origin main
```

## Security Benefits

### Before (Insecure)
```
✗ Codey runs as root/ortluk
✗ Direct edits to production repos
✗ No isolation between tasks
✗ Docker sandbox can escape to host
```

### After (Secure)
```
✓ Codey runs as isolated codey user
✓ Cloned workspaces only
✓ Git branch isolation per task
✓ Docker sandbox with restrictions
✓ Audit trail via git commits
✓ Easy rollback via branch deletion
```

## Configuration

### Environment Variables

```bash
# Set in /home/codey/.codey_env
export CODEY_USER=codey
export CODEY_HOME=/home/codey
export CODEY_WORKSPACES_DIR=/home/codey/workspaces
export PYTHONPATH=/home/ortluk/ortluk-hub/Codey/src
```

### Task Configuration

```python
TASK_STORE = TaskStore(
    base_path="/home/codey/.local/share/codey/tasks",
    allowed_workspace_roots=[
        "/home/codey/workspaces",  # Only cloned workspaces
    ],
)
```

## Monitoring

### Check Codey User

```bash
# Verify running as codey
ps aux | grep uvicorn | grep codey

# Check workspace directory
sudo ls -la /home/codey/workspaces/

# View cloned repos
sudo ls -la /home/codey/workspaces/*/
```

### Check Git Branches

```bash
# List all fix branches
sudo find /home/codey/workspaces -name ".git" -execdir git branch \; 2>/dev/null | grep fix/
```

### Check Docker Containers

```bash
# View running containers
docker ps --filter "label=codey"

# View container logs
docker logs <container_id>
```

## Troubleshooting

### Permission Denied

```bash
# Check codey can access project
sudo -u codey ls /home/ortluk/ortluk-hub/Codey/

# Fix if needed
chmod -R a+rX /home/ortluk/ortluk-hub/Codey/
```

### Docker Access

```bash
# Check docker group
groups codey

# Add to docker group if needed
sudo usermod -aG docker codey
```

### Workspace Clone Fails

```bash
# Check source repo is accessible
sudo -u codey git ls-remote /home/ortluk/ortluk-hub/Alfred/Alfred

# Check workspace directory permissions
sudo ls -la /home/codey/workspaces/
```

## Migration

### From Insecure to Secure

1. Stop existing Codey process
2. Run `sudo ./start_codey_secure.sh`
3. Existing tasks continue (no data loss)
4. New tasks use isolated workspaces

### Existing Workspace Access

If Codey needs to access existing workspaces:

```bash
# Clone into codey's space (don't symlink)
sudo -u codey git clone /home/ortluk/ortluk-hub/Alfred/Alfred \
                        /home/codey/workspaces/Alfred
```

## Future Enhancements

1. **Automatic repo sync** - Periodic pull from source
2. **PR automation** - Auto-create GitHub PRs
3. **Ephemeral workspaces** - Delete after task completion
4. **Network policies** - Fine-grained Docker network rules
5. **Seccomp profiles** - Additional syscall filtering

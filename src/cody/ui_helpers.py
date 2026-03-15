"""Web UI helpers for Slice 9 operator dashboard."""

from dataclasses import dataclass
import html
import json
from typing import Any


def escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return html.escape(str(text))


def render_status_badge(status: str) -> str:
    """Render a status badge with appropriate color."""
    colors = {
        "queued": "gray",
        "triaged": "blue",
        "planned": "indigo",
        "plan_approved": "green",
        "executing": "yellow",
        "verifying": "yellow",
        "completed": "green",
        "execution_failed": "red",
        "verification_failed": "red",
        "paused": "orange",
        "plan_rejected": "purple",
        "cancelled": "gray",
    }
    color = colors.get(status, "gray")
    return f'<span class="status-badge status-{color}">{escape_html(status)}</span>'


def render_timestamp(ms: int) -> str:
    """Render timestamp as human-readable format."""
    from datetime import datetime
    dt = datetime.fromtimestamp(ms / 1000)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def render_task_list(tasks: list[dict]) -> str:
    """Render task list table."""
    if not tasks:
        return '<div class="empty-state">No tasks found</div>'
    
    rows = []
    for task in tasks:
        status_badge = render_status_badge(task.get("status", "unknown"))
        created = render_timestamp(task.get("created_at", 0))
        rows.append(f"""
            <tr class="task-row" data-task-id="{escape_html(task['task_id'])}">
                <td><a href="/tasks/{escape_html(task['task_id'])}">{escape_html(task.get('title', 'Untitled'))}</a></td>
                <td>{escape_html(task.get('task_type', 'unknown'))}</td>
                <td>{escape_html(task.get('source_product', 'unknown'))}</td>
                <td>{status_badge}</td>
                <td class="timestamp">{created}</td>
            </tr>
        """)
    
    return f"""
        <table class="task-list">
            <thead>
                <tr>
                    <th>Title</th>
                    <th>Type</th>
                    <th>Product</th>
                    <th>Status</th>
                    <th>Created</th>
                </tr>
            </thead>
            <tbody>
                {''.join(rows)}
            </tbody>
        </table>
    """


def render_task_detail(task: dict, artifacts: list[dict], events: list[dict]) -> str:
    """Render task detail view with artifacts and events."""
    status_badge = render_status_badge(task.get("status", "unknown"))
    created = render_timestamp(task.get("created_at", 0))
    updated = render_timestamp(task.get("updated_at", 0))
    
    # Build action buttons based on status
    actions = render_task_actions(task)
    
    # Build artifacts section
    artifacts_html = render_artifacts_list(artifacts)
    
    # Build events timeline
    events_html = render_events_timeline(events)
    
    return f"""
        <div class="task-detail">
            <div class="task-header">
                <h1>{escape_html(task.get('title', 'Untitled'))}</h1>
                {status_badge}
            </div>
            
            <div class="task-meta">
                <div class="meta-item">
                    <label>Type:</label>
                    <span>{escape_html(task.get('task_type', 'unknown'))}</span>
                </div>
                <div class="meta-item">
                    <label>Product:</label>
                    <span>{escape_html(task.get('source_product', 'unknown'))}</span>
                </div>
                <div class="meta-item">
                    <label>Created:</label>
                    <span>{created}</span>
                </div>
                <div class="meta-item">
                    <label>Updated:</label>
                    <span>{updated}</span>
                </div>
                <div class="meta-item">
                    <label>Workspace:</label>
                    <span>{escape_html(task.get('workspace_ref', 'None'))}</span>
                </div>
            </div>
            
            <div class="task-description">
                <h2>Description</h2>
                <p>{escape_html(task.get('description', 'No description'))}</p>
            </div>
            
            <div class="task-status-reason">
                <h2>Status Reason</h2>
                <p>{escape_html(task.get('status_reason', 'No reason provided'))}</p>
            </div>
            
            {actions}
            
            <div class="artifacts-section">
                <h2>Artifacts ({len(artifacts)})</h2>
                {artifacts_html}
            </div>
            
            <div class="events-section">
                <h2>Event Timeline ({len(events)})</h2>
                {events_html}
            </div>
        </div>
    """


def render_task_actions(task: dict) -> str:
    """Render action buttons based on task status."""
    status = task.get("status", "")
    task_id = task.get("task_id", "")
    
    actions = []
    
    if status == "triaged":
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/plan" class="inline-form">
                <button type="submit" class="btn btn-primary">Generate Fix Plan</button>
            </form>
        ''')
    elif status == "planned":
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/approve" class="inline-form">
                <button type="submit" class="btn btn-success">Approve Plan</button>
            </form>
            <form method="POST" action="/tasks/{escape_html(task_id)}/reject" class="inline-form">
                <button type="submit" class="btn btn-danger">Reject Plan</button>
            </form>
            <a href="/tasks/{escape_html(task_id)}/plan/view" class="btn btn-secondary">View Plan</a>
        ''')
    elif status == "plan_approved":
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/execute" class="inline-form">
                <button type="submit" class="btn btn-primary">Execute Patch</button>
            </form>
        ''')
    elif status == "paused":
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/resume" class="inline-form">
                <button type="submit" class="btn btn-success">Resume Task</button>
            </form>
        ''')
    elif status in ("queued", "triaged", "planned", "plan_approved", "executing", "verifying"):
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/pause" class="inline-form">
                <button type="submit" class="btn btn-warning">Pause Task</button>
            </form>
        ''')
    
    if status not in ("completed", "cancelled"):
        actions.append(f'''
            <form method="POST" action="/tasks/{escape_html(task_id)}/cancel" class="inline-form">
                <button type="submit" class="btn btn-danger">Cancel Task</button>
            </form>
        ''')
    
    if actions:
        return f'<div class="task-actions">{"".join(actions)}</div>'
    return ""


def render_artifacts_list(artifacts: list[dict]) -> str:
    """Render artifacts list."""
    if not artifacts:
        return '<div class="empty-state">No artifacts</div>'
    
    items = []
    for artifact in artifacts:
        artifact_type = artifact.get("artifact_type", "unknown")
        artifact_id = artifact.get("artifact_id", "")[:8]
        updated = render_timestamp(artifact.get("updated_at", 0))
        items.append(f"""
            <div class="artifact-item">
                <span class="artifact-type">{escape_html(artifact_type)}</span>
                <span class="artifact-id">#{artifact_id}</span>
                <span class="artifact-time">{updated}</span>
                <a href="/artifacts/{escape_html(artifact_type)}" class="btn btn-sm">View</a>
            </div>
        """)
    
    return f'<div class="artifacts-list">{"".join(items)}</div>'


def render_events_timeline(events: list[dict]) -> str:
    """Render events as a timeline."""
    if not events:
        return '<div class="empty-state">No events</div>'
    
    items = []
    for event in reversed(events):  # Show newest first
        event_type = event.get("event_type", "unknown")
        message = event.get("message", "")
        created = render_timestamp(event.get("created_at", 0))
        payload = event.get("payload", {})
        
        # Add status change indicator
        status = payload.get("status") if isinstance(payload, dict) else None
        status_indicator = f' → {render_status_badge(status)}' if status else ""
        
        items.append(f"""
            <div class="timeline-item">
                <div class="timeline-marker"></div>
                <div class="timeline-content">
                    <div class="timeline-header">
                        <span class="event-type">{escape_html(event_type)}</span>
                        <span class="event-time">{created}</span>
                    </div>
                    <div class="timeline-message">{escape_html(message)}{status_indicator}</div>
                </div>
            </div>
        """)
    
    return f'<div class="events-timeline">{"".join(items)}</div>'


def render_plan_detail(plan: dict) -> str:
    """Render fix plan detail view."""
    payload = plan.get("payload", {})
    
    summary = escape_html(payload.get("summary", "No summary"))
    confidence = payload.get("confidence", 0)
    complexity = escape_html(payload.get("estimated_complexity", "unknown"))
    root_cause = escape_html(payload.get("likely_root_cause", "Unknown"))
    approval_status = payload.get("approval_status", "pending")
    
    # Render steps
    steps = payload.get("ordered_steps", [])
    steps_html = render_plan_steps(steps)
    
    # Render likely files
    files = payload.get("likely_files", [])
    files_html = render_file_list(files, "Likely Files")
    
    # Render tests
    tests = payload.get("likely_tests", [])
    tests_html = render_file_list(tests, "Relevant Tests")
    
    # Render risk notes
    risks = payload.get("risk_notes", [])
    risks_html = render_risk_notes(risks)
    
    approval_class = f"approval-{approval_status}"
    
    return f"""
        <div class="plan-detail {approval_class}">
            <div class="plan-header">
                <h2>Fix Plan</h2>
                <span class="approval-status status-{approval_status}">{escape_html(approval_status.upper())}</span>
            </div>
            
            <div class="plan-summary">
                <p>{summary}</p>
                <div class="plan-metrics">
                    <div class="metric">
                        <label>Confidence:</label>
                        <span>{confidence:.0%}</span>
                    </div>
                    <div class="metric">
                        <label>Complexity:</label>
                        <span>{complexity}</span>
                    </div>
                </div>
            </div>
            
            <div class="root-cause">
                <h3>Likely Root Cause</h3>
                <p>{root_cause}</p>
            </div>
            
            <div class="plan-steps">
                <h3>Ordered Steps ({len(steps)})</h3>
                {steps_html}
            </div>
            
            <div class="plan-files">
                {files_html}
                {tests_html}
            </div>
            
            <div class="plan-risks">
                <h3>Risk Notes</h3>
                {risks_html}
            </div>
        </div>
    """


def render_plan_steps(steps: list[dict]) -> str:
    """Render plan steps as a numbered list."""
    if not steps:
        return '<div class="empty-state">No steps defined</div>'
    
    items = []
    for step in steps:
        step_num = step.get("step_number", 0)
        action = escape_html(step.get("action", "unknown"))
        description = escape_html(step.get("description", ""))
        risk = step.get("risk_level", "unknown")
        target_files = step.get("target_files", [])
        
        files_preview = ", ".join(target_files[:3]) if target_files else "No specific files"
        if len(target_files) > 3:
            files_preview += f" (+{len(target_files) - 3} more)"
        
        items.append(f"""
            <div class="step-item step-risk-{risk}">
                <div class="step-number">{step_num}</div>
                <div class="step-content">
                    <div class="step-header">
                        <span class="step-action">{action}</span>
                        <span class="step-risk risk-{risk}">{risk}</span>
                    </div>
                    <p class="step-description">{description}</p>
                    <div class="step-files">Target: {escape_html(files_preview)}</div>
                </div>
            </div>
        """)
    
    return f'<div class="steps-list">{"".join(items)}</div>'


def render_file_list(files: list[str], title: str) -> str:
    """Render a list of files."""
    if not files:
        return f'<div class="file-section"><h3>{title}</h3><div class="empty-state">No files identified</div></div>'
    
    items = [f'<li class="file-item">{escape_html(f)}</li>' for f in files[:10]]
    more = f'<li class="file-more">...and {len(files) - 10} more</li>' if len(files) > 10 else ""
    
    return f"""
        <div class="file-section">
            <h3>{title} ({len(files)})</h3>
            <ul class="file-list">
                {''.join(items)}
                {more}
            </ul>
        </div>
    """


def render_risk_notes(risks: list[str]) -> str:
    """Render risk notes."""
    if not risks:
        return '<div class="empty-state">No significant risks identified</div>'
    
    items = [f'<li class="risk-item">{escape_html(risk)}</li>' for risk in risks]
    return f'<ul class="risk-list">{"".join(items)}</ul>'


def render_dashboard_stats(stats: dict) -> str:
    """Render dashboard statistics."""
    return f"""
        <div class="dashboard-stats">
            <div class="stat-card">
                <span class="stat-value">{stats.get('total', 0)}</span>
                <span class="stat-label">Total Tasks</span>
            </div>
            <div class="stat-card">
                <span class="stat-value">{stats.get('queued', 0)}</span>
                <span class="stat-label">Queued</span>
            </div>
            <div class="stat-card">
                <span class="stat-value">{stats.get('in_progress', 0)}</span>
                <span class="stat-label">In Progress</span>
            </div>
            <div class="stat-card stat-success">
                <span class="stat-value">{stats.get('completed', 0)}</span>
                <span class="stat-label">Completed</span>
            </div>
            <div class="stat-card stat-danger">
                <span class="stat-value">{stats.get('failed', 0)}</span>
                <span class="stat-label">Failed</span>
            </div>
            <div class="stat-card stat-warning">
                <span class="stat-value">{stats.get('paused', 0)}</span>
                <span class="stat-label">Paused</span>
            </div>
        </div>
    """

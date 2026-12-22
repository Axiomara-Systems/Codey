"""FastAPI UI entrypoint for Cody."""

from pathlib import Path
import logging
import os
import textwrap

from . import config, llm, sandbox, status, tasks, ui_helpers, workspaces

# Configure logging to see LLM routing details
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:     %(message)s",
)


def _build_router() -> llm.LLMRouter:
    return llm.LLMRouter(
        intent_client=llm.OllamaClient(
            config.DEFAULT_SETTINGS.ollama_intent_url,
            timeout=config.DEFAULT_SETTINGS.ollama_intent_timeout_seconds,
        ),
        primary_client=llm.OllamaClient(
            config.DEFAULT_SETTINGS.ollama_primary_url,
            timeout=config.DEFAULT_SETTINGS.ollama_primary_timeout_seconds,
        ),
        fallback_client=llm.OllamaClient(
            config.DEFAULT_SETTINGS.ollama_fallback_url,
            timeout=config.DEFAULT_SETTINGS.ollama_fallback_timeout_seconds,
        ),
        intent_model=config.DEFAULT_SETTINGS.intent_model,
        primary_model=config.DEFAULT_SETTINGS.primary_model,
        fallback_model=config.DEFAULT_SETTINGS.fallback_model,
    )


ROUTER = _build_router()
TASK_STORE = tasks.TaskStore(config.DEFAULT_SETTINGS.task_store_path)
from . import loop as codey_loop_module  # noqa: E402

from .knowledge.base import KnowledgeBase, repos_from_env  # noqa: E402

KNOWLEDGE = KnowledgeBase(repos_from_env(), Path(config.DEFAULT_SETTINGS.task_store_path).parent / "knowledge")
CODEY_LOOP = codey_loop_module.CodeyLoop(
    TASK_STORE,
    knowledge=KNOWLEDGE if KNOWLEDGE.names() else None,
    state_path=Path(config.DEFAULT_SETTINGS.task_store_path).parent / "loop_state.json",
    schedule=codey_loop_module.schedule_from_env(),
)

try:
    from fastapi import FastAPI
    from fastapi import HTTPException
    from fastapi.responses import HTMLResponse
    from pydantic import BaseModel
except ImportError:
    FastAPI = None
    HTMLResponse = None
    HTTPException = Exception
    BaseModel = object

app = None


def render_chat_page() -> str:
    """Render a lightweight in-browser chat client for the /chat API."""

    return textwrap.dedent(
        """\
        <!doctype html>
        <html lang="en">
          <head>
            <meta charset="utf-8" />
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>Cody Chat</title>
            <style>
              :root {
                color-scheme: light dark;
                font-family: Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
              }
              body {
                margin: 0;
                padding: 24px;
                background: #0b1020;
                color: #eef2ff;
              }
              .chat {
                margin: 0 auto;
                max-width: 820px;
                background: #141b34;
                border: 1px solid #334155;
                border-radius: 12px;
                padding: 16px;
              }
              #log {
                min-height: 320px;
                max-height: 56vh;
                overflow-y: auto;
                padding: 12px;
                border-radius: 8px;
                background: #020617;
                margin-bottom: 12px;
              }
              .message {
                margin: 0 0 10px;
                line-height: 1.4;
              }
              .user { color: #7dd3fc; }
              .assistant { color: #c4b5fd; }
              form { display: flex; gap: 8px; }
              input {
                flex: 1;
                border-radius: 8px;
                border: 1px solid #475569;
                padding: 10px 12px;
                background: #0f172a;
                color: #e2e8f0;
              }
              button {
                border: 0;
                border-radius: 8px;
                padding: 10px 16px;
                background: #2563eb;
                color: white;
                cursor: pointer;
              }
            </style>
          </head>
          <body>
            <main class="chat">
              <h1>Cody Chat</h1>
              <div id="log" aria-live="polite"></div>
              <form id="chat-form">
                <input id="message" autocomplete="off" placeholder="Ask Cody for coding help..." required />
                <button type="submit">Send</button>
              </form>
            </main>
            <script>
              const log = document.getElementById('log');
              const form = document.getElementById('chat-form');
              const input = document.getElementById('message');

              const append = (role, content) => {
                const p = document.createElement('p');
                p.className = `message ${role}`;
                p.textContent = `${role === 'user' ? 'You' : 'Cody'}: ${content}`;
                log.appendChild(p);
                log.scrollTop = log.scrollHeight;
              };

              form.addEventListener('submit', async (event) => {
                event.preventDefault();
                const message = input.value.trim();
                if (!message) return;
                append('user', message);
                input.value = '';

                try {
                  const response = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'content-type': 'application/json' },
                    body: JSON.stringify({ message }),
                  });
                  const data = await response.json();
                  append('assistant', `${data.reply} [${data.provider}]`);
                } catch (error) {
                  append('assistant', `Request failed: ${error}`);
                }
              });
            </script>
          </body>
        </html>
        """
    )


if FastAPI:
    app = FastAPI(title="Cody API UI")
    from . import api_auth

    api_auth.install(app)

    @app.on_event("startup")
    async def _start_loop() -> None:
        if codey_loop_module.enabled_from_env():
            CODEY_LOOP.start()

    @app.on_event("shutdown")
    async def _stop_loop() -> None:
        await CODEY_LOOP.stop()

    @app.get("/loop/status")
    def loop_status() -> dict:
        return CODEY_LOOP.status()

    def _knowledge_index(repo: str):
        try:
            return KNOWLEDGE.index(repo)
        except KeyError:
            raise HTTPException(status_code=404, detail=f"unknown repository: {repo}")

    @app.get("/knowledge")
    def knowledge_overview() -> dict:
        return {"repos": KNOWLEDGE.names(), "stats": KNOWLEDGE.stats() if KNOWLEDGE.names() else {}}

    @app.post("/knowledge/{repo}/refresh")
    def knowledge_refresh(repo: str) -> dict:
        return _knowledge_index(repo).refresh().to_dict()

    @app.get("/knowledge/{repo}/symbols")
    def knowledge_symbols(repo: str, name: str = "", path: str = "", line: int = 0) -> dict:
        index = _knowledge_index(repo)
        if path and line:
            return {"symbols": index.symbol_at(path, line)}
        if path:
            return {"symbols": index.symbols_for_file(path)}
        if name:
            return {"symbols": index.find_symbol(name) or index.search_symbols(name)}
        raise HTTPException(status_code=400, detail="give name, path, or path and line")

    @app.get("/knowledge/{repo}/context")
    def knowledge_context(repo: str, paths: str) -> dict:
        return _knowledge_index(repo).context_for([p for p in paths.split(",") if p])

    class NoteRequest(BaseModel):
        topic: str
        body: str
        path: str = ""
        symbol: str = ""
        source: str = ""

    @app.post("/knowledge/{repo}/notes")
    def knowledge_add_note(repo: str, note: NoteRequest) -> dict:
        try:
            return {"id": _knowledge_index(repo).add_note(note.topic, note.body, path=note.path,
                                                           symbol=note.symbol, source=note.source)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))


    class ChatRequest(BaseModel):
        message: str


    class RunRequest(BaseModel):
        code: str
        language: str = "python"


    class TaskCreateRequest(BaseModel):
        task_type: str
        source_product: str = "unknown"
        title: str
        description: str = ""
        conversation_id: str = ""
        workspace_ref: str = ""
        repo_ref: str = ""
        attachments: list[str] = []
        task_payload: dict = {}
        priority: str = "normal"
        approval_mode: str = "manual"
        requested_by_client_id: str


    class TaskCancelRequest(BaseModel):
        reason: str = "Cancelled by operator."


    class WorkspaceInspectRequest(BaseModel):
        workspace_ref: str


    class WorkspaceTreeRequest(BaseModel):
        workspace_ref: str
        relative_path: str = ""
        max_depth: int = 3
        limit: int = 200


    class WorkspaceSearchRequest(BaseModel):
        workspace_ref: str
        pattern: str
        limit: int = 50


    class WorkspaceReadRequest(BaseModel):
        workspace_ref: str
        path: str
        max_bytes: int = 65536


    class WorkspaceTestsRequest(BaseModel):
        workspace_ref: str
        limit: int = 100


    class TaskPlanRequest(BaseModel):
        task_id: str


    class PlanApprovalRequest(BaseModel):
        approved_by: str = "operator"


    class PlanRejectionRequest(BaseModel):
        reason: str = "Plan rejected by operator."


    class PatchExecutionRequest(BaseModel):
        patches: list[dict]


    class VerificationRequest(BaseModel):
        command_type: str = "test"
        command: str
        cwd: str = ""
        timeout_seconds: int = 60


    class PauseTaskRequest(BaseModel):
        reason: str = "Paused by operator."


    class ResumeTaskRequest(BaseModel):
        pass


    @app.get("/health")
    def health() -> dict:
        return status.get_runtime_status()


    @app.get("/", response_class=HTMLResponse)
    def chat_ui() -> str:
        return render_chat_page()


    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        """Render operator dashboard with task list and stats."""
        return render_dashboard_page()


    @app.get("/tasks", response_class=HTMLResponse)
    def tasks_list(status_filter: str = "") -> str:
        """Render task list page."""
        return render_tasks_list_page(status_filter)


    @app.get("/tasks/{task_id}/view", response_class=HTMLResponse)
    def task_detail_view(task_id: str) -> str:
        """Render task detail page."""
        return render_task_detail_page(task_id)


    @app.get("/tasks/{task_id}/plan/view", response_class=HTMLResponse)
    def view_plan(task_id: str) -> str:
        """Render fix plan detail page."""
        return render_plan_view_page(task_id)


    @app.get("/status")
    def status_endpoint() -> dict:
        runtime_status = status.get_runtime_status()
        return {
            "status": runtime_status["status"],
            "runtime": runtime_status,
            "phase_1": status.get_phase_1_status(),
            "phase_2": status.get_phase_2_status(),
            "phase_3": status.get_phase_3_status(),
        }


    @app.post("/chat")
    def chat(body: ChatRequest) -> dict:
        return ROUTER.route_chat(body.message, recipient="api-http")


    @app.post("/run")
    def run_code(body: RunRequest) -> dict:
        """Execute code in the Docker sandbox."""
        if body.language != "python":
            return {"ok": False, "error": "unsupported_language", "message": "Only Python is supported"}
        result = sandbox.run_python_in_docker(body.code)
        return result


    @app.post("/tasks")
    def create_task(body: TaskCreateRequest) -> dict:
        try:
            return TASK_STORE.create_task(
                {
                    "task_type": body.task_type,
                    "source_product": body.source_product,
                    "title": body.title,
                    "description": body.description,
                    "conversation_id": body.conversation_id,
                    "workspace_ref": body.workspace_ref,
                    "repo_ref": body.repo_ref,
                    "attachments": body.attachments,
                    "task_payload": body.task_payload,
                    "priority": body.priority,
                    "approval_mode": body.approval_mode,
                    "requested_by_client_id": body.requested_by_client_id,
                }
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        try:
            return TASK_STORE.get_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.get("/tasks/{task_id}/events")
    def get_task_events(task_id: str, limit: int = 100) -> list[dict]:
        try:
            return TASK_STORE.list_events(task_id, limit=limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/cancel")
    def cancel_task(task_id: str, body: TaskCancelRequest) -> dict:
        try:
            return TASK_STORE.cancel_task(task_id, reason=body.reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/triage")
    def triage_task(task_id: str) -> dict:
        try:
            return TASK_STORE.triage_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/trace")
    def execute_tracing(task_id: str) -> dict:
        """Execute tracing plan for a triaged task.

        Slice 7: Uses CodeTracer to analyze bug context and find root cause.
        """
        try:
            return TASK_STORE.execute_tracing(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.get("/tasks/{task_id}/artifacts")
    def list_task_artifacts(task_id: str) -> list[dict]:
        try:
            return TASK_STORE.list_artifacts(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.get("/tasks/{task_id}/artifacts/{artifact_type}")
    def get_task_artifact(task_id: str, artifact_type: str) -> dict:
        try:
            return TASK_STORE.get_artifact(task_id, artifact_type)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/plan")
    def plan_task(task_id: str) -> dict:
        """Create a supervised fix plan for a triaged task.

        Slice 6: This is read-only planning. No write capability is used.
        """
        try:
            return TASK_STORE.plan_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/reset")
    def reset_task(task_id: str) -> dict:
        """Reset a task status to allow retry after execution failure.
        
        This is used when patch application fails and we want to try again
        with different patches.
        """
        try:
            return TASK_STORE.reset_task_for_retry(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/approve")
    def approve_plan(task_id: str, body: PlanApprovalRequest) -> dict:
        """Approve a fix plan for implementation.

        Slice 6: Approval is recorded but no write capability is enabled yet.
        """
        try:
            return TASK_STORE.approve_plan(task_id, approved_by=body.approved_by)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/reject")
    def reject_plan(task_id: str, body: PlanRejectionRequest) -> dict:
        """Reject a fix plan and return to triaged state."""
        try:
            return TASK_STORE.reject_plan(task_id, reason=body.reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/execute")
    def execute_patch(task_id: str, body: PatchExecutionRequest) -> dict:
        """Execute a patch on an approved task.

        Slice 7: Requires plan_approved status. All patches are recorded.
        """
        try:
            return TASK_STORE.execute_patch(task_id, body.patches)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/verify")
    def run_verification(task_id: str, body: VerificationRequest) -> dict:
        """Run a verification command for a task.

        Slice 7: Records verification results as artifacts.
        """
        try:
            return TASK_STORE.run_verification(
                task_id,
                body.command_type,
                body.command,
                cwd=body.cwd,
                timeout_seconds=body.timeout_seconds,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/pause")
    def pause_task(task_id: str, body: PauseTaskRequest) -> dict:
        """Pause a task (Slice 8: Orty integration)."""
        try:
            return TASK_STORE.pause_task(task_id, reason=body.reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/tasks/{task_id}/resume")
    def resume_task(task_id: str, body: ResumeTaskRequest) -> dict:
        """Resume a paused task (Slice 8: Orty integration)."""
        try:
            return TASK_STORE.resume_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/workspaces/inspect")
    def inspect_workspace(body: WorkspaceInspectRequest) -> dict:
        try:
            return workspaces.inspect_workspace(body.workspace_ref)
        except workspaces.WorkspaceBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/workspaces/tree")
    def workspace_tree(body: WorkspaceTreeRequest) -> dict:
        try:
            return workspaces.list_workspace_tree(
                body.workspace_ref,
                relative_path=body.relative_path,
                max_depth=body.max_depth,
                limit=body.limit,
            )
        except workspaces.WorkspaceBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/workspaces/search")
    def workspace_search(body: WorkspaceSearchRequest) -> dict:
        try:
            return workspaces.search_workspace(
                body.workspace_ref,
                body.pattern,
                limit=body.limit,
            )
        except workspaces.WorkspaceBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/workspaces/read")
    def workspace_read(body: WorkspaceReadRequest) -> dict:
        try:
            return workspaces.read_workspace_file(
                body.workspace_ref,
                body.path,
                max_bytes=body.max_bytes,
            )
        except workspaces.WorkspaceBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


    @app.post("/workspaces/tests")
    def workspace_tests(body: WorkspaceTestsRequest) -> dict:
        try:
            return workspaces.discover_workspace_tests(
                body.workspace_ref,
                limit=body.limit,
            )
        except workspaces.WorkspaceBoundaryError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (NotADirectoryError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def render_dashboard_page() -> str:
    """Render operator dashboard with task list and statistics."""
    # Get all tasks
    import os
    from pathlib import Path
    
    tasks_dir = Path(config.DEFAULT_SETTINGS.task_store_path)
    all_tasks = []
    stats = {"total": 0, "queued": 0, "in_progress": 0, "completed": 0, "failed": 0, "paused": 0}
    
    if tasks_dir.exists():
        for task_dir in tasks_dir.iterdir():
            if task_dir.is_dir():
                task_file = task_dir / "task.json"
                if task_file.exists():
                    import json
                    task = json.loads(task_file.read_text())
                    all_tasks.append(task)
                    
                    status = task.get("status", "")
                    stats["total"] += 1
                    if status == "queued":
                        stats["queued"] += 1
                    elif status in ("triaged", "planned", "plan_approved", "executing", "verifying"):
                        stats["in_progress"] += 1
                    elif status == "completed":
                        stats["completed"] += 1
                    elif status in ("execution_failed", "verification_failed"):
                        stats["failed"] += 1
                    elif status == "paused":
                        stats["paused"] += 1
    
    # Sort by updated_at descending
    all_tasks.sort(key=lambda t: t.get("updated_at", 0), reverse=True)
    
    stats_html = ui_helpers.render_dashboard_stats(stats)
    tasks_html = ui_helpers.render_task_list(all_tasks[:50])  # Limit to 50
    
    return f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Codey Operator Dashboard</title>
    <style>
        :root {{
            --bg-primary: #0f172a;
            --bg-secondary: #1e293b;
            --text-primary: #f1f5f9;
            --text-secondary: #94a3b8;
            --border: #334155;
            --accent: #3b82f6;
            --success: #22c55e;
            --warning: #f59e0b;
            --danger: #ef4444;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.6;
        }}
        .container {{ max-width: 1400px; margin: 0 auto; padding: 24px; }}
        h1 {{ font-size: 1.75rem; margin-bottom: 24px; }}
        h2 {{ font-size: 1.25rem; margin: 24px 0 16px; color: var(--text-secondary); }}
        
        .dashboard-stats {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 16px;
            margin-bottom: 32px;
        }}
        .stat-card {{
            background: var(--bg-secondary);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 20px;
            text-align: center;
        }}
        .stat-value {{ font-size: 2rem; font-weight: bold; display: block; }}
        .stat-label {{ color: var(--text-secondary); font-size: 0.875rem; }}
        .stat-success .stat-value {{ color: var(--success); }}
        .stat-danger .stat-value {{ color: var(--danger); }}
        .stat-warning .stat-value {{ color: var(--warning); }}
        
        .task-list {{
            width: 100%;
            border-collapse: collapse;
            background: var(--bg-secondary);
            border-radius: 12px;
            overflow: hidden;
        }}
        .task-list th, .task-list td {{
            padding: 12px 16px;
            text-align: left;
            border-bottom: 1px solid var(--border);
        }}
        .task-list th {{ background: rgba(0,0,0,0.2); font-weight: 600; }}
        .task-list tr:hover {{ background: rgba(255,255,255,0.02); }}
        .task-list a {{ color: var(--accent); text-decoration: none; }}
        .task-list a:hover {{ text-decoration: underline; }}
        
        .status-badge {{
            display: inline-block;
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
        }}
        .status-gray {{ background: #475569; color: #f1f5f9; }}
        .status-blue {{ background: #1d4ed8; color: #dbeafe; }}
        .status-indigo {{ background: #4f46e5; color: #e0e7ff; }}
        .status-green {{ background: #16a34a; color: #dcfce7; }}
        .status-yellow {{ background: #ca8a04; color: #fef9c3; }}
        .status-red {{ background: #dc2626; color: #fee2e2; }}
        .status-orange {{ background: #ea580c; color: #ffedd5; }}
        .status-purple {{ background: #7c3aed; color: #ede9fe; }}
        
        .timestamp {{ color: var(--text-secondary); font-size: 0.875rem; }}
        .empty-state {{ padding: 40px; text-align: center; color: var(--text-secondary); }}
        
        .nav {{ margin-bottom: 24px; }}
        .nav a {{ color: var(--accent); text-decoration: none; margin-right: 16px; }}
        .nav a:hover {{ text-decoration: underline; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/dashboard">Dashboard</a>
            <a href="/tasks">All Tasks</a>
            <a href="/">Chat</a>
        </div>
        <h1>Codey Operator Dashboard</h1>
        {stats_html}
        <h2>Recent Tasks</h2>
        {tasks_html}
    </div>
</body>
</html>"""


def render_tasks_list_page(status_filter: str = "") -> str:
    """Render all tasks list page."""
    import os
    from pathlib import Path
    import json
    
    tasks_dir = Path(config.DEFAULT_SETTINGS.task_store_path)
    all_tasks = []
    
    if tasks_dir.exists():
        for task_dir in tasks_dir.iterdir():
            if task_dir.is_dir():
                task_file = task_dir / "task.json"
                if task_file.exists():
                    task = json.loads(task_file.read_text())
                    if not status_filter or task.get("status") == status_filter:
                        all_tasks.append(task)
    
    all_tasks.sort(key=lambda t: t.get("updated_at", 0), reverse=True)
    tasks_html = ui_helpers.render_task_list(all_tasks)
    
    return f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8" />
    <title>All Tasks - Codey</title>
    <link rel="stylesheet" href="/dashboard" />
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/dashboard">Dashboard</a>
            <a href="/tasks">All Tasks</a>
            <a href="/">Chat</a>
        </div>
        <h1>All Tasks</h1>
        {tasks_html}
    </div>
</body>
</html>"""


def render_task_detail_page(task_id: str) -> str:
    """Render task detail page."""
    from pathlib import Path
    import json
    
    tasks_dir = Path(config.DEFAULT_SETTINGS.task_store_path)
    task_file = tasks_dir / task_id / "task.json"
    
    if not task_file.exists():
        return f"""<!doctype html><html><head><title>Task Not Found</title></head>
        <body><div class="container"><h1>Task Not Found</h1><p>Task {task_id} does not exist.</p>
        <a href="/dashboard">Back to Dashboard</a></div></body></html>"""
    
    task = json.loads(task_file.read_text())
    
    # Get artifacts
    artifacts = []
    artifacts_dir = tasks_dir / task_id / "artifacts"
    if artifacts_dir.exists():
        for artifact_file in artifacts_dir.glob("*.json"):
            artifacts.append(json.loads(artifact_file.read_text()))
    
    # Get events
    events = []
    events_file = tasks_dir / task_id / "events.jsonl"
    if events_file.exists():
        for line in events_file.read_text().splitlines():
            if line.strip():
                events.append(json.loads(line))
    
    detail_html = ui_helpers.render_task_detail(task, artifacts, events)
    
    return f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8" />
    <title>{ui_helpers.escape_html(task.get('title', 'Task'))} - Codey</title>
    <style>
        :root {{
            --bg-primary: #0f172a;
            --bg-secondary: #1e293b;
            --text-primary: #f1f5f9;
            --text-secondary: #94a3b8;
            --border: #334155;
            --accent: #3b82f6;
            --success: #22c55e;
            --warning: #f59e0b;
            --danger: #ef4444;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.6;
        }}
        .container {{ max-width: 1200px; margin: 0 auto; padding: 24px; }}
        .nav {{ margin-bottom: 24px; }}
        .nav a {{ color: var(--accent); text-decoration: none; margin-right: 16px; }}
        h1 {{ font-size: 1.75rem; margin-bottom: 16px; }}
        h2 {{ font-size: 1.25rem; margin: 24px 0 16px; color: var(--text-secondary); }}
        h3 {{ font-size: 1rem; margin: 16px 0 8px; }}
        
        .task-header {{ display: flex; align-items: center; gap: 16px; margin-bottom: 24px; }}
        .task-meta {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            background: var(--bg-secondary);
            padding: 20px;
            border-radius: 12px;
            margin-bottom: 24px;
        }}
        .meta-item label {{ color: var(--text-secondary); font-size: 0.875rem; display: block; }}
        
        .task-description, .task-status-reason {{
            background: var(--bg-secondary);
            padding: 20px;
            border-radius: 12px;
            margin-bottom: 24px;
        }}
        
        .task-actions {{
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
            margin-bottom: 24px;
            padding: 20px;
            background: var(--bg-secondary);
            border-radius: 12px;
        }}
        .inline-form {{ display: inline; }}
        .btn {{
            display: inline-block;
            padding: 10px 20px;
            border-radius: 8px;
            border: none;
            cursor: pointer;
            font-size: 0.875rem;
            text-decoration: none;
            background: var(--bg-primary);
            color: var(--text-primary);
            border: 1px solid var(--border);
        }}
        .btn:hover {{ opacity: 0.9; }}
        .btn-primary {{ background: var(--accent); border-color: var(--accent); }}
        .btn-success {{ background: var(--success); border-color: var(--success); }}
        .btn-danger {{ background: var(--danger); border-color: var(--danger); }}
        .btn-warning {{ background: var(--warning); border-color: var(--warning); color: #000; }}
        .btn-secondary {{ background: transparent; }}
        .btn-sm {{ padding: 6px 12px; font-size: 0.75rem; }}
        
        .artifacts-list, .events-timeline {{
            background: var(--bg-secondary);
            border-radius: 12px;
            padding: 20px;
        }}
        .artifact-item {{
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 12px;
            border-bottom: 1px solid var(--border);
        }}
        .artifact-item:last-child {{ border-bottom: none; }}
        .artifact-type {{
            background: var(--accent);
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
        }}
        .artifact-id {{ color: var(--text-secondary); font-size: 0.75rem; }}
        .artifact-time {{ color: var(--text-secondary); font-size: 0.75rem; margin-left: auto; }}
        
        .timeline-item {{
            display: flex;
            gap: 16px;
            padding: 12px 0;
        }}
        .timeline-marker {{
            width: 12px;
            height: 12px;
            border-radius: 50%;
            background: var(--accent);
            flex-shrink: 0;
            margin-top: 4px;
        }}
        .timeline-content {{ flex: 1; }}
        .timeline-header {{
            display: flex;
            justify-content: space-between;
            margin-bottom: 8px;
        }}
        .event-type {{ font-weight: 600; font-size: 0.875rem; }}
        .event-time {{ color: var(--text-secondary); font-size: 0.75rem; }}
        .timeline-message {{ color: var(--text-secondary); font-size: 0.875rem; }}
        
        .empty-state {{ padding: 20px; text-align: center; color: var(--text-secondary); }}
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/dashboard">Dashboard</a>
            <a href="/tasks">All Tasks</a>
            <a href="/">Chat</a>
        </div>
        {detail_html}
    </div>
</body>
</html>"""


def render_plan_view_page(task_id: str) -> str:
    """Render fix plan detail page."""
    from pathlib import Path
    import json
    
    tasks_dir = Path(config.DEFAULT_SETTINGS.task_store_path)
    plan_file = tasks_dir / task_id / "artifacts" / "fix_plan.json"
    
    if not plan_file.exists():
        return f"""<!doctype html><html><head><title>Plan Not Found</title></head>
        <body><div class="container"><h1>Plan Not Found</h1><p>No fix plan exists for task {task_id}.</p>
        <a href="/tasks/{task_id}">Back to Task</a></div></body></html>"""
    
    plan = json.loads(plan_file.read_text())
    plan_html = ui_helpers.render_plan_detail(plan)
    
    return f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8" />
    <title>Fix Plan - Codey</title>
    <style>
        :root {{
            --bg-primary: #0f172a;
            --bg-secondary: #1e293b;
            --text-primary: #f1f5f9;
            --text-secondary: #94a3b8;
            --border: #334155;
            --accent: #3b82f6;
            --success: #22c55e;
            --warning: #f59e0b;
            --danger: #ef4444;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.6;
        }}
        .container {{ max-width: 1000px; margin: 0 auto; padding: 24px; }}
        .nav {{ margin-bottom: 24px; }}
        .nav a {{ color: var(--accent); text-decoration: none; margin-right: 16px; }}
        h2 {{ font-size: 1.25rem; margin: 24px 0 16px; }}
        h3 {{ font-size: 1rem; margin: 16px 0 8px; }}
        
        .plan-detail {{
            background: var(--bg-secondary);
            border-radius: 12px;
            padding: 24px;
        }}
        .plan-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 24px;
        }}
        .approval-status {{
            padding: 6px 16px;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
        }}
        .approval-pending {{ background: var(--warning); color: #000; }}
        .approval-approved {{ background: var(--success); color: #fff; }}
        .approval-rejected {{ background: var(--danger); color: #fff; }}
        
        .plan-summary {{
            background: rgba(0,0,0,0.2);
            padding: 16px;
            border-radius: 8px;
            margin-bottom: 24px;
        }}
        .plan-metrics {{
            display: flex;
            gap: 24px;
            margin-top: 16px;
        }}
        .metric label {{ color: var(--text-secondary); font-size: 0.875rem; }}
        .metric span {{ font-weight: 600; margin-left: 8px; }}
        
        .root-cause {{
            background: rgba(59, 130, 246, 0.1);
            border: 1px solid var(--accent);
            padding: 16px;
            border-radius: 8px;
            margin-bottom: 24px;
        }}
        
        .steps-list {{ margin-bottom: 24px; }}
        .step-item {{
            display: flex;
            gap: 16px;
            padding: 16px;
            background: rgba(0,0,0,0.2);
            border-radius: 8px;
            margin-bottom: 12px;
            border-left: 4px solid var(--border);
        }}
        .step-risk-low {{ border-left-color: var(--success); }}
        .step-risk-medium {{ border-left-color: var(--warning); }}
        .step-risk-high {{ border-left-color: var(--danger); }}
        .step-number {{
            width: 32px;
            height: 32px;
            border-radius: 50%;
            background: var(--accent);
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            flex-shrink: 0;
        }}
        .step-content {{ flex: 1; }}
        .step-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 8px;
        }}
        .step-action {{ font-weight: 600; text-transform: uppercase; font-size: 0.875rem; }}
        .step-risk {{
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            text-transform: uppercase;
        }}
        .risk-low {{ background: var(--success); }}
        .risk-medium {{ background: var(--warning); color: #000; }}
        .risk-high {{ background: var(--danger); }}
        .step-description {{ color: var(--text-secondary); margin-bottom: 8px; }}
        .step-files {{ font-size: 0.875rem; color: var(--text-secondary); }}
        
        .file-section, .plan-risks {{
            background: rgba(0,0,0,0.2);
            padding: 16px;
            border-radius: 8px;
            margin-bottom: 16px;
        }}
        .file-list {{ list-style: none; }}
        .file-item {{
            padding: 8px;
            border-bottom: 1px solid var(--border);
            font-family: monospace;
            font-size: 0.875rem;
        }}
        .file-more {{ color: var(--text-secondary); font-style: italic; }}
        
        .risk-list {{ list-style: disc; padding-left: 20px; }}
        .risk-item {{ padding: 4px 0; color: var(--text-secondary); }}
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/dashboard">Dashboard</a>
            <a href="/tasks/{task_id}">Back to Task</a>
        </div>
        {plan_html}
    </div>
</body>
</html>"""


def main() -> None:
    """Start the FastAPI server using uvicorn."""
    if app is None:
        print("FastAPI/uvicorn not installed. Install requirements and run: python -m cody.api_ui")
        return

    try:
        import uvicorn
    except ImportError:
        print("uvicorn not installed. Install uvicorn and rerun.")
        return

    uvicorn.run("cody.api_ui:app", host=os.environ.get("CODEY_HOST", "127.0.0.1"), port=8000, reload=False)


if __name__ == "__main__":
    main()

"""FastAPI UI entrypoint for Cody."""

import logging
import textwrap

from . import config, llm, sandbox, status, tasks, workspaces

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
else:
    app = None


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

    uvicorn.run("cody.api_ui:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()

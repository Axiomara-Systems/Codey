"""NDJSON TCP server for Cody."""

import json
import socketserver
import uuid

from . import config, llm, sandbox, status, tasks, workspaces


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


TASK_STORE = tasks.TaskStore(config.DEFAULT_SETTINGS.task_store_path)


def process_request_line(
    raw: bytes,
    *,
    router: llm.LLMRouter | None = None,
    client_address: str = "tcp-client",
) -> dict | None:
    """Parse one NDJSON line and return the response body.

    Returns ``None`` for blank lines so callers can ignore them.
    """
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "error": "invalid_encoding"}

    line = decoded.strip()
    if not line:
        return None

    try:
        payload = json.loads(line)
    except json.JSONDecodeError:
        return {"ok": False, "error": "invalid_json"}

    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_message_type"}

    request_id = payload.get("request_id") or uuid.uuid4().hex
    return handle_command(
        payload,
        router=router,
        request_id=request_id,
        recipient=client_address,
    )


def handle_command(
    payload: dict,
    router: llm.LLMRouter | None = None,
    request_id: str | None = None,
    recipient: str = "unknown",
) -> dict:
    cmd = payload.get("cmd")
    if cmd == "ping":
        return {"ok": True, "reply": "pong"}
    if cmd == "run":
        if payload.get("language") != "python":
            return {"ok": False, "error": "unsupported_language"}
        return sandbox.run_python_in_docker(payload.get("code", ""))
    if cmd == "chat":
        active_router = router or _build_router()
        routed = active_router.route_chat(
            payload.get("message", ""), request_id=request_id, recipient=recipient
        )
        return {"ok": True, **routed}
    if cmd == "get_phase_1_status":
        return {"ok": True, "status": status.get_phase_1_status()}
    if cmd == "get_phase_2_status":
        return {"ok": True, "status": status.get_phase_2_status()}
    if cmd == "get_phase_3_status":
        return {"ok": True, "status": status.get_phase_3_status()}
    if cmd == "create_task":
        try:
            task = TASK_STORE.create_task(payload.get("task", {}))
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_request", "message": str(exc)}
        return {"ok": True, "task": task}
    if cmd == "get_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        try:
            task = TASK_STORE.get_task(task_id)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        return {"ok": True, "task": task}
    if cmd == "list_task_events":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        limit = int(payload.get("limit", 100))
        try:
            events = TASK_STORE.list_events(task_id, limit=limit)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        return {"ok": True, "events": events}
    if cmd == "cancel_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        reason = str(payload.get("reason", "Cancelled by operator.")).strip() or "Cancelled by operator."
        try:
            task = TASK_STORE.cancel_task(task_id, reason=reason)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        return {"ok": True, "task": task}
    if cmd == "triage_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        try:
            artifact = TASK_STORE.triage_task(task_id)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "artifact": artifact}
    if cmd == "list_task_artifacts":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        try:
            artifacts = TASK_STORE.list_artifacts(task_id)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        return {"ok": True, "artifacts": artifacts}
    if cmd == "get_task_artifact":
        task_id = str(payload.get("task_id", "")).strip()
        artifact_type = str(payload.get("artifact_type", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        if not artifact_type:
            return {"ok": False, "error": "missing_artifact_type"}
        try:
            artifact = TASK_STORE.get_artifact(task_id, artifact_type)
        except KeyError:
            return {"ok": False, "error": "artifact_not_found"}
        return {"ok": True, "artifact": artifact}
    if cmd == "inspect_workspace":
        try:
            return {"ok": True, "workspace": workspaces.inspect_workspace(str(payload.get("workspace_ref", "")))}
        except workspaces.WorkspaceBoundaryError as exc:
            return {"ok": False, "error": "workspace_boundary_violation", "message": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": "workspace_not_found", "message": str(exc)}
        except (NotADirectoryError, ValueError) as exc:
            return {"ok": False, "error": "invalid_workspace_request", "message": str(exc)}
    if cmd == "workspace_tree":
        try:
            return {
                "ok": True,
                "tree": workspaces.list_workspace_tree(
                    str(payload.get("workspace_ref", "")),
                    relative_path=str(payload.get("relative_path", "")),
                    max_depth=int(payload.get("max_depth", 3)),
                    limit=int(payload.get("limit", 200)),
                ),
            }
        except workspaces.WorkspaceBoundaryError as exc:
            return {"ok": False, "error": "workspace_boundary_violation", "message": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": "workspace_not_found", "message": str(exc)}
        except (NotADirectoryError, ValueError) as exc:
            return {"ok": False, "error": "invalid_workspace_request", "message": str(exc)}
    if cmd == "search_workspace":
        try:
            return {
                "ok": True,
                "results": workspaces.search_workspace(
                    str(payload.get("workspace_ref", "")),
                    str(payload.get("pattern", "")),
                    limit=int(payload.get("limit", 50)),
                ),
            }
        except workspaces.WorkspaceBoundaryError as exc:
            return {"ok": False, "error": "workspace_boundary_violation", "message": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": "workspace_not_found", "message": str(exc)}
        except (NotADirectoryError, ValueError) as exc:
            return {"ok": False, "error": "invalid_workspace_request", "message": str(exc)}
    if cmd == "read_workspace_file":
        try:
            return {
                "ok": True,
                "file": workspaces.read_workspace_file(
                    str(payload.get("workspace_ref", "")),
                    str(payload.get("path", "")),
                    max_bytes=int(payload.get("max_bytes", 65536)),
                ),
            }
        except workspaces.WorkspaceBoundaryError as exc:
            return {"ok": False, "error": "workspace_boundary_violation", "message": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": "workspace_not_found", "message": str(exc)}
        except (NotADirectoryError, ValueError) as exc:
            return {"ok": False, "error": "invalid_workspace_request", "message": str(exc)}
    if cmd == "discover_workspace_tests":
        try:
            return {
                "ok": True,
                "tests": workspaces.discover_workspace_tests(
                    str(payload.get("workspace_ref", "")),
                    limit=int(payload.get("limit", 100)),
                ),
            }
        except workspaces.WorkspaceBoundaryError as exc:
            return {"ok": False, "error": "workspace_boundary_violation", "message": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": "workspace_not_found", "message": str(exc)}
        except (NotADirectoryError, ValueError) as exc:
            return {"ok": False, "error": "invalid_workspace_request", "message": str(exc)}
    if cmd == "plan_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        try:
            artifact = TASK_STORE.plan_task(task_id)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "artifact": artifact}
    if cmd == "approve_plan":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        approved_by = str(payload.get("approved_by", "operator")).strip() or "operator"
        try:
            task = TASK_STORE.approve_plan(task_id, approved_by=approved_by)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "task": task}
    if cmd == "reject_plan":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        reason = str(payload.get("reason", "Plan rejected by operator.")).strip() or "Plan rejected by operator."
        try:
            task = TASK_STORE.reject_plan(task_id, reason=reason)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "task": task}
    if cmd == "execute_patch":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        patches_list = payload.get("patches", [])
        if not isinstance(patches_list, list):
            return {"ok": False, "error": "invalid_patches", "message": "patches must be a list"}
        try:
            artifact = TASK_STORE.execute_patch(task_id, patches_list)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "artifact": artifact}
    if cmd == "run_verification":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        command_type = str(payload.get("command_type", "test")).strip()
        command = str(payload.get("command", "")).strip()
        cwd = str(payload.get("cwd", "")).strip()
        timeout_seconds = int(payload.get("timeout_seconds", 60))
        if not command:
            return {"ok": False, "error": "missing_command", "message": "command is required"}
        try:
            artifact = TASK_STORE.run_verification(
                task_id, command_type, command, cwd=cwd, timeout_seconds=timeout_seconds
            )
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "artifact": artifact}
    if cmd == "pause_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        reason = str(payload.get("reason", "Paused by operator.")).strip() or "Paused by operator."
        try:
            task = TASK_STORE.pause_task(task_id, reason=reason)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "task": task}
    if cmd == "resume_task":
        task_id = str(payload.get("task_id", "")).strip()
        if not task_id:
            return {"ok": False, "error": "missing_task_id"}
        try:
            task = TASK_STORE.resume_task(task_id)
        except KeyError:
            return {"ok": False, "error": "task_not_found"}
        except ValueError as exc:
            return {"ok": False, "error": "invalid_task_state", "message": str(exc)}
        return {"ok": True, "task": task}
    return {"ok": False, "error": "unknown_command"}


class NDJSONRequestHandler(socketserver.StreamRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.router = _build_router()

    def handle(self) -> None:
        while True:
            raw = self.rfile.readline()
            if not raw:
                break

            response = process_request_line(
                raw,
                router=self.router,
                client_address=self.client_address[0] if self.client_address else "tcp-client",
            )
            if response is None:
                continue

            self._send_safe(response)

    def _send_safe(self, body: dict) -> None:
        try:
            self.wfile.write((json.dumps(body) + "\n").encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            # Client disconnected before reading response; that's fine.
            return


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def main() -> None:
    with ThreadedTCPServer((config.DEFAULT_SETTINGS.tcp_host, config.DEFAULT_SETTINGS.tcp_port), NDJSONRequestHandler) as server:
        print(f"Cody TCP server listening on {config.DEFAULT_SETTINGS.tcp_host}:{config.DEFAULT_SETTINGS.tcp_port}")
        server.serve_forever()


if __name__ == "__main__":
    main()

"""Runtime dependency checks for truthful Codey health reporting."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from urllib import error, parse, request

from . import config, sandbox


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CheckResult:
    """Serializable result for a runtime dependency check."""

    ok: bool
    status: str
    detail: str
    location: str | None = None

    def to_dict(self) -> dict:
        payload = {
            "ok": self.ok,
            "status": self.status,
            "detail": self.detail,
        }
        if self.location:
            payload["location"] = self.location
        return payload


def resolve_data_path(path_value: str) -> Path:
    """Resolve configured data paths relative to the project root."""

    candidate = Path(path_value).expanduser()
    if candidate.is_absolute():
        return candidate
    return PROJECT_ROOT / candidate


def check_docker_available(timeout_seconds: float = 5.0) -> CheckResult:
    """Check whether Docker is callable for sandbox execution."""

    resolution = sandbox.resolve_docker_command(timeout_seconds=timeout_seconds)
    if not resolution.ok:
        return CheckResult(
            ok=False,
            status=resolution.status,
            detail=resolution.detail,
        )

    return CheckResult(
        ok=True,
        status="success",
        detail=f"Docker available via {resolution.source} (server version {resolution.version}).",
    )


def check_git_available() -> CheckResult:
    """Check whether git is available for workspace isolation."""

    try:
        result = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            return CheckResult(
                ok=True,
                status="success",
                detail=f"Git available ({version}).",
            )
        else:
            return CheckResult(
                ok=False,
                status="unavailable",
                detail=f"Git returned non-zero: {result.stderr or result.stdout}",
            )
    except FileNotFoundError:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail="Git executable not found.",
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            ok=False,
            status="timeout",
            detail="Git probe timed out.",
        )
    except Exception as e:
        return CheckResult(
            ok=False,
            status="error",
            detail=f"Git check failed: {str(e)}",
        )


def check_writable_path(path_value: str) -> CheckResult:
    """Check whether the configured long-term memory path is writable."""

    resolved_path = resolve_data_path(path_value)
    probe_path = resolved_path.parent / ".codey-write-check"
    try:
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        probe_path.write_text("ok", encoding="utf-8")
        probe_path.unlink(missing_ok=True)
    except OSError as exc:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"Path is not writable: {exc}",
            location=str(resolved_path),
        )

    return CheckResult(
        ok=True,
        status="success",
        detail="Writable memory path verified.",
        location=str(resolved_path),
    )


def check_provider_reachable(
    name: str,
    endpoint: str | None,
    timeout_seconds: float = 3.0,
) -> CheckResult:
    """Check whether a configured provider endpoint is reachable."""

    if not endpoint:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"{name} provider endpoint is not configured.",
        )

    probe_url = _provider_probe_url(endpoint)
    request_obj = request.Request(probe_url, method="GET")
    try:
        with request.urlopen(request_obj, timeout=timeout_seconds) as response:
            status_code = getattr(response, "status", 200)
    except error.HTTPError as exc:
        return CheckResult(
            ok=False,
            status="execution_failed",
            detail=f"{name} provider responded with HTTP {exc.code}.",
            location=probe_url,
        )
    except TimeoutError:
        return CheckResult(
            ok=False,
            status="timeout",
            detail=f"{name} provider probe timed out.",
            location=probe_url,
        )
    except error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            return CheckResult(
                ok=False,
                status="timeout",
                detail=f"{name} provider probe timed out.",
                location=probe_url,
            )
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"{name} provider unreachable: {reason}",
            location=probe_url,
        )

    return CheckResult(
        ok=True,
        status="success",
        detail=f"{name} provider reachable (HTTP {status_code}).",
        location=probe_url,
    )


def check_model_available(
    name: str,
    endpoint: str | None,
    model: str | None,
    timeout_seconds: float = 5.0,
) -> CheckResult:
    """Check whether a configured Ollama model is available to the provider."""

    if not endpoint:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"{name} model provider endpoint is not configured.",
        )
    if not model:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"{name} model is not configured.",
        )

    probe_url = _provider_api_url(endpoint, "/api/show")
    payload = json.dumps({"model": model}).encode("utf-8")
    request_obj = request.Request(
        probe_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(request_obj, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        detail = _extract_ollama_error(body) or f"{name} model probe returned HTTP {exc.code}."
        if exc.code in {401, 403}:
            return CheckResult(
                ok=False,
                status="authentication_required",
                detail=f"{name} model unavailable: {detail}",
                location=probe_url,
            )
        return CheckResult(
            ok=False,
            status="unavailable" if exc.code == 404 else "execution_failed",
            detail=f"{name} model unavailable: {detail}",
            location=probe_url,
        )
    except TimeoutError:
        return CheckResult(
            ok=False,
            status="timeout",
            detail=f"{name} model probe timed out.",
            location=probe_url,
        )
    except error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            return CheckResult(
                ok=False,
                status="timeout",
                detail=f"{name} model probe timed out.",
                location=probe_url,
            )
        return CheckResult(
            ok=False,
            status="unavailable",
            detail=f"{name} model provider unreachable: {reason}",
            location=probe_url,
        )

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return CheckResult(
            ok=False,
            status="execution_failed",
            detail=f"{name} model probe returned invalid JSON.",
            location=probe_url,
        )

    remote_host = data.get("remote_host")
    remote_model = data.get("remote_model")
    if remote_host and remote_model:
        detail = f"{name} model available via {remote_host} ({remote_model})."
    else:
        detail = f"{name} model available."

    return CheckResult(
        ok=True,
        status="success",
        detail=detail,
        location=probe_url,
    )


def get_runtime_health(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get truthful runtime dependency state for the current configuration."""

    docker_check = check_docker_available()
    git_check = check_git_available()
    memory_check = check_writable_path(settings.long_term_memory_path)
    intent_routing_check = CheckResult(
        ok=True,
        status="success",
        detail="Heuristic intent routing is active; no intent model is required for current chat flow.",
    )
    provider_checks = {
        "intent": check_provider_reachable("intent", settings.ollama_intent_url).to_dict(),
        "primary": check_provider_reachable("primary", settings.ollama_primary_url).to_dict(),
        "fallback": check_provider_reachable("fallback", settings.ollama_fallback_url).to_dict(),
    }
    model_checks = {
        "primary": check_model_available(
            "primary",
            settings.ollama_primary_url,
            settings.primary_model,
        ).to_dict(),
        "fallback": check_model_available(
            "fallback",
            settings.ollama_fallback_url,
            settings.fallback_model,
        ).to_dict(),
    }
    ready_for_chat = model_checks["primary"]["ok"] or model_checks["fallback"]["ok"]
    ready_for_execution = docker_check.ok and git_check.ok and memory_check.ok
    overall_ok = ready_for_chat and ready_for_execution

    return {
        "service": "codey",
        "status": "ok" if overall_ok else "degraded",
        "ready_for_chat": ready_for_chat,
        "ready_for_execution": ready_for_execution,
        "checks": {
            "docker": docker_check.to_dict(),
            "git": git_check.to_dict(),
            "memory_path": memory_check.to_dict(),
            "intent_routing": intent_routing_check.to_dict(),
            "providers": provider_checks,
            "models": model_checks,
        },
    }


def _provider_probe_url(endpoint: str) -> str:
    """Convert a configured Ollama endpoint into a lightweight health probe URL."""

    return _provider_api_url(endpoint, "/api/tags")


def _provider_api_url(endpoint: str, api_path: str) -> str:
    """Convert a configured Ollama endpoint into a specific API URL."""

    parsed = parse.urlsplit(endpoint)
    path = parsed.path.rstrip("/")
    if path.endswith("/api/generate"):
        path = f"{path[:-len('/api/generate')]}{api_path}"
    elif not path or path == "/":
        path = api_path
    elif not path.endswith(api_path):
        path = f"{path}{api_path}" if path.startswith("/api/") else f"{path}{api_path}"

    return parse.urlunsplit(
        (parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment)
    )


def _extract_ollama_error(raw_body: str) -> str | None:
    """Extract a useful Ollama error message from an HTTP error body."""

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return raw_body.strip() or None

    error_message = payload.get("error")
    if isinstance(error_message, str) and error_message.strip():
        return error_message.strip()
    return raw_body.strip() or None

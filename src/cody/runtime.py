"""Runtime dependency checks for truthful Codey health reporting."""

from dataclasses import dataclass
from pathlib import Path
import subprocess
from urllib import error, parse, request

from . import config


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

    try:
        completed = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError:
        return CheckResult(
            ok=False,
            status="unavailable",
            detail="Docker executable not found.",
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            ok=False,
            status="timeout",
            detail="Docker version probe timed out.",
        )

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "Docker returned non-zero exit."
        return CheckResult(
            ok=False,
            status="execution_failed",
            detail=detail,
        )

    version = completed.stdout.strip() or "unknown"
    return CheckResult(
        ok=True,
        status="success",
        detail=f"Docker available (server version {version}).",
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


def get_runtime_health(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get truthful runtime dependency state for the current configuration."""

    docker_check = check_docker_available()
    memory_check = check_writable_path(settings.long_term_memory_path)
    provider_checks = {
        "intent": check_provider_reachable("intent", settings.ollama_intent_url).to_dict(),
        "primary": check_provider_reachable("primary", settings.ollama_primary_url).to_dict(),
        "fallback": check_provider_reachable("fallback", settings.ollama_fallback_url).to_dict(),
    }
    ready_for_chat = provider_checks["primary"]["ok"] or provider_checks["fallback"]["ok"]
    ready_for_execution = docker_check.ok and memory_check.ok
    overall_ok = ready_for_chat and ready_for_execution and provider_checks["intent"]["ok"]

    return {
        "service": "codey",
        "status": "ok" if overall_ok else "degraded",
        "ready_for_chat": ready_for_chat,
        "ready_for_execution": ready_for_execution,
        "checks": {
            "docker": docker_check.to_dict(),
            "memory_path": memory_check.to_dict(),
            "providers": provider_checks,
        },
    }


def _provider_probe_url(endpoint: str) -> str:
    """Convert a configured Ollama endpoint into a lightweight health probe URL."""

    parsed = parse.urlsplit(endpoint)
    path = parsed.path.rstrip("/")
    if path.endswith("/api/generate"):
        path = f"{path[:-len('/api/generate')]}/api/tags"
    elif not path or path == "/":
        path = "/api/tags"
    elif not path.endswith("/api/tags"):
        path = f"{path}/api/tags"

    return parse.urlunsplit(
        (parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment)
    )

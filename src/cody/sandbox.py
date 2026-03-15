"""Docker sandbox runner for executing Python code with strict restrictions."""

from dataclasses import dataclass
import os
import subprocess


@dataclass(frozen=True)
class DockerPolicy:
    """Policy configuration for Docker sandbox execution."""

    image: str = "python:3.12-alpine"
    timeout_seconds: int = 30  # Increased for complex code
    memory: str = "128m"
    cpus: str = "0.5"
    pids_limit: int = 64
    user: str = "65534:65534"
    network_none: bool = True
    read_only: bool = True
    cap_drop_all: bool = True

    def to_docker_flags(self) -> list[str]:
        """Generate Docker CLI flags from policy settings."""
        flags: list[str] = [
            "--rm",
            "--memory",
            self.memory,
            "--cpus",
            self.cpus,
            "--pids-limit",
            str(self.pids_limit),
            "--user",
            self.user,
            "--workdir",
            "/sandbox",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=16m",
            "--tmpfs",
            "/sandbox:rw,noexec,nosuid,size=16m",
        ]
        if self.network_none:
            flags.extend(["--network", "none"])
        if self.read_only:
            flags.append("--read-only")
        if self.cap_drop_all:
            flags.extend(["--cap-drop", "ALL"])
        return flags


@dataclass(frozen=True)
class DockerCommandResolution:
    """Resolved Docker invocation path for the current host environment."""

    ok: bool
    command_prefix: tuple[str, ...] = ()
    source: str = "none"
    status: str = "unavailable"
    detail: str = "Docker executable not found."
    version: str = ""


def resolve_docker_command(timeout_seconds: float = 5.0) -> DockerCommandResolution:
    """Resolve a working Docker command, falling back to WSL on Windows when needed."""

    last_failure = DockerCommandResolution(ok=False)
    for command_prefix, source in _docker_candidates():
        try:
            completed = subprocess.run(
                [*command_prefix, "version", "--format", "{{.Server.Version}}"],
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except FileNotFoundError:
            last_failure = DockerCommandResolution(
                ok=False,
                source=source,
                status="unavailable",
                detail=f"Docker command not found via {source}.",
            )
            continue
        except subprocess.TimeoutExpired:
            last_failure = DockerCommandResolution(
                ok=False,
                source=source,
                status="timeout",
                detail=f"Docker probe timed out via {source}.",
            )
            continue

        if completed.returncode == 0:
            return DockerCommandResolution(
                ok=True,
                command_prefix=tuple(command_prefix),
                source=source,
                status="success",
                detail=f"Docker available via {source}.",
                version=completed.stdout.strip() or "unknown",
            )

        detail = completed.stderr.strip() or completed.stdout.strip() or "Docker returned non-zero exit."
        last_failure = DockerCommandResolution(
            ok=False,
            source=source,
            status="execution_failed",
            detail=f"Docker probe failed via {source}: {detail}",
        )

    return last_failure


def _docker_candidates() -> list[tuple[list[str], str]]:
    candidates = [(["docker"], "host")]
    if os.name == "nt":
        candidates.append((["wsl", "-e", "docker"], "wsl"))
    return candidates


def run_python_in_docker(code: str, policy: DockerPolicy | None = None) -> dict:
    """Execute Python code in a Docker sandbox with the given policy.

    Args:
        code: Python code to execute.
        policy: Optional DockerPolicy configuration. Uses defaults if not provided.

    Returns:
        Dictionary with execution result containing 'ok', 'stdout', 'stderr', 'exit_code',
        or 'error' and 'message' on failure.
    """
    sandbox_policy = policy or DockerPolicy()
    docker_command = resolve_docker_command(timeout_seconds=sandbox_policy.timeout_seconds)
    if not docker_command.ok:
        error_code = "docker_not_available"
        if docker_command.status == "timeout":
            error_code = "sandbox_timeout"
        elif docker_command.status == "execution_failed":
            error_code = "docker_unavailable"
        return {
            "ok": False,
            "error": error_code,
            "message": docker_command.detail,
        }

    cmd: list[str] = [
        *docker_command.command_prefix,
        "run",
        *sandbox_policy.to_docker_flags(),
        sandbox_policy.image,
        "python",
        "-c",
        code,
    ]
    try:
        completed = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=sandbox_policy.timeout_seconds,
        )
    except FileNotFoundError:
        return {
            "ok": False,
            "error": "docker_not_available",
            "message": "Docker executable not found. Install Docker to use run command.",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": "sandbox_timeout",
            "message": "Sandbox execution exceeded timeout.",
        }

    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip() or "Sandbox execution failed."
        return {
            "ok": False,
            "error": "sandbox_execution_failed",
            "message": message,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "exit_code": completed.returncode,
        }

    return {
        "ok": True,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "exit_code": completed.returncode,
        "docker_source": docker_command.source,
    }

"""Machine-readable status tracking for Cody phases."""

from pathlib import Path

from . import config, runtime


def _resolve_changelog_path() -> Path:
    """Resolve CHANGELOG.md from the project root, independent of process CWD."""
    status_file = Path(__file__).resolve()
    for parent in status_file.parents:
        candidate = parent / "CHANGELOG.md"
        if candidate.exists():
            return candidate
    return status_file.parents[2] / "CHANGELOG.md"


CHANGELOG_PATH = _resolve_changelog_path()


def _version_headers() -> list[str]:
    """Get all version headers from CHANGELOG.md."""
    if not CHANGELOG_PATH.exists():
        return []
    return [
        line.strip()
        for line in CHANGELOG_PATH.read_text(encoding="utf-8").splitlines()
        if line.startswith("## [")
    ]


def _is_versioned_at_least(version_count: int) -> bool:
    """Check if CHANGELOG.md has at least the specified number of versions."""
    return len(_version_headers()) >= version_count


def get_runtime_status(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get truthful runtime dependency state."""

    return runtime.get_runtime_health(settings)


def get_phase_1_status(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get Phase 1 foundation hardening status.

    Returns:
        Dictionary with status checks and completion state.
    """
    runtime_status = get_runtime_status(settings)
    status: dict = {
        "tcp_contract_locked": True,
        "docker_policy_validated": runtime_status["checks"]["docker"]["ok"],
        "architecture_metadata_versioned": _is_versioned_at_least(1),
    }
    status["complete"] = all(status.values())
    return status


def get_phase_2_status(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get Phase 2 tooling and memory maturity status.

    Returns:
        Dictionary with status checks and completion state.
    """
    runtime_status = get_runtime_status(settings)
    provider_checks = runtime_status["checks"]["providers"]
    docker_ok = runtime_status["checks"]["docker"]["ok"]
    status: dict = {
        "tooling_contract_expanded": docker_ok and (
            provider_checks["primary"]["ok"] or provider_checks["fallback"]["ok"]
        ),
        "memory_quality_controls": runtime_status["checks"]["memory_path"]["ok"],
        "phase_2_metadata_versioned": _is_versioned_at_least(2),
    }
    status["complete"] = all(status.values())
    return status


def get_phase_3_status(settings: config.Settings = config.DEFAULT_SETTINGS) -> dict:
    """Get Phase 3 delivery and operator visibility status.

    Returns:
        Dictionary with status checks and completion state.
    """
    runtime_status = get_runtime_status(settings)
    status: dict = {
        "multi_phase_status_available": True,
        "tcp_contract_supports_phase_3": True,
        "phase_3_metadata_versioned": _is_versioned_at_least(3) and runtime_status["status"] in {"ok", "degraded"},
    }
    status["complete"] = all(status.values())
    return status

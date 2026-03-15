"""Configuration values for Cody."""

from dataclasses import dataclass
import os


def _get_env_url(key: str, default: str) -> str:
    """Get Ollama URL from environment or use default."""
    return os.environ.get(key, default)


def _get_env_value(key: str, default: str) -> str:
    """Get a generic configuration value from the environment or use a default."""

    return os.environ.get(key, default)


def _get_env_float(key: str, default: float) -> float:
    """Get a float configuration value from the environment or use a default."""

    raw = os.environ.get(key)
    if raw is None:
        return default
    return float(raw)


@dataclass(frozen=True)
class Settings:
    tcp_host: str = "0.0.0.0"
    tcp_port: int = 8888
    long_term_memory_path: str = "data/long_term_memory.json"
    task_store_path: str = "data/tasks"

    # All point to local Ollama server (configurable via environment variables)
    ollama_intent_url: str = None  # type: ignore
    ollama_primary_url: str = None  # type: ignore
    ollama_fallback_url: str = None  # type: ignore
    ollama_intent_timeout_seconds: float = None  # type: ignore
    ollama_primary_timeout_seconds: float = None  # type: ignore
    ollama_fallback_timeout_seconds: float = None  # type: ignore
    # Models (from your ollama list)
    intent_model: str = None  # type: ignore
    primary_model: str = None  # type: ignore
    fallback_model: str = None  # type: ignore


DEFAULT_SETTINGS = Settings(
    ollama_intent_url=_get_env_url("CODY_OLLAMA_INTENT_URL", "http://127.0.0.1:11434"),
    ollama_primary_url=_get_env_url("CODY_OLLAMA_PRIMARY_URL", "http://127.0.0.1:11434"),
    ollama_fallback_url=_get_env_url("CODY_OLLAMA_FALLBACK_URL", "http://127.0.0.1:11434"),
    ollama_intent_timeout_seconds=_get_env_float("CODY_OLLAMA_INTENT_TIMEOUT_SECONDS", 30.0),
    ollama_primary_timeout_seconds=_get_env_float("CODY_OLLAMA_PRIMARY_TIMEOUT_SECONDS", 30.0),
    ollama_fallback_timeout_seconds=_get_env_float("CODY_OLLAMA_FALLBACK_TIMEOUT_SECONDS", 30.0),
    intent_model=_get_env_value("CODY_OLLAMA_INTENT_MODEL", "qwen3:0.6b"),
    primary_model=_get_env_value("CODY_OLLAMA_PRIMARY_MODEL", "qwen3-coder:480b-cloud"),
    fallback_model=_get_env_value("CODY_OLLAMA_FALLBACK_MODEL", "deepseek-coder:6.7b"),
)

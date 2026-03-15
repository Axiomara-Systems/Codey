from importlib import reload


def test_model_defaults_match_expected_values(monkeypatch):
    monkeypatch.delenv("CODY_OLLAMA_INTENT_MODEL", raising=False)
    monkeypatch.delenv("CODY_OLLAMA_PRIMARY_MODEL", raising=False)
    monkeypatch.delenv("CODY_OLLAMA_FALLBACK_MODEL", raising=False)

    import cody.config as config

    reload(config)

    assert config.DEFAULT_SETTINGS.intent_model == "qwen3:0.6b"
    assert config.DEFAULT_SETTINGS.primary_model == "qwen3-coder:480b-cloud"
    assert config.DEFAULT_SETTINGS.fallback_model == "deepseek-coder:6.7b"
    assert config.DEFAULT_SETTINGS.ollama_primary_timeout_seconds == 30.0
    assert config.DEFAULT_SETTINGS.ollama_fallback_timeout_seconds == 30.0


def test_model_env_overrides_apply_cleanly(monkeypatch):
    monkeypatch.setenv("CODY_OLLAMA_INTENT_MODEL", "qwen2.5:3b")
    monkeypatch.setenv("CODY_OLLAMA_PRIMARY_MODEL", "qwen3-coder:480b-cloud")
    monkeypatch.setenv("CODY_OLLAMA_FALLBACK_MODEL", "qwen2.5:3b")
    monkeypatch.setenv("CODY_OLLAMA_PRIMARY_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("CODY_OLLAMA_FALLBACK_TIMEOUT_SECONDS", "120")

    import cody.config as config

    reload(config)

    assert config.DEFAULT_SETTINGS.intent_model == "qwen2.5:3b"
    assert config.DEFAULT_SETTINGS.primary_model == "qwen3-coder:480b-cloud"
    assert config.DEFAULT_SETTINGS.fallback_model == "qwen2.5:3b"
    assert config.DEFAULT_SETTINGS.ollama_primary_timeout_seconds == 45.0
    assert config.DEFAULT_SETTINGS.ollama_fallback_timeout_seconds == 120.0

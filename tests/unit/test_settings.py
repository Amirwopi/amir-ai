from app.config import Settings


def test_settings_load_and_normalize_environment(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:8080/v1/")
    monkeypatch.setenv("LLM_CONTEXT_SIZE", "4096")
    settings = Settings()

    assert settings.base_url == "http://127.0.0.1:8080/v1"
    assert settings.context_size == 4096


def test_settings_reject_invalid_base_url():
    try:
        Settings(base_url="localhost:8080/v1")
    except ValueError as exc:
        assert "base_url" in str(exc)
    else:
        raise AssertionError("invalid base URL was accepted")

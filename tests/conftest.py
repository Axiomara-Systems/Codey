import pytest


@pytest.fixture(autouse=True)
def _api_auth_off_unless_testing_it(request, monkeypatch):
    """Existing API tests call routes directly; the auth tests turn auth back on."""
    if request.module.__name__ != "test_api_auth":
        monkeypatch.setenv("CODEY_AUTH_DISABLED", "true")

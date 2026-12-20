import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from cody import api_auth, api_ui

TOKEN = "t" * 32


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("CODEY_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("CODEY_API_KEY", TOKEN)
    return TestClient(api_ui.app, follow_redirects=False)


def test_requests_without_a_token_are_refused(client):
    assert client.get("/tasks/x").status_code == 401
    assert client.post("/chat", json={"message": "hi"}).status_code == 401
    assert client.post("/run", json={"code": "print(1)"}).status_code == 401


def test_wrong_token_is_refused(client):
    assert client.get("/loop/status", headers={"Authorization": "Bearer " + "x" * 32}).status_code == 401


def test_bearer_token_is_accepted(client):
    assert client.get("/loop/status", headers={"Authorization": "Bearer " + TOKEN}).status_code == 200


def test_health_and_login_page_stay_public(client):
    assert client.get("/health").status_code == 200
    assert client.get("/login").status_code == 200


def test_browser_without_a_token_is_sent_to_the_login_page(client):
    r = client.get("/dashboard", headers={"accept": "text/html"})
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_login_sets_an_httponly_cookie_that_then_works(client):
    bad = client.post("/login", content="token=nope", headers={"content-type": "application/x-www-form-urlencoded"})
    assert bad.status_code == 401
    ok = client.post("/login", content="token=" + TOKEN, headers={"content-type": "application/x-www-form-urlencoded"})
    assert ok.status_code == 303
    assert "httponly" in ok.headers["set-cookie"].lower() and "samesite=strict" in ok.headers["set-cookie"].lower()
    assert client.get("/loop/status").status_code == 200


def test_no_configured_token_fails_closed(monkeypatch, tmp_path):
    monkeypatch.delenv("CODEY_AUTH_DISABLED", raising=False)
    monkeypatch.delenv("CODEY_API_KEY", raising=False)
    monkeypatch.setenv("CODEY_API_KEY_FILE", str(tmp_path / "missing"))
    c = TestClient(api_ui.app, follow_redirects=False)
    assert c.get("/loop/status").status_code == 503
    assert c.get("/health").status_code == 200


def test_a_short_token_counts_as_not_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("CODEY_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("CODEY_API_KEY", "short")
    assert api_auth.configured_token() is None


def test_token_can_come_from_a_file(monkeypatch, tmp_path):
    f = tmp_path / "api.token"
    f.write_text(TOKEN + "\n")
    monkeypatch.delenv("CODEY_API_KEY", raising=False)
    monkeypatch.setenv("CODEY_API_KEY_FILE", str(f))
    assert api_auth.configured_token() == TOKEN


def test_explicit_opt_out(monkeypatch):
    monkeypatch.setenv("CODEY_AUTH_DISABLED", "true")
    monkeypatch.delenv("CODEY_API_KEY", raising=False)
    assert TestClient(api_ui.app).get("/loop/status").status_code == 200

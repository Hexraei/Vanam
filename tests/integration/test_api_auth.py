"""JSON auth API: session, login, logout, header CSRF and Origin checks (plan Task 1)."""
from __future__ import annotations


def api_login(client, name="rani", password="rani-password-1"):
    return client.post("/api/login", json={"name": name, "password": password})


def test_session_requires_login(webenv):
    _, client = webenv
    assert client.get("/api/session").status_code == 401


def test_login_returns_user_and_csrf(webenv):
    _, client = webenv
    resp = api_login(client)
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["role"] == "ranger" and body["user"]["name"] == "rani"
    assert len(body["csrf"]) == 32
    assert "vanam_session" in resp.cookies
    session = client.get("/api/session").json()
    assert session["user"]["id"] == body["user"]["id"] and session["csrf"] == body["csrf"]


def test_login_wrong_password_403_with_message(webenv):
    _, client = webenv
    resp = api_login(client, password="wrong-password")
    assert resp.status_code == 403
    assert resp.json()["error"]
    assert "vanam_session" not in resp.cookies


def test_lockout_after_five_failures_is_reported(webenv):
    _, client = webenv
    for _ in range(5):
        api_login(client, password="wrong-password")
    resp = api_login(client, password="rani-password-1")
    assert resp.status_code == 403
    assert "locked" in resp.json()["error"].lower()


def test_logout_requires_csrf_header(webenv):
    _, client = webenv
    csrf = api_login(client).json()["csrf"]
    assert client.post("/api/logout").status_code == 403
    assert client.post("/api/logout", headers={"X-CSRF-Token": "0" * 32}).status_code == 403
    assert client.post("/api/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/session").status_code == 401


def test_foreign_origin_rejected(webenv):
    _, client = webenv
    csrf = api_login(client).json()["csrf"]
    resp = client.post("/api/logout", headers={"X-CSRF-Token": csrf,
                                                "Origin": "http://evil.test"})
    assert resp.status_code == 403
    assert client.get("/api/session").status_code == 200

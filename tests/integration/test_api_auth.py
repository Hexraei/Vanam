"""JSON auth API: session, login, logout, header CSRF and Origin checks (plan Task 1)."""
from __future__ import annotations


def api_login(client, name="rani", password="rani-password-1"):
    return client.post("/api/login", json={"name": name, "password": password})


def test_session_requires_login(webenv):
    _, client = webenv
    assert client.get("/api/session").status_code == 401


def test_login_returns_user_and_token(webenv):
    _, client = webenv
    resp = api_login(client)
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["role"] == "ranger" and body["user"]["name"] == "rani"
    assert len(body["token"]) >= 32
    assert "vanam_session" in resp.cookies
    session = client.get("/api/session").json()
    assert session == {"user": body["user"]}  # the token is shown once, at sign-in


def test_login_wrong_password_403_with_message(webenv):
    _, client = webenv
    resp = api_login(client, password="wrong-password")
    assert resp.status_code == 403
    assert resp.json()["error"]
    assert "vanam_session" not in resp.cookies


def test_lockout_after_five_failures_holds_and_is_not_announced(webenv):
    _, client = webenv
    for _ in range(5):
        api_login(client, password="wrong-password")
    bad = api_login(client, password="wrong-password")
    resp = api_login(client, password="rani-password-1")
    assert resp.status_code == 403                      # the lock itself still holds
    assert "vanam_session" not in resp.cookies
    # ... but it is worded like a wrong password, so names cannot be probed (D-162)
    assert resp.json() == bad.json() == api_login(client, name="nobody").json()
    assert "locked" not in resp.json()["error"].lower()


def test_logout_requires_token_header(webenv):
    _, client = webenv
    token = api_login(client).json()["token"]
    assert client.post("/api/logout").status_code == 403
    assert client.post("/api/logout", headers={"X-Vanam-Token": "0" * 32}).status_code == 403
    assert client.post("/api/logout", headers={"X-Vanam-Token": token}).status_code == 204
    assert client.get("/api/session").status_code == 401


def test_foreign_origin_rejected(webenv):
    _, client = webenv
    token = api_login(client).json()["token"]
    resp = client.post("/api/logout", headers={"X-Vanam-Token": token,
                                                "Origin": "http://evil.test"})
    assert resp.status_code == 403
    assert client.get("/api/session").status_code == 200

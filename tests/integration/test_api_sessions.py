"""Sessions end on the server, expire, and need more than the cookie to write (D-064)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fixtures.web import BASE_URL, client_for, make_client
from typer.testing import CliRunner

from vanam.cli import app as cli
from vanam.web.session import SESSION_COOKIE


def sign_in(client, name="rani"):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    assert resp.status_code == 200, resp.text
    return {"X-Vanam-Token": resp.json()["token"]}


@pytest.fixture
def clock(webenv):
    """Move the session clock forward: clock(minutes=5)."""
    _, client = webenv
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    client.app.state.web.sessions.clock = lambda: now[0]

    def advance(**delta):
        now[0] += timedelta(**delta)
    return advance


def test_cookie_is_dead_after_logout(webenv):
    _, client = webenv
    h = sign_in(client)
    cookie = client.cookies[SESSION_COOKIE]
    assert client.post("/api/logout", headers=h).status_code == 204
    thief = client_for(client.app)
    thief.cookies.set(SESSION_COOKIE, cookie)
    assert thief.get("/api/session").status_code == 401
    assert thief.get("/api/queue").status_code == 401


def test_logout_ends_only_that_session(webenv):
    _, client = webenv
    other = client_for(client.app)
    sign_in(other)
    client.post("/api/logout", headers=sign_in(client))
    assert other.get("/api/session").status_code == 200


def test_signing_in_again_ends_the_replaced_session(webenv):
    _, client = webenv
    sign_in(client)
    old = client.cookies[SESSION_COOKIE]
    sign_in(client, "perumal")
    thief = client_for(client.app)
    thief.cookies.set(SESSION_COOKIE, old)
    assert thief.get("/api/session").status_code == 401


def test_idle_session_ends_and_activity_extends_it(webenv, clock):
    _, client = webenv
    sign_in(client)
    clock(minutes=29)
    assert client.get("/api/queue").status_code == 200
    clock(minutes=29)
    assert client.get("/api/queue").status_code == 200
    clock(minutes=30)
    assert client.get("/api/queue").status_code == 401


@pytest.mark.parametrize("path", ["/api/status", "/api/session", "/api/imports"])
def test_background_polling_does_not_keep_a_session_alive(webenv, clock, path):
    _, client = webenv
    sign_in(client)
    clock(minutes=29)
    assert client.get(path).status_code == 200
    clock(minutes=1)
    assert client.get("/api/queue").status_code == 401


def test_session_ends_at_its_maximum_age_even_when_in_use(webenv, clock):
    _, client = webenv
    sign_in(client)
    for _ in range(12 * 60 // 20 - 1):
        clock(minutes=20)
        assert client.get("/api/queue").status_code == 200
    clock(minutes=20)
    assert client.get("/api/queue").status_code == 401


def test_restart_signs_everybody_out(webenv):
    project, client = webenv
    sign_in(client)
    restarted = make_client(project)
    restarted.cookies.set(SESSION_COOKIE, client.cookies[SESSION_COOKIE])
    assert restarted.get("/api/session").status_code == 401


def test_the_cookie_alone_cannot_write_and_never_reveals_the_token(webenv):
    _, client = webenv
    token = sign_in(client)["X-Vanam-Token"]
    for path in ("/api/session", "/api/status"):
        assert token not in client.get(path).text
    for headers in ({}, {"X-Vanam-Token": ""}, {"X-Vanam-Token": "x" * len(token)},
                    {"X-Vanam-Token": "é".encode()}):
        assert client.put("/api/me/lang", json={"lang": "en"},
                          headers=headers).status_code == 403


def test_a_token_belongs_to_one_session(webenv):
    _, client = webenv
    other = client_for(client.app)
    theirs = sign_in(other, "perumal")
    sign_in(client)
    assert client.put("/api/me/lang", json={"lang": "en"}, headers=theirs).status_code == 403


@pytest.mark.parametrize("change", [
    {"X-Vanam-Request": None}, {"X-Vanam-Request": "0"},
    {"Origin": None}, {"Origin": "null"}, {"Origin": "http://evil.example"},
    {"Origin": BASE_URL.replace("http:", "https:")},
    {"Origin": BASE_URL.replace("8090", "8091")},  # another program on this computer
    {"Origin": BASE_URL.replace("127.0.0.1", "localhost")},
    {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}])
def test_writes_need_the_guard_header_and_our_own_origin(webenv, change):
    _, client = webenv
    h = sign_in(client)
    for name, value in change.items():
        if value is None:
            del client.headers[name]
        else:
            client.headers[name] = value
    assert client.put("/api/me/lang", json={"lang": "en"}, headers=h).status_code == 403
    login = client.post("/api/login", json={"name": "rani", "password": "rani-password-1"})
    assert login.status_code == 403 and "set-cookie" not in login.headers
    assert client.get("/api/queue").status_code == 200  # reads are not affected


def test_same_origin_fetch_without_origin_header_is_accepted(webenv):
    _, client = webenv
    h = sign_in(client)
    del client.headers["Origin"]
    assert client.put("/api/me/lang", json={"lang": "en"},
                      headers={**h, "Sec-Fetch-Site": "same-origin"}).status_code == 204


# --- the limits are settings without a silent default ----------------------------------------

def serve(project):
    return CliRunner().invoke(cli, ["--project", str(project.root), "serve"])


@pytest.fixture
def served(project, monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda _app, **kw: calls.append(kw))
    return project, calls


def set_app(project, *lines):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + "\n".join(["", *lines, ""]),
                    encoding="utf-8")  # the template ends inside [app]


@pytest.mark.parametrize(("lines", "missing"), [
    ([], "session_idle_minutes"), (["session_max_hours = 12"], "session_idle_minutes"),
    (["session_idle_minutes = 30"], "session_max_hours")])
def test_serve_refuses_to_start_without_session_limits(served, lines, missing):
    project, calls = served
    set_app(project, *lines)
    result = serve(project)
    assert result.exit_code == 1 and missing in result.output and "[app]" in result.output
    assert calls == []


@pytest.mark.parametrize("bad", ["0", "-5", "true", "1.5", '"30"'])
def test_bad_session_limit_is_refused(served, bad):
    project, calls = served
    set_app(project, f"session_idle_minutes = {bad}", "session_max_hours = 12")
    result = serve(project)
    assert result.exit_code == 1 and "app.session_idle_minutes" in result.output
    assert calls == []


def test_serve_starts_on_loopback_with_limits_set(served):
    project, calls = served
    set_app(project, "session_idle_minutes = 30", "session_max_hours = 12")
    result = serve(project)
    assert result.exit_code == 0, result.output
    assert [(c["host"], c["port"], c["proxy_headers"]) for c in calls] \
        == [("127.0.0.1", 8090, False)]

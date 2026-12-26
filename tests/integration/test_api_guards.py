"""Host allowlist, security headers and the loopback-only rule (D-062, D-063)."""
from __future__ import annotations

import pytest
from fixtures.web import PORT, make_client
from typer.testing import CliRunner

from vanam.cli import app as cli


@pytest.mark.parametrize("host", [f"127.0.0.1:{PORT}", f"localhost:{PORT}"])
def test_own_host_is_served(webenv, host):
    _, client = webenv
    assert client.get("/api/mock", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", f"evil.example:{PORT}", "127.0.0.1", "localhost", f"127.0.0.1:{PORT + 1}",
    f"127.0.0.1.evil.example:{PORT}", f"localhost:{PORT}@evil.example", f"0.0.0.0:{PORT}", ""])
def test_foreign_host_is_refused(webenv, host):
    """DNS rebinding: a page on another name that resolves to 127.0.0.1 must get nothing."""
    _, client = webenv
    resp = client.get("/api/mock", headers={"Host": host})
    assert resp.status_code == 400
    assert resp.json() == {"detail": "request host is not allowed"}
    login = client.post("/api/login", headers={"Host": host},
                        json={"name": "rani", "password": "rani-password-1"})
    assert login.status_code == 400 and "set-cookie" not in login.headers


def test_two_host_headers_are_refused(webenv):
    _, client = webenv
    resp = client.get("/api/mock", headers=[("Host", f"127.0.0.1:{PORT}"),
                                            ("Host", "evil.example")])
    assert resp.status_code == 400


def assert_secured(resp):
    csp = resp.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe" not in csp
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["referrer-policy"] == "no-referrer"


def test_every_kind_of_response_has_security_headers(webenv, tmp_path, monkeypatch):
    project, client = webenv
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (static / "assets" / "a.js").write_text("1", encoding="utf-8")
    pages = make_client(project, static_dir=static)
    for path in ("/", "/review/5", "/assets/a.js", "/assets/none.js"):
        assert_secured(pages.get(path))
    for resp, status in (
            (client.get("/api/mock"), 200), (client.get("/api/session"), 401),
            (client.get("/api/none"), 404), (client.post("/api/login", json={}), 422),
            (client.get("/api/mock", headers={"Host": "evil.example"}), 400)):
        assert resp.status_code == status
        assert_secured(resp)
        assert "no-store" in resp.headers["cache-control"]


def test_unexpected_error_is_a_plain_500_with_headers(webenv, monkeypatch):
    _, client = webenv

    def boom(_conn):
        raise RuntimeError("secret path C:\\x")

    monkeypatch.setattr("vanam.web.api.meta._is_mock", boom)
    resp = client.get("/api/mock")
    assert resp.status_code == 500 and resp.json() == {"detail": "something went wrong"}
    assert_secured(resp)


@pytest.fixture
def served(project, monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda _app, **kw: calls.append(kw))
    return project, calls


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::", "vanam.example", ""])
def test_serve_refuses_other_addresses(served, host):
    project, calls = served
    result = CliRunner().invoke(cli, ["--project", str(project.root), "serve", "--host", host])
    assert result.exit_code == 1 and "127.0.0.1" in result.output
    assert calls == []



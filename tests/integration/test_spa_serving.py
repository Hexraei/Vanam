from __future__ import annotations

from fastapi.testclient import TestClient

from vanam.web.app import create_app

INDEX_BODY = "<!doctype html><html><body>SPA shell</body></html>"
ASSET_BODY = "console.log('a');"


def _make_static(root):
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text(INDEX_BODY, encoding="utf-8")
    (root / "assets" / "a.js").write_text(ASSET_BODY, encoding="utf-8")
    return root


def test_spa_fallback_serves_index_for_client_routes(project, tmp_path):
    static = _make_static(tmp_path / "static")
    client = TestClient(create_app(project, static_dir=static))
    resp = client.get("/review/5")
    assert resp.status_code == 200
    assert INDEX_BODY in resp.text
    assert resp.headers["cache-control"] == "no-cache"


def test_assets_served(project, tmp_path):
    static = _make_static(tmp_path / "static")
    client = TestClient(create_app(project, static_dir=static))
    resp = client.get("/assets/a.js")
    assert resp.status_code == 200
    assert resp.text == ASSET_BODY


def test_api_404_is_json_not_index(project, tmp_path):
    static = _make_static(tmp_path / "static")
    client = TestClient(create_app(project, static_dir=static))
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json() == {"detail": "Not Found"}


def test_missing_build_gives_503_message(project, tmp_path):
    client = TestClient(create_app(project, static_dir=tmp_path / "missing"))
    resp = client.get("/review/5")
    assert resp.status_code == 503
    assert resp.text == 'Frontend not built: run "npm --prefix frontend run build".'

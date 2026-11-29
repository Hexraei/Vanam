"""JSON meta API: status (mock, pending, user), i18n catalogue and per-user UI language (Task 2)."""
from __future__ import annotations

from vanam.web.i18n import catalog

NEW_KEYS = [
    "nav_review", "nav_home", "left", "confirm", "wrong", "empty", "skip", "undo",
    "saved_undo", "what_is_it", "cant_tell", "add_species", "model_score_hint",
    "no_images_yet", "time_unknown_chip", "clock_fallback", "partly_analysed",
    "second_review_chip", "all_done", "skipped_tab", "pending_tab",
    "ta_awaiting_review", "login_title",
]


def api_login(client, name="rani", password="rani-password-1"):
    return client.post("/api/login", json={"name": name, "password": password})


def test_status_reports_mock_and_pending(webenv):
    _, client = webenv
    api_login(client)
    body = client.get("/api/status").json()
    assert body["mock"] is True
    assert body["pending"] == 1  # the person event is hidden from a ranger
    assert body["user"]["name"] == "rani" and body["user"]["role"] == "ranger"
    assert body["user"]["ui_lang"] == "en"


def test_status_pending_counts_restricted_for_protection(webenv):
    _, client = webenv
    api_login(client, "perumal", "perumal-password-1")
    assert client.get("/api/status").json()["pending"] == 2


def test_status_requires_login(webenv):
    _, client = webenv
    assert client.get("/api/status").status_code == 401


def test_i18n_en_has_new_keys(webenv):
    _, client = webenv
    resp = client.get("/api/i18n/en")
    assert resp.status_code == 200
    messages = resp.json()["messages"]
    missing = [k for k in NEW_KEYS if k not in messages]
    assert not missing
    assert messages["left"] == "{n} left"
    assert messages["login_title"] == "Log in"
    assert messages["model_score_hint"] == "model score, not a probability"


def test_i18n_ta_falls_back_and_is_not_reviewed(webenv):
    _, client = webenv
    body = client.get("/api/i18n/ta").json()
    assert body["messages"]["confirm"] == "Confirm"
    assert body["ta_reviewed"] is False


def test_i18n_unknown_lang_is_404(webenv):
    _, client = webenv
    assert client.get("/api/i18n/xx").status_code == 404


def test_catalog_for_en_is_source(webenv):
    assert catalog("en")["confirm"] == "Confirm"


def test_put_lang_persists_per_user(webenv):
    _, client = webenv
    csrf = api_login(client).json()["csrf"]
    resp = client.put("/api/me/lang", json={"lang": "ta"}, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 204
    assert client.get("/api/status").json()["user"]["ui_lang"] == "ta"

    from fastapi.testclient import TestClient

    other = TestClient(client.app)
    assert api_login(other, "perumal", "perumal-password-1").status_code == 200
    assert other.get("/api/status").json()["user"]["ui_lang"] == "en"


def test_put_lang_requires_csrf(webenv):
    _, client = webenv
    api_login(client)
    assert client.put("/api/me/lang", json={"lang": "ta"}).status_code == 403


def test_put_lang_rejects_unknown(webenv):
    _, client = webenv
    csrf = api_login(client).json()["csrf"]
    resp = client.put("/api/me/lang", json={"lang": "fr"}, headers={"X-CSRF-Token": csrf})
    assert resp.status_code in (400, 422)

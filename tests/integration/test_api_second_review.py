"""Persisted second-review sample and the blind second-review API (plan Task 10)."""
from __future__ import annotations

import sqlite3

import pytest

from vanam.review import record_review
from vanam.second_review import draw_sample


def uid(project, name):
    return project.conn.execute("SELECT id FROM app_user WHERE name=?", (name,)).fetchone()[0]


def eid_of(project, priority):
    return project.conn.execute(
        "SELECT id FROM event WHERE priority_class=?", (priority,)).fetchone()[0]


def login(client, name):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    return {"X-Vanam-Token": resp.json()["token"]}


@pytest.fixture
def sampled(webenv):
    """rani accepted the normal event; perumal accepted the protection event; both sampled."""
    project, client = webenv
    normal, prot = eid_of(project, "normal"), eid_of(project, "protection")
    record_review(project, normal, "accept", user_id=uid(project, "rani"), labels=["deer"])
    record_review(project, prot, "correct", user_id=uid(project, "perumal"),
                  labels=["homo sapiens"])
    drawn = draw_sample(project, size=5, seed=1, user_id=uid(project, "perumal"))
    return project, client, normal, prot, drawn


def test_draw_sample_persists_and_is_append_only(sampled):
    project, _, normal, prot, drawn = sampled
    assert sorted(drawn) == sorted([normal, prot])
    rows = project.conn.execute("SELECT event_id, seed FROM second_review_assignment").fetchall()
    assert sorted(r["event_id"] for r in rows) == sorted([normal, prot])
    assert draw_sample(project, size=5, seed=1, user_id=None) == []  # already assigned
    for sql in ("UPDATE second_review_assignment SET seed=2",
                "DELETE FROM second_review_assignment"):
        with pytest.raises(sqlite3.DatabaseError):
            project.conn.execute(sql)


def test_second_review_queue_excludes_own_primary(sampled):
    _, client, normal, prot, _ = sampled
    login(client, "rani")
    assert client.get("/api/queue?state=second_review").json() == []  # rani made the primary
    login(client, "perumal")
    ids = [r["event_id"] for r in client.get("/api/queue?state=second_review").json()]
    assert ids == [normal]  # perumal made the protection primary himself


def test_second_review_detail_hides_suggestions_and_primary(sampled):
    _, client, normal, _, _ = sampled
    login(client, "perumal")
    body = client.get(f"/api/events/{normal}?mode=second_review").json()
    assert body["mode"] == "second_review"
    assert body["suggestions"] == [] and body["standing"] is None
    assert "second_review_chip" in body["chips"]
    assert body["frames"]


def test_second_review_post_records_agreement(sampled):
    project, client, normal, _, _ = sampled
    h = login(client, "perumal")
    resp = client.post(f"/api/events/{normal}/second-review", headers=h,
                       json={"labels": ["deer"]})
    assert resp.status_code == 200 and resp.json()["agrees"] is True
    assert project.conn.execute("SELECT count(*) FROM second_review").fetchone()[0] == 1
    assert client.get("/api/queue?state=second_review").json() == []


def test_second_review_post_requires_csrf_and_labels(sampled):
    _, client, normal, _, _ = sampled
    h = login(client, "perumal")
    assert client.post(f"/api/events/{normal}/second-review",
                       json={"labels": ["deer"]}).status_code == 403
    resp = client.post(f"/api/events/{normal}/second-review", headers=h, json={"labels": []})
    assert resp.status_code == 400


def test_second_review_own_primary_refused(sampled):
    _, client, normal, _, _ = sampled
    h = login(client, "rani")
    resp = client.post(f"/api/events/{normal}/second-review", headers=h,
                       json={"labels": ["deer"]})
    assert resp.status_code == 400 and "independent" in resp.json()["error"]


def test_second_review_restricted_404_for_ranger(sampled):
    _, client, _, prot, _ = sampled
    h = login(client, "rani")
    assert client.get(f"/api/events/{prot}?mode=second_review").status_code == 404
    assert client.post(f"/api/events/{prot}/second-review", headers=h,
                       json={"labels": ["x"]}).status_code == 404


def test_review_mode_is_blind_too_for_whoever_owes_the_second_review(sampled):
    """The blindness is the server's, not the page's: mode=review on an assigned event gives
    the second reviewer no suggestions and no first-reviewer answer; the first reviewer still
    sees both."""
    _, client, normal, _, _ = sampled
    login(client, "perumal")
    body = client.get(f"/api/events/{normal}?mode=review").json()
    assert body["suggestions"] == [] and body["standing"] is None
    login(client, "rani")
    own = client.get(f"/api/events/{normal}?mode=review").json()
    assert own["standing"] is not None

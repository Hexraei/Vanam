"""Gate G6 (partial, M5): review app auth, queue order, actions, undo, CSRF, restricted hiding.

Tamil rendering is M8 and out of scope here.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from test_grouping import add_capture, add_detection, ts

from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.timeutil import now_utc
from vanam.users import add_user
from vanam.web.app import create_app


@pytest.fixture
def webenv(project):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 300").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    with project.conn:
        project.conn.execute(
            "INSERT INTO import_batch(started_at, finished_at, source_label, status) "
            "VALUES (?, ?, 'test', 'complete')", (now_utc(), now_utc()))
        project.conn.execute("INSERT INTO camera(code, name) VALUES ('C1', 'Cam One')")
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "perumal", "protection", "perumal-password-1")
    # A normal event with a suggestion, and a protection event.
    cap1 = add_capture(project, utc=ts(0))
    add_detection(project, cap1, "animal", 0.9, labels=[("deer", 0.9)])
    cap2 = add_capture(project, utc=ts(3600))
    add_detection(project, cap2, "person", 0.8)
    run_id = group_events(project).run_id
    fuse_events(project, run_id)
    client = TestClient(create_app(project))
    return project, client


def login(client, name, password):
    return client.post("/login", data={"username": name, "password": password})


def csrf_from(page_html):
    return re.search(r'name="csrf" value="([^"]+)"', page_html).group(1)


def test_pages_require_login(webenv):
    _, client = webenv
    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/events/1", follow_redirects=False).status_code == 303
    assert client.get("/frames/1", follow_redirects=False).status_code == 303


def test_login_success_and_failure(webenv):
    _, client = webenv
    assert login(client, "rani", "wrong-password").status_code == 403
    resp = login(client, "rani", "rani-password-1")
    assert resp.status_code == 200  # followed to the queue
    assert "Review queue" in resp.text


def test_queue_orders_protection_first(webenv):
    _, client = webenv
    login(client, "rani", "rani-password-1")
    body = client.get("/").text
    assert body.index("protection") < body.index("normal")
    assert "MOCK MODEL OUTPUT" in body  # mock banner on every page while models are mock


def test_event_card_shows_suggestions_times_and_shortcuts(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    body = client.get(f"/events/{eid}").text
    assert "deer" in body and "not a probability of correctness" in body
    assert "exif" in body  # timestamp quality flag visible
    assert "keydown" in body  # keyboard shortcuts present
    assert 'src="http' not in body and "href=\"http" not in body  # fully offline


def review_post(client, eid, action, csrf, **extra):
    # list-of-tuples data= is broken in the installed httpx/starlette combo; encode by hand.
    pairs = [("action", action), ("csrf", csrf)]
    for lbl in extra.pop("labels", []):
        pairs.append(("labels", lbl))
    pairs += list(extra.items())
    return client.post(f"/events/{eid}/review", content=urlencode(pairs),
                       headers={"content-type": "application/x-www-form-urlencoded"})


def test_accept_then_undo_flow(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    resp = review_post(client, eid, "accept", csrf_from(page), labels=["deer"])
    assert resp.status_code == 200
    event = project.conn.execute("SELECT * FROM event WHERE id=?", (eid,)).fetchone()
    assert event["review_state"] == "accepted"
    assert project.conn.execute(
        "SELECT count(*) FROM event_observation").fetchone()[0] == 1
    assert project.conn.execute(
        "SELECT has_reviews FROM grouping_run WHERE status='active'").fetchone()[0] == 1
    # Undo restores pending without deleting anything.
    page = client.get(f"/events/{eid}").text
    client.post(f"/events/{eid}/undo", data={"csrf": csrf_from(page)})
    event = project.conn.execute("SELECT * FROM event WHERE id=?", (eid,)).fetchone()
    assert event["review_state"] == "pending"
    actions = project.conn.execute(
        "SELECT action, supersedes_id FROM review_action WHERE event_id=? ORDER BY id",
        (eid,)).fetchall()
    assert [a[0] for a in actions] == ["accept", "skip"] and actions[1][1] == actions[0][0] or \
        actions[1][1] is not None


def test_correct_with_free_text_and_skip_and_mark_empty(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute(
        "SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    review_post(client, eid, "correct", csrf_from(page), extra_labels="sambar, young")
    obs = project.conn.execute(
        "SELECT free_text_label FROM event_observation ORDER BY id").fetchall()
    assert [o[0] for o in obs] == ["sambar", "young"]
    assert project.conn.execute(
        "SELECT review_state FROM event WHERE id=?", (eid,)).fetchone()[0] == "corrected"


def test_skip_and_mark_empty_need_no_labels(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    for action, state in (("skip", "skipped"), ("mark_empty", "accepted")):
        eid = project.conn.execute(
            "SELECT id FROM event WHERE review_state='pending' LIMIT 1").fetchone()[0]
        page = client.get(f"/events/{eid}").text
        review_post(client, eid, action, csrf_from(page))
        assert project.conn.execute(
            "SELECT review_state FROM event WHERE id=?", (eid,)).fetchone()[0] == state


def test_accept_without_labels_is_refused(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute("SELECT id FROM event LIMIT 1").fetchone()[0]
    page = client.get(f"/events/{eid}").text
    resp = review_post(client, eid, "accept", csrf_from(page))
    assert resp.status_code == 400


def test_post_without_csrf_is_forbidden(webenv):
    project, client = webenv
    login(client, "rani", "rani-password-1")
    eid = project.conn.execute("SELECT id FROM event LIMIT 1").fetchone()[0]
    resp = review_post(client, eid, "skip", csrf="wrong-token")
    assert resp.status_code == 403
    assert project.conn.execute(
        "SELECT count(*) FROM review_action").fetchone()[0] == 0


def test_restricted_event_hidden_from_ranger_visible_to_protection(webenv):
    project, client = webenv
    prot_event = project.conn.execute(
        "SELECT id FROM event WHERE has_person=1").fetchone()[0]
    login(client, "rani", "rani-password-1")
    body = client.get(f"/events/{prot_event}").text
    assert "Restricted image" in body and "/frames/" not in body.split("Suggestions")[0]
    client2 = TestClient(create_app(project))
    login(client2, "perumal", "perumal-password-1")
    body2 = client2.get(f"/events/{prot_event}").text
    assert "Restricted image" not in body2

"""Review additions: decision note, history, queue counts and filters, model name, frames
agree, visit N of M and photo counts (D-131..D-137). All fields are additive."""
from __future__ import annotations

import json

import pytest
from test_api_hardening import add_event, uid
from test_api_photo_guard import eid_of, login

from vanam.review import record_review
from vanam.timeutil import now_utc
from vanam.users import add_user


@pytest.fixture
def env(webenv):
    project, client = webenv
    add_user(project, "ofra", "range_officer", "ofra-password-1")
    return project, client


def sugg_id(project, eid):
    return project.conn.execute(
        "SELECT id FROM event_suggestion WHERE event_id=?", (eid,)).fetchone()[0]


# --- note (D-131) ----------------------------------------------------------------------------

def test_note_is_trimmed_and_stored_with_the_decision(env):
    project, client = env
    h = login(client, "rani")
    normal = eid_of(project, "normal")
    r = client.post(f"/api/events/{normal}/decision", headers=h,
                    json={"kind": "confirm", "labels": ["deer"], "note": "  two stags \n"})
    assert r.status_code == 200
    row = project.conn.execute("SELECT note FROM review_action WHERE id=?",
                               (r.json()["action_id"],)).fetchone()
    assert row["note"] == "two stags"
    assert client.get(f"/api/events/{normal}").json()["standing"]["note"] == "two stags"


def test_blank_note_is_stored_as_none_and_long_note_refused(env):
    project, client = env
    h = login(client, "rani")
    normal = eid_of(project, "normal")
    r = client.post(f"/api/events/{normal}/decision", headers=h,
                    json={"kind": "skip", "note": "   "})
    assert project.conn.execute("SELECT note FROM review_action WHERE id=?",
                                (r.json()["action_id"],)).fetchone()["note"] is None
    r = client.post(f"/api/events/{normal}/decision", headers=h,
                    json={"kind": "skip", "note": "x" * 501})
    assert r.status_code == 422
    r = client.post(f"/api/events/{normal}/decision", headers=h,
                    json={"kind": "skip", "note": "x" * 500})
    assert r.status_code == 200


def test_note_cannot_be_edited_afterwards(env):
    import sqlite3
    project, client = env
    h = login(client, "rani")
    r = client.post(f"/api/events/{eid_of(project, 'normal')}/decision", headers=h,
                    json={"kind": "skip", "note": "a"})
    with pytest.raises(sqlite3.DatabaseError):
        project.conn.execute("UPDATE review_action SET note='b' WHERE id=?",
                             (r.json()["action_id"],))


# --- history (D-132) -------------------------------------------------------------------------

def test_history_lists_every_action_with_names(env):
    project, client = env
    normal = eid_of(project, "normal")
    h = login(client, "rani")
    a1 = client.post(
        f"/api/events/{normal}/decision", headers=h,
        json={"kind": "confirm", "labels": ["deer"], "note": "first"}).json()["action_id"]
    client.post(f"/api/events/{normal}/undo", headers=h)
    body = client.get(f"/api/events/{normal}/history").json()
    items = body["items"]
    assert [i["kind"] for i in items] == ["accept", "undo"]
    assert items[0]["id"] == a1 and items[0]["by"] == "rani" and items[0]["labels"] == ["deer"]
    assert items[0]["note"] == "first" and items[0]["undone"] is True
    assert items[1]["undoes_id"] == a1 and items[1]["undone"] is False
    text = json.dumps(body)
    assert "originals" not in text and str(project.root) not in text


def test_history_hides_restricted_event_from_ranger_and_needs_login(env):
    project, client = env
    prot = eid_of(project, "protection")
    assert client.get(f"/api/events/{prot}/history").status_code == 401
    login(client, "rani")
    assert client.get(f"/api/events/{prot}/history").status_code == 404
    assert client.get("/api/events/99999/history").status_code == 404
    login(client, "perumal")
    assert client.get(f"/api/events/{prot}/history").status_code == 200


def test_history_does_not_leak_to_the_blind_second_reviewer(env):
    from vanam.second_review import draw_sample
    project, client = env
    normal = eid_of(project, "normal")
    record_review(project, normal, "accept", user_id=uid(project, "rani"), labels=["deer"])
    draw_sample(project, size=5, seed=1, user_id=uid(project, "perumal"))
    login(client, "ofra")
    assert client.get(f"/api/events/{normal}/history").status_code == 404
    login(client, "rani")  # the first reviewer may read it
    assert client.get(f"/api/events/{normal}/history").status_code == 200


def test_history_includes_second_review_once_done(env):
    from vanam.second_review import draw_sample, record_second_review
    project, client = env
    normal = eid_of(project, "normal")
    record_review(project, normal, "accept", user_id=uid(project, "rani"), labels=["deer"])
    draw_sample(project, size=5, seed=1, user_id=uid(project, "perumal"))
    record_second_review(project, normal, user_id=uid(project, "ofra"), labels=["deer"])
    login(client, "rani")
    kinds = [i["kind"] for i in client.get(f"/api/events/{normal}/history").json()["items"]]
    assert kinds == ["accept", "second_review"]


# --- queue counts and filters (D-133) --------------------------------------------------------

def test_queue_filters_needs_label_and_decided(env):
    project, client = env
    normal = eid_of(project, "normal")
    other = add_event(project, "2026-01-03T01:00:00+00:00")
    third = add_event(project, "2026-01-03T02:00:00+00:00")
    rani = uid(project, "rani")
    record_review(project, normal, "reject", user_id=rani,
                  rejected_suggestion_ids=[sugg_id(project, normal)])
    record_review(project, other, "mark_empty", user_id=rani)
    login(client, "rani")
    ids = lambda s: [r["event_id"] for r in client.get(f"/api/queue?state={s}").json()]  # noqa: E731
    assert ids("needs_label") == [normal]
    assert ids("decided") == [other]
    assert ids("pending") == [third]
    assert client.get("/api/queue?state=bogus").status_code == 400


def test_queue_counts_by_role(env):
    project, client = env
    normal = eid_of(project, "normal")
    other = add_event(project, "2026-01-03T01:00:00+00:00")
    add_event(project, "2026-01-03T02:00:00+00:00")
    add_event(project, "2026-01-03T03:00:00+00:00")
    rani = uid(project, "rani")
    record_review(project, normal, "reject", user_id=rani,
                  rejected_suggestion_ids=[sugg_id(project, normal)])
    record_review(project, other, "mark_empty", user_id=rani)
    assert client.get("/api/queue/counts").status_code == 401
    login(client, "rani")
    c = client.get("/api/queue/counts").json()
    assert c == {"pending": 2, "skipped": 0, "needs_label": 1, "decided": 1, "model_empty": 0,
                 "second_review": 0, "restricted_waiting": None}
    login(client, "ofra")
    c = client.get("/api/queue/counts").json()
    assert c["restricted_waiting"] == 1 and c["pending"] == 3 and c["needs_label"] == 1


def test_queue_counts_respect_camera_filter(env):
    project, client = env
    add_event(project, "2026-01-03T01:00:00+00:00", camera="C2")
    login(client, "rani")
    assert client.get("/api/queue/counts?camera=C2").json()["pending"] == 1
    assert client.get("/api/queue/counts?camera=C1").json()["pending"] == 1


# --- model name, frames agree, visit, photo count --------------------------------------------

def test_suggestion_carries_the_model_name(env):
    project, client = env
    normal = eid_of(project, "normal")
    run = project.conn.execute("SELECT model_run_id FROM event_suggestion WHERE event_id=?",
                               (normal,)).fetchone()[0]
    with project.conn:
        project.conn.execute(
            "UPDATE model_run SET classifier_json=? WHERE id=?",
            (json.dumps({"name": "speciesnet", "version": "4.0", "source_url": "C:/secret/x"}),
             run))
    login(client, "rani")
    s = client.get(f"/api/events/{normal}").json()["suggestions"][0]
    assert s["model"] == {"name": "speciesnet", "version": "4.0", "is_mock": True,
                          "cached": False}
    assert "secret" not in json.dumps(s)


def add_classified_frame(project, eid, label):
    conn = project.conn
    run = conn.execute("SELECT model_run_id FROM event_suggestion WHERE event_id=?",
                       (eid,)).fetchone()[0]
    with conn:
        media = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (lower(hex(randomblob(32))), 'image', 10, 'originals/y.jpg', ?)",
            (now_utc(),)).lastrowid
        frame = conn.execute("INSERT INTO frame(media_id) VALUES (?)", (media,)).lastrowid
        real = conn.execute("SELECT id FROM model_run WHERE is_mock=0").fetchone()[0]
        conn.execute("INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                     "VALUES (?, ?, 'detect', 'done', ?)", (frame, real, now_utc()))
        cap = conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "timestamp_quality, was_duplicate_content, state, created_at) "
            "VALUES (?, 1, 1, 'Y.JPG', 'unknown', 0, 'imported', ?)", (media, now_utc())).lastrowid
        conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)", (eid, cap))
        det = conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, 'animal', 0.9, '[0.1,0.1,0.2,0.2]')", (frame, run)).lastrowid
        conn.execute("INSERT INTO classification(detection_id, rank, label, score, label_set_id) "
                     "VALUES (?, 1, ?, 0.8, 'x')", (det, label))


def test_frames_agree(env):
    project, client = env
    normal = eid_of(project, "normal")
    login(client, "rani")
    # the fixture's one frame is classified deer: a single frame says nothing
    assert client.get(f"/api/events/{normal}").json()["frames_agree"] is None
    add_classified_frame(project, normal, "deer")
    assert client.get(f"/api/events/{normal}").json()["frames_agree"] is True
    add_classified_frame(project, normal, "sus scrofa")
    assert client.get(f"/api/events/{normal}").json()["frames_agree"] is False


def test_visit_n_of_m_follows_the_queue(env):
    project, client = env
    normal = eid_of(project, "normal")
    second = add_event(project, "2026-01-03T01:00:00+00:00")
    third = add_event(project, "2026-01-03T02:00:00+00:00")
    login(client, "rani")
    got = [(client.get(f"/api/events/{e}").json()["visit_number"],
            client.get(f"/api/events/{e}").json()["visit_total"])
           for e in (normal, second, third)]
    assert got == [(1, 3), (2, 3), (3, 3)]
    d = client.get(f"/api/events/{second}?camera=C2").json()
    assert d["visit_number"] is None and d["visit_total"] is None  # not in that camera's queue
    record_review(project, second, "mark_empty", user_id=uid(project, "rani"))
    d = client.get(f"/api/events/{second}").json()
    assert d["visit_number"] is None and d["visit_total"] is None


def test_photo_count_on_queue_rows(env):
    project, client = env
    normal = eid_of(project, "normal")
    add_classified_frame(project, normal, "deer")
    login(client, "rani")
    rows = client.get("/api/queue").json()
    assert rows[0]["photo_count"] == 2
    login(client, "perumal")
    assert all(isinstance(r["photo_count"], int) for r in client.get("/api/queue").json())

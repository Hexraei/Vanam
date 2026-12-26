"""Deferred final-review fixes: undo/decision guards, second-review rules, ordering, mock flag."""
from __future__ import annotations

from vanam.review import record_review
from vanam.second_review import draw_sample
from vanam.timeutil import now_utc


def login(client, name="rani"):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    return {"X-Vanam-Token": resp.json()["token"]}


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def eid_of(project, priority):
    return scalar(project, "SELECT id FROM event WHERE priority_class=?", priority)


def uid(project, name):
    return scalar(project, "SELECT id FROM app_user WHERE name=?", name)


def add_event(project, start, camera="C1", priority="normal"):
    """A pending event in the active run with one framed image capture."""
    conn = project.conn
    with conn:
        if not conn.execute("SELECT 1 FROM camera WHERE code=?", (camera,)).fetchone():
            conn.execute("INSERT INTO camera(code, name) VALUES (?, ?)", (camera, camera))
        cam = conn.execute("SELECT id FROM camera WHERE code=?", (camera,)).fetchone()[0]
        media = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (lower(hex(randomblob(32))), 'image', 10, 'originals/x.jpg', ?)",
            (now_utc(),)).lastrowid
        frame = conn.execute("INSERT INTO frame(media_id) VALUES (?)", (media,)).lastrowid
        # A real model has checked this photo, so rangers may open it (D-065).
        real = conn.execute("SELECT id FROM model_run WHERE is_mock=0 LIMIT 1").fetchone()
        real_id = real[0] if real else conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, params_json, "
            "is_mock) VALUES (?, ?, 'stock', '{}', '{}', 0)", (now_utc(), now_utc())).lastrowid
        conn.execute("INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                     "VALUES (?, ?, 'detect', 'done', ?)", (frame, real_id, now_utc()))
        cap = conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "captured_utc, timestamp_quality, was_duplicate_content, state, created_at) "
            "VALUES (?, 1, ?, 'X.JPG', ?, 'exif', 0, 'imported', ?)",
            (media, cam, start, now_utc())).lastrowid
        run = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()[0]
        eid = conn.execute(
            "INSERT INTO event(grouping_run_id, camera_id, start_utc, priority_class) "
            "VALUES (?, ?, ?, ?)", (run, cam, start, priority)).lastrowid
        conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)", (eid, cap))
    return eid


# --- undo is tied to the action the user saved ---------------------------------------------

def test_undo_refuses_when_the_standing_action_changed(webenv):
    project, client = webenv
    eid = eid_of(project, "normal")
    h = login(client)
    first = client.post(f"/api/events/{eid}/decision", headers=h,
                        json={"kind": "confirm", "labels": ["deer"], "wrong_ids": [],
                              "expected_action_id": None}).json()["action_id"]
    record_review(project, eid, "correct", user_id=uid(project, "perumal"), labels=["sus scrofa"])
    resp = client.post(f"/api/events/{eid}/undo", headers=h, json={"action_id": first})
    assert resp.status_code == 409
    assert client.get(f"/api/events/{eid}").json()["standing"]["action"] == "correct"


def test_undo_with_matching_action_id_works(webenv):
    project, client = webenv
    eid = eid_of(project, "normal")
    h = login(client)
    first = client.post(f"/api/events/{eid}/decision", headers=h,
                        json={"kind": "skip", "expected_action_id": None}).json()["action_id"]
    standing = client.get(f"/api/events/{eid}").json()["standing"]
    assert standing["id"] == first
    assert client.post(f"/api/events/{eid}/undo", headers=h,
                       json={"action_id": first}).status_code == 200


# --- a decision states which standing action it replaces -----------------------------------

def test_duplicate_decision_post_writes_one_action(webenv):
    project, client = webenv
    eid = eid_of(project, "normal")
    h = login(client)
    body = {"kind": "confirm", "labels": ["deer"], "wrong_ids": [], "expected_action_id": None}
    assert client.post(f"/api/events/{eid}/decision", headers=h, json=body).status_code == 200
    resp = client.post(f"/api/events/{eid}/decision", headers=h, json=body)
    assert resp.status_code == 409 and "changed" in resp.json()["error"]
    assert scalar(project, "SELECT count(*) FROM review_action") == 1


# --- second review: sampled, once, and never blind -----------------------------------------

def test_second_review_requires_assignment_and_only_once(webenv):
    project, client = webenv
    eid = eid_of(project, "normal")
    record_review(project, eid, "accept", user_id=uid(project, "rani"), labels=["deer"])
    h = login(client, "perumal")
    resp = client.post(f"/api/events/{eid}/second-review", headers=h, json={"labels": ["deer"]})
    assert resp.status_code == 409 and "sample" in resp.json()["error"]
    draw_sample(project, size=5, seed=1, user_id=None)
    assert client.post(f"/api/events/{eid}/second-review", headers=h,
                       json={"labels": ["deer"]}).status_code == 200
    resp = client.post(f"/api/events/{eid}/second-review", headers=h, json={"labels": ["deer"]})
    assert resp.status_code == 409
    assert scalar(project, "SELECT count(*) FROM second_review") == 1


def test_second_review_on_event_without_images_refused(webenv):
    project, client = webenv
    with project.conn:  # an event whose only capture is a video with no extracted frames
        bare = project.conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (lower(hex(randomblob(32))), 'video', 10, 'originals/v.mp4', ?)",
            (now_utc(),)).lastrowid
        cap = project.conn.execute(
            "INSERT INTO capture(media_id, batch_id, original_filename, timestamp_quality, "
            "was_duplicate_content, state, created_at) VALUES (?, 1, 'V.MP4', 'unknown', 0, "
            "'imported', ?)", (bare, now_utc())).lastrowid
        run = scalar(project, "SELECT id FROM grouping_run WHERE status='active'")
        eid = project.conn.execute(
            "INSERT INTO event(grouping_run_id, priority_class) VALUES (?, 'normal')",
            (run,)).lastrowid
        project.conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)",
                             (eid, cap))
    record_review(project, eid, "accept", user_id=uid(project, "rani"), labels=["deer"])
    draw_sample(project, size=5, seed=1, user_id=None)
    h = login(client, "perumal")
    resp = client.post(f"/api/events/{eid}/second-review", headers=h, json={"labels": ["deer"]})
    assert resp.status_code == 409


def test_blind_detail_hides_review_state(webenv):
    project, client = webenv
    eid = eid_of(project, "normal")
    record_review(project, eid, "correct", user_id=uid(project, "rani"), labels=["sus scrofa"])
    draw_sample(project, size=5, seed=1, user_id=None)
    login(client, "perumal")
    body = client.get(f"/api/events/{eid}?mode=second_review").json()
    assert "review_state" not in body and body["standing"] is None


def test_second_review_next_moves_forward_and_ends(webenv):
    project, client = webenv
    a = eid_of(project, "normal")
    b = add_event(project, "2026-01-01T05:00:00+00:00")
    for e in (a, b):
        record_review(project, e, "accept", user_id=uid(project, "rani"), labels=["deer"])
    draw_sample(project, size=5, seed=1, user_id=None)
    login(client, "perumal")
    order = [r["event_id"] for r in client.get("/api/queue?state=second_review").json()]
    assert sorted(order) == sorted([a, b])
    first, last = order
    assert client.get(f"/api/events/{first}?mode=second_review").json()["next_event_id"] == last
    assert client.get(f"/api/events/{last}?mode=second_review").json()["next_event_id"] is None


# --- auto-advance goes to the next row and keeps the camera filter -------------------------

def test_decision_advances_to_the_next_row_not_the_top(webenv):
    project, client = webenv
    first = eid_of(project, "normal")  # starts 2026-01-01T00:00
    second = add_event(project, "2026-01-01T02:00:00+00:00")
    third = add_event(project, "2026-01-01T03:00:00+00:00")
    h = login(client)
    assert [r["event_id"] for r in client.get("/api/queue").json()] == [first, second, third]
    resp = client.post(f"/api/events/{second}/decision", headers=h,
                       json={"kind": "skip", "expected_action_id": None})
    assert resp.json()["next_event_id"] == third
    resp = client.post(f"/api/events/{third}/decision", headers=h,
                       json={"kind": "skip", "expected_action_id": None})
    assert resp.json()["next_event_id"] == first  # wraps to what is still pending


def test_camera_filter_is_kept_when_advancing(webenv):
    project, client = webenv
    other = add_event(project, "2026-01-01T02:00:00+00:00", camera="C2")
    mine = add_event(project, "2026-01-01T03:00:00+00:00", camera="C2")
    h = login(client)
    assert client.get(f"/api/events/{other}?camera=C2").json()["next_event_id"] == mine
    resp = client.post(f"/api/events/{mine}/decision?camera=C2", headers=h,
                       json={"kind": "skip", "expected_action_id": None})
    assert resp.json()["next_event_id"] == other


# --- the mock flag is public so the login page can show the strip --------------------------

def test_mock_flag_is_public(webenv):
    _, client = webenv
    assert client.get("/api/mock").json() == {"mock": True}

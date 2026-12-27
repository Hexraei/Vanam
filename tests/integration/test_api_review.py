"""Queue, event detail, decision and undo API (plan Task 8)."""
from __future__ import annotations

from vanam.timeutil import now_utc


def login(client, name="rani"):
    resp = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    return {"X-Vanam-Token": resp.json()["token"]}


def event_id(project, priority):
    return project.conn.execute(
        "SELECT id FROM event WHERE priority_class=?", (priority,)).fetchone()[0]


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def add_suggestion(project, eid, label, rank):
    run = scalar(project, "SELECT model_run_id FROM event_suggestion WHERE event_id=?", eid)
    with project.conn:
        cur = project.conn.execute(
            "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
            "fused_score, rank, fusion_rule) VALUES (?, ?, ?, 'mock-labels-v1', 0.4, ?, "
            "'fuse_v1')", (eid, run, label, rank))
    return cur.lastrowid


def add_blind_event(project):
    """An event whose only capture has no frame (e.g. a video not yet extracted)."""
    conn = project.conn
    with conn:
        media = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES ('f'||hex(randomblob(31)), 'video', 10, 'originals/v.mp4', ?)",
            (now_utc(),)).lastrowid
        cap = conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "timestamp_quality, was_duplicate_content, state, created_at) "
            "VALUES (?, 1, 1, 'V.MP4', 'unknown', 0, 'imported', ?)", (media, now_utc())).lastrowid
        run = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()[0]
        eid = conn.execute(
            "INSERT INTO event(grouping_run_id, camera_id, time_unknown, priority_class, "
            "analysis_coverage) VALUES (?, 1, 1, 'low', 'none')", (run,)).lastrowid
        conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)", (eid, cap))
    return eid


def add_analysed_box(project, eid):
    """A detection with a real box from a finished detect pass, as analyze writes it."""
    conn = project.conn
    frame = conn.execute(
        "SELECT f.id FROM event_capture ec JOIN capture c ON c.id=ec.capture_id "
        "JOIN frame f ON f.media_id=c.media_id WHERE ec.event_id=?", (eid,)).fetchone()[0]
    with conn:
        run = conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
            "params_json, is_mock) VALUES (?, ?, 'mock', '{}', '{}', 1)",
            (now_utc(), now_utc())).lastrowid
        det = conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, 'animal', 0.9, '[0.1, 0.2, 0.3, 0.4]')", (frame, run)).lastrowid
        conn.execute("INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                     "VALUES (?, ?, 'detect', 'done', ?)", (frame, run, now_utc()))
    return frame, det


def test_queue_requires_login(webenv):
    _, client = webenv
    assert client.get("/api/queue").status_code == 401


def test_queue_ranger_has_no_restricted(webenv):
    project, client = webenv
    login(client)
    rows = client.get("/api/queue").json()
    assert [r["event_id"] for r in rows] == [event_id(project, "normal")]
    assert rows[0]["top"]["key"] == "deer" and rows[0]["thumb_frame_id"] is not None


def test_queue_protection_sees_protection_first(webenv):
    project, client = webenv
    login(client, "perumal")
    rows = client.get("/api/queue").json()
    assert [r["priority"] for r in rows] == ["protection", "normal"]


def test_queue_unknown_state_400(webenv):
    _, client = webenv
    login(client)
    assert client.get("/api/queue?state=archived").status_code == 400


def test_event_404_for_ranger_on_restricted(webenv):
    project, client = webenv
    login(client)
    assert client.get(f"/api/events/{event_id(project, 'protection')}").status_code == 404
    assert client.get("/api/events/99999").status_code == 404


def test_event_detail_shape_and_no_probability_words(webenv):
    project, client = webenv
    login(client)
    eid = event_id(project, "normal")
    frame, det = add_analysed_box(project, eid)
    resp = client.get(f"/api/events/{eid}")
    body = resp.json()
    assert body["id"] == eid and body["mode"] == "review" and body["blind"] is False
    assert body["suggestions"][0]["label"]["key"] == "deer"
    assert isinstance(body["suggestions"][0]["score"], float)
    assert body["frames"][0]["id"] == frame
    assert body["frames"][0]["boxes"] == [
        {"detection_id": det, "category": "animal", "conf": 0.9, "bbox": [0.1, 0.2, 0.3, 0.4]}]
    assert body["standing"] is None
    assert "probab" not in resp.text.lower()


def test_untouched_suggestions_are_not_rejected(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    add_suggestion(project, eid, "sus scrofa", 2)
    h = login(client)
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "confirm", "labels": ["deer"], "wrong_ids": []})
    assert resp.status_code == 200
    assert scalar(project, "SELECT count(*) FROM event_rejection") == 0
    assert scalar(project, "SELECT action FROM review_action") == "accept"


def test_wrong_then_species_writes_rejection_and_correct(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    deer = scalar(project, "SELECT id FROM event_suggestion WHERE event_id=? AND label='deer'",
                  eid)
    h = login(client)
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "confirm", "labels": ["axis axis"], "wrong_ids": [deer],
                             "counts": {"axis axis": 2}})
    assert resp.status_code == 200
    assert scalar(project, "SELECT action FROM review_action") == "correct"
    assert scalar(project, "SELECT suggestion_id FROM event_rejection") == deer
    assert scalar(project, "SELECT count_note FROM event_observation") == 2


def test_cant_tell_saves_reject(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    deer = scalar(project, "SELECT id FROM event_suggestion WHERE event_id=?", eid)
    h = login(client)
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "cant_tell", "labels": [], "wrong_ids": [deer]})
    assert resp.status_code == 200
    assert scalar(project, "SELECT action FROM review_action") == "reject"
    assert scalar(project, "SELECT count(*) FROM event_observation") == 0


def test_confirm_with_nothing_is_400_with_message(webenv):
    project, client = webenv
    h = login(client)
    resp = client.post(f"/api/events/{event_id(project, 'normal')}/decision", headers=h,
                       json={"kind": "confirm", "labels": [], "wrong_ids": []})
    assert resp.status_code == 400 and "pick at least one species" in resp.json()["error"]


def test_blind_event_only_allows_skip(webenv):
    project, client = webenv
    eid = add_blind_event(project)
    h = login(client)
    body = client.get(f"/api/events/{eid}").json()
    assert body["blind"] is True and body["frames"] == []
    assert "no_images_yet" in body["chips"] and "time_unknown_chip" in body["chips"]
    assert "partly_analysed" in body["chips"]
    for kind in ("confirm", "empty", "cant_tell"):
        resp = client.post(f"/api/events/{eid}/decision", headers=h,
                           json={"kind": kind, "labels": ["deer"], "wrong_ids": []})
        assert resp.status_code == 409
    assert client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "skip"}).status_code == 200


def test_decision_requires_csrf(webenv):
    project, client = webenv
    login(client)
    resp = client.post(f"/api/events/{event_id(project, 'normal')}/decision",
                       json={"kind": "skip"})
    assert resp.status_code == 403
    assert scalar(project, "SELECT count(*) FROM review_action") == 0


def test_ranger_cannot_decide_restricted_event(webenv):
    project, client = webenv
    h = login(client)
    resp = client.post(f"/api/events/{event_id(project, 'protection')}/decision", headers=h,
                       json={"kind": "skip"})
    assert resp.status_code == 404


def test_undo_restores_pending(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    h = login(client)
    client.post(f"/api/events/{eid}/decision", headers=h,
                json={"kind": "confirm", "labels": ["deer"], "wrong_ids": []})
    assert client.get(f"/api/events/{eid}").json()["standing"]["action"] == "accept"
    assert client.post(f"/api/events/{eid}/undo", headers=h).status_code == 200
    body = client.get(f"/api/events/{eid}").json()
    assert body["review_state"] == "pending" and body["standing"] is None
    assert client.post(f"/api/events/{eid}/undo", headers=h).status_code == 409


def test_next_event_id_follows_priority(webenv):
    project, client = webenv
    prot, normal = event_id(project, "protection"), event_id(project, "normal")
    h = login(client, "perumal")
    assert client.get(f"/api/events/{prot}").json()["next_event_id"] == normal
    assert client.get(f"/api/events/{normal}").json()["next_event_id"] == prot
    resp = client.post(f"/api/events/{prot}/decision", headers=h, json={"kind": "skip"})
    assert resp.json()["next_event_id"] == normal
    resp = client.post(f"/api/events/{normal}/decision", headers=h, json={"kind": "skip"})
    assert resp.json()["next_event_id"] is None


# Ported from the retired test_webapp.py (Task 14) where no API equivalent existed.

def test_added_labels_save_correct_with_each_label(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    h = login(client)
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "confirm", "labels": ["rusa unicolor", "axis axis"],
                             "wrong_ids": []})
    assert resp.status_code == 200
    labels = [r[0] for r in project.conn.execute(
        "SELECT free_text_label FROM event_observation ORDER BY id")]
    assert labels == ["rusa unicolor", "axis axis"]
    assert scalar(project, "SELECT review_state FROM event WHERE id=?", eid) == "corrected"


def test_skip_and_empty_need_no_labels(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    h = login(client)
    for kind, state in (("skip", "skipped"), ("empty", "accepted")):
        resp = client.post(f"/api/events/{eid}/decision", headers=h, json={"kind": kind})
        assert resp.status_code == 200
        assert scalar(project, "SELECT review_state FROM event WHERE id=?", eid) == state
    assert scalar(project, "SELECT count(*) FROM event_observation") == 0


def test_queue_row_marks_partial_coverage(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    with project.conn:
        project.conn.execute("UPDATE event SET analysis_coverage='partial' WHERE id=?", (eid,))
    login(client)
    row = client.get("/api/queue").json()[0]
    assert row["event_id"] == eid and "partly_analysed" in row["chips"]


def test_box_link_saved_and_foreign_box_refused(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    _, det = add_analysed_box(project, eid)
    foreign = scalar(project, "SELECT max(d.id) FROM detection d JOIN frame f ON f.id=d.frame_id "
                     "JOIN capture c ON c.media_id=f.media_id JOIN event_capture ec "
                     "ON ec.capture_id=c.id WHERE ec.event_id != ?", eid)
    h = login(client)
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "confirm", "labels": ["axis axis"], "detection_id": foreign})
    assert resp.status_code == 400
    resp = client.post(f"/api/events/{eid}/decision", headers=h,
                       json={"kind": "confirm", "labels": ["axis axis"], "detection_id": det})
    assert resp.status_code == 200
    assert scalar(project, "SELECT detection_id FROM event_observation") == det
    assert scalar(project, "SELECT action FROM review_action") == "correct"


def test_event_detail_hides_sub_floor_proposals(webenv):
    """Stock detectors store every proposal above a 0.01 floor; the event view shows only
    detections at/above classify_min_conf (0.1 in the dev config) - the rest decide nothing."""
    project, client = webenv
    login(client)
    eid = event_id(project, "normal")
    frame, det = add_analysed_box(project, eid)
    run = project.conn.execute(
        "SELECT model_run_id FROM detection WHERE id=?", (det,)).fetchone()[0]
    with project.conn:
        low = project.conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, 'animal', 0.05, '[0.0, 0.0, 0.1, 0.1]')", (frame, run)).lastrowid
    body = client.get(f"/api/events/{eid}").json()
    ids = [b["detection_id"] for b in body["frames"][0]["boxes"]]
    assert det in ids and low not in ids


def test_event_detail_gives_a_ranger_no_person_or_vehicle_boxes(webenv):
    """A weak person box on an event not flagged person must not reach a ranger (the visits
    route filters the same way); protection still sees it."""
    project, client = webenv
    eid = event_id(project, "normal")
    frame, det = add_analysed_box(project, eid)
    run = project.conn.execute(
        "SELECT model_run_id FROM detection WHERE id=?", (det,)).fetchone()[0]
    with project.conn:
        project.conn.execute("UPDATE event SET has_person=0, has_vehicle=0 WHERE id=?", (eid,))
        for cat in ("person", "vehicle"):
            project.conn.execute(
                "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
                "VALUES (?, ?, ?, 0.3, '[0.0, 0.0, 0.1, 0.1]')", (frame, run, cat))

    def cats(name):
        login(client, name)
        body = client.get(f"/api/events/{eid}").json()
        return {b["category"] for f in body["frames"] for b in f["boxes"]}
    assert cats("rani") == {"animal"}
    assert cats("perumal") == {"animal", "person", "vehicle"}


def test_overlong_decision_labels_answer_422(webenv):
    project, client = webenv
    eid = event_id(project, "normal")
    h = login(client)
    for labels in (["x" * 201], ["a"] * 51):
        resp = client.post(f"/api/events/{eid}/decision", headers=h,
                           json={"kind": "confirm", "labels": labels})
        assert resp.status_code == 422, labels
    resp = client.post("/api/triage/decide", headers=h,
                       json={"kind": "species", "label": "x" * 201, "event_ids": [eid]})
    assert resp.status_code == 422
    resp = client.post(f"/api/events/{eid}/second-review", headers=h,
                       json={"labels": ["x" * 201]})
    assert resp.status_code == 422


# ---- confidence band (D-211) -------------------------------------------------------------
SPECIES_LABEL = "u;mammalia;artiodactyla;cervidae;axis;axis;chital"
FAMILY_LABEL = "u;mammalia;artiodactyla;cervidae;;;cervidae family"


def set_event_scores(project, eid, label, s1, s2):
    """Make the event's animal box classify as label at s1 with a runner-up at s2."""
    with project.conn:   # test fixture only: classification rows are immutable in the app
        project.conn.execute("DROP TRIGGER IF EXISTS classification_no_delete")
        det = project.conn.execute(
            "SELECT d.id FROM detection d JOIN frame f ON f.id=d.frame_id "
            "JOIN capture c ON c.media_id=f.media_id JOIN event_capture ec ON ec.capture_id=c.id "
            "WHERE ec.event_id=? AND d.category='animal'", (eid,)).fetchone()[0]
        project.conn.execute("DELETE FROM classification WHERE detection_id=?", (det,))
        for rank, (lab, sc) in enumerate(((label, s1), ("other", s2)), start=1):
            project.conn.execute(
                "INSERT INTO classification(detection_id, rank, label, score, label_set_id) "
                "VALUES (?, ?, ?, ?, 'mock-labels-v1')", (det, rank, lab, sc))
        project.conn.execute("UPDATE event_suggestion SET label=? WHERE event_id=? AND rank=1",
                             (label, eid))
        project.conn.execute("UPDATE event SET analysis_coverage='complete' WHERE id=?", (eid,))


def test_queue_confidence_band_confident_careful_and_none(webenv):
    project, client = webenv
    login(client, "perumal")
    eid = event_id(project, "normal")
    # mock label "deer" is not a species-level label: careful, never confident
    rows = {r["event_id"]: r for r in client.get("/api/queue").json()}
    assert rows[eid]["confidence_band"] == "careful"
    assert rows[event_id(project, "protection")]["confidence_band"] is None
    set_event_scores(project, eid, SPECIES_LABEL, 0.95, 0.02)
    assert {r["event_id"]: r["confidence_band"]
            for r in client.get("/api/queue").json()}[eid] == "confident"
    set_event_scores(project, eid, SPECIES_LABEL, 0.95, 0.50)      # narrow lead
    assert {r["event_id"]: r["confidence_band"]
            for r in client.get("/api/queue").json()}[eid] == "careful"
    set_event_scores(project, eid, FAMILY_LABEL, 0.99, 0.0)        # rolled-up label
    assert {r["event_id"]: r["confidence_band"]
            for r in client.get("/api/queue").json()}[eid] == "careful"


def test_queue_careful_first_only_reorders_within_priority(webenv):
    project, client = webenv
    login(client, "perumal")
    eid = event_id(project, "normal")
    set_event_scores(project, eid, SPECIES_LABEL, 0.95, 0.02)
    plain = [r["event_id"] for r in client.get("/api/queue").json()]
    sorted_ = [r["event_id"] for r in client.get("/api/queue?sort=careful_first").json()]
    assert sorted(plain) == sorted(sorted_) and len(plain) == 2
    assert sorted_[0] == event_id(project, "protection")        # priority classes still lead
    assert client.get("/api/queue?sort=nonsense").status_code == 422


def test_queue_confidence_band_changes_no_stored_data(webenv):
    project, client = webenv
    login(client)
    before = [project.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("review_action", "event_suggestion", "classification", "audit_log")]
    client.get("/api/queue?sort=careful_first")
    after = [project.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
             for t in ("review_action", "event_suggestion", "classification", "audit_log")]
    assert before == after


def test_band_is_careful_when_coverage_partial_or_boxes_disagree(webenv):
    project, client = webenv
    login(client, "perumal")
    eid = event_id(project, "normal")
    set_event_scores(project, eid, SPECIES_LABEL, 0.95, 0.02)

    def band():
        return {r["event_id"]: r["confidence_band"]
                for r in client.get("/api/queue").json()}[eid]
    assert band() == "confident"
    with project.conn:
        project.conn.execute("UPDATE event SET analysis_coverage='partial' WHERE id=?", (eid,))
    assert band() == "careful"
    with project.conn:
        project.conn.execute("UPDATE event SET analysis_coverage='complete' WHERE id=?", (eid,))
        project.conn.execute("UPDATE event_suggestion SET label=? WHERE event_id=? AND rank=1",
                             ("some;other;label;x;y;z;q", eid))
    assert band() == "careful"      # top suggestion is not the best box's own answer

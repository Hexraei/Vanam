"""Archive routes (D-090 to D-095): roles, manual archive, restore, random audit, policy."""
from __future__ import annotations

import json

import pytest
from test_api_hardening import login, scalar, uid

from vanam.review import record_review
from vanam.timeutil import now_utc
from vanam.users import add_user

ROLES = {"rani": "ranger", "perumal": "protection", "olga": "range_officer", "adam": "admin"}


def add_event(project, start, camera="C1", priority="normal"):
    """A pending event in the active run with one framed image capture and NO analysis. (The
    shared helper in test_api_hardening marks the photo as checked by a real model, D-065; the
    archive rules are about which model run has analysed what, so these tests start from none.)"""
    conn = project.conn
    with conn:
        if not conn.execute("SELECT 1 FROM camera WHERE code=?", (camera,)).fetchone():
            conn.execute("INSERT INTO camera(code, name) VALUES (?, ?)", (camera, camera))
        cam = conn.execute("SELECT id FROM camera WHERE code=?", (camera,)).fetchone()[0]
        media = conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES (lower(hex(randomblob(32))), 'image', 10, 'originals/x.jpg', ?)",
            (now_utc(),)).lastrowid
        conn.execute("INSERT INTO frame(media_id) VALUES (?)", (media,))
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


def configure(project, *lines):
    toml = project.root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace("[archive]\n", "[archive]\n" + "\n".join(lines) + "\n", 1),
                    encoding="utf-8")


def model_run(project, mock=0):
    with project.conn:
        return project.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, params_json, "
            "is_mock) VALUES (?, ?, ?, '{}', '{}', ?)",
            (now_utc(), now_utc(), "mock" if mock else "stock", mock)).lastrowid


def frames_of(project, eid):
    return [r[0] for r in project.conn.execute(
        "SELECT f.id FROM event_capture ec JOIN capture c ON c.id=ec.capture_id "
        "JOIN frame f ON f.media_id=c.media_id WHERE ec.event_id=?", (eid,))]


def analysed(project, eid, run, state="done"):
    with project.conn:
        for frame in frames_of(project, eid):
            project.conn.execute(
                "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
                "VALUES (?, ?, 'detect', ?, ?)", (frame, run, state, now_utc()))


def empties(project, run, n, day="2026-02-01"):
    out = []
    for i in range(n):
        eid = add_event(project, f"{day}T{i // 60:02d}:{i % 60:02d}:00+00:00")
        analysed(project, eid, run)
        out.append(eid)
    return out


@pytest.fixture
def arch(webenv):
    project, client = webenv
    add_user(project, "olga", "range_officer", "olga-password-1")
    add_user(project, "adam", "admin", "adam-password-1")
    run = model_run(project)
    return project, client, run


def archive(client, h, ids):
    return client.post("/api/archive/events", headers=h, json={"event_ids": ids})


def state(project, eid):
    return scalar(project, "SELECT review_state FROM event WHERE id=?", eid)


def candidate_ids(client):
    return [r["event_id"] for r in client.get("/api/archive/candidates").json()["rows"]]


def drawn(project, client, run, n=3, *, size=3):
    """n archived events, a sample drawn, and the officer signed in."""
    configure(project, f"audit_sample_photos = {size}")
    ids = empties(project, run, n)
    assert archive(client, login(client, "rani"), ids).status_code == 200
    h = login(client, "olga")
    resp = client.post("/api/archive/audit", headers=h)
    assert resp.status_code == 200, resp.text
    return h, ids, resp.json()


def answer(client, h, item, result):
    return client.post(f"/api/archive/audit/{item['id']}/result", headers=h,
                       json={"result": result})


# --- roles -----------------------------------------------------------------------------------

GET, POST = "GET", "POST"
MATRIX = [  # method, path, body, roles that get past the role check
    (GET, "/api/archive/candidates", None, set(ROLES)),
    (GET, "/api/archive/events", None, set(ROLES)),
    (GET, "/api/archive/policy", None, set(ROLES)),
    (POST, "/api/archive/events", {"event_ids": [999999]}, {"rani", "olga", "adam"}),
    (POST, "/api/archive/restore", {"items": [{"event_id": 999999, "archive_id": 1}]},
     {"rani", "olga", "adam"}),
    (GET, "/api/archive/audit", None, {"olga", "adam"}),
    (POST, "/api/archive/audit", None, {"olga", "adam"}),
    (POST, "/api/archive/audit/999999/result", {"result": "empty_confirmed"}, {"olga", "adam"}),
]


@pytest.mark.parametrize(("method", "path", "body", "allowed"), MATRIX)
def test_role_matrix(arch, method, path, body, allowed):
    _, client, _ = arch
    for name in ROLES:
        h = login(client, name)
        status = client.request(method, path, headers=h, json=body).status_code
        assert (status != 403) == (name in allowed), (name, status)


@pytest.mark.parametrize(("method", "path", "body", "allowed"), MATRIX)
def test_every_route_needs_a_session_and_every_write_the_token(arch, method, path, body, allowed):
    _, client, _ = arch
    assert client.request(method, path, json=body).status_code == 401
    login(client, "adam")
    if method == POST:
        assert client.request(method, path, json=body).status_code == 403


def test_the_matrix_covers_every_archive_route(arch):
    _, client, _ = arch
    served = {(m.upper(), p) for p, ops in client.app.openapi()["paths"].items()
              if p.startswith("/api/archive") for m in ops}
    assert served == {(m, p.replace("999999", "{decision_id}")) for m, p, _, _ in MATRIX}


# --- possible empties ------------------------------------------------------------------------

def test_only_fully_analysed_events_without_any_box_are_candidates(arch):
    project, client, run = arch
    good, weak, failed, partial, decided = empties(project, run, 5)
    with project.conn:
        project.conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, 'animal', 0.011, '[0,0,1,1]')", (frames_of(project, weak)[0], run))
        project.conn.execute("UPDATE frame_analysis SET state='error' WHERE frame_id=?",
                             (frames_of(project, failed)[0],))
        project.conn.execute(
            "INSERT INTO frame(media_id, frame_index) SELECT media_id, 7 FROM frame WHERE id=?",
            (frames_of(project, partial)[0],))  # a second picture nobody has analysed
    never = add_event(project, "2026-02-01T09:00:00+00:00")
    record_review(project, decided, "skip", user_id=uid(project, "perumal"))
    login(client, "olga")
    body = client.get("/api/archive/candidates").json()
    assert [r["event_id"] for r in body["rows"]] == [good] and body["total"] == 1
    assert body["rows"][0]["frame_ids"] == frames_of(project, good)
    assert body["not_fully_analysed"] == len({failed, partial, never})


def test_an_event_without_boxes_counts_as_analysed_after_real_fusion(arch):
    """Fusion marks an event that has no detection at all as coverage 'none' (D-091), so the proof
    that its photos were analysed is frame_analysis, not that mark."""
    from vanam.events.fusion import fuse_events
    project, client, run = arch
    eid = empties(project, run, 1)[0]
    grouping = scalar(project, "SELECT id FROM grouping_run WHERE status='active'")
    fuse_events(project, grouping, event_ids=[eid])
    assert scalar(project, "SELECT analysis_coverage FROM event WHERE id=?", eid) == "none"
    h = login(client, "rani")
    assert candidate_ids(client) == [eid]
    assert archive(client, h, [eid]).status_code == 200


def test_a_ranger_is_not_offered_photos_only_a_mock_model_has_seen(arch):
    project, client, run = arch
    real, fake = empties(project, run, 1)[0], add_event(project, "2026-02-02T00:00:00+00:00")
    analysed(project, fake, model_run(project, mock=1))
    h = login(client, "rani")
    body = client.get("/api/archive/candidates").json()
    assert [r["event_id"] for r in body["rows"]] == [real] and body["photos_not_checked"] == 1
    assert archive(client, h, [fake]).status_code == 409
    login(client, "olga")
    assert candidate_ids(client) == [real, fake]


def test_a_ranger_neither_sees_nor_archives_a_restricted_event(arch):
    project, client, run = arch
    eid = empties(project, run, 1)[0]
    with project.conn:
        project.conn.execute("UPDATE capture SET restricted=1 WHERE id="
                             "(SELECT capture_id FROM event_capture WHERE event_id=?)", (eid,))
    h = login(client, "rani")
    assert candidate_ids(client) == []
    assert archive(client, h, [eid]).status_code == 409
    assert archive(client, login(client, "olga"), [eid]).status_code == 200
    login(client, "rani")
    assert client.get("/api/archive/events").json() == {"total": 0, "rows": []}


def test_a_ranger_cannot_archive_an_event_with_a_photo_they_may_not_open(arch):
    """The same photo can also belong to an event with a person; then a ranger cannot open it."""
    project, client, run = arch
    eid, other = empties(project, run, 2)
    with project.conn:
        project.conn.execute("INSERT INTO event_capture(event_id, capture_id) SELECT ?, capture_id "
                             "FROM event_capture WHERE event_id=?", (other, eid))
        project.conn.execute("UPDATE event SET has_person=1 WHERE id=?", (other,))
    h = login(client, "rani")
    assert client.get(f"/api/frames/{frames_of(project, eid)[0]}").status_code == 404
    assert archive(client, h, [eid]).status_code == 409
    assert archive(client, login(client, "olga"), [eid]).status_code == 200


# --- archive and restore ---------------------------------------------------------------------

def test_archive_changes_state_only_and_is_not_a_confirmed_empty(arch):
    project, client, run = arch
    ids = empties(project, run, 2)
    before = [tuple(r) for t in ("media", "capture", "frame", "detection")
              for r in project.conn.execute(f"SELECT * FROM {t} ORDER BY id")]
    body = archive(client, login(client), ids).json()
    assert [a["event_id"] for a in body["archived"]] == ids
    assert {state(project, e) for e in ids} == {"archived_auto"}
    assert scalar(project, "SELECT count(*) FROM review_action") == 0
    assert before == [tuple(r) for t in ("media", "capture", "frame", "detection")
                      for r in project.conn.execute(f"SELECT * FROM {t} ORDER BY id")]
    assert {tuple(r) for r in project.conn.execute(
        "SELECT calibration_id, threshold, model_run_id FROM archive_decision")} == {
        ("manual", 0.0, run)}
    assert scalar(project, "SELECT count(*) FROM audit_log WHERE action='manual_archive' "
                           "AND actor='web:rani'") == 2
    assert scalar(project, "SELECT has_reviews FROM grouping_run WHERE status='active'") == 1
    rows = client.get("/api/archive/events").json()["rows"]
    assert {(r["event_id"], r["archived_by"], r["manual"], r["can_restore"]) for r in rows} == {
        (e, "rani", True, True) for e in ids}
    assert not set(ids) & {r["event_id"] for r in client.get("/api/queue").json()}


def test_archive_is_all_or_nothing(arch):
    project, client, run = arch
    ids = empties(project, run, 3)
    h = login(client)
    record_review(project, ids[1], "accept", user_id=uid(project, "perumal"), labels=["deer"])
    resp = archive(client, h, ids)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "candidates_changed"
    assert resp.json()["event_ids"] == [ids[1]]
    assert [state(project, e) for e in ids] == ["pending", "accepted", "pending"]
    assert scalar(project, "SELECT count(*) FROM archive_decision") == 0


def test_batch_size_is_capped(arch):
    _, client, _ = arch
    h = login(client)
    assert archive(client, h, list(range(1, 202))).status_code == 422
    assert archive(client, h, []).status_code == 422


def restore(client, h, event_id, archive_id):
    return client.post("/api/archive/restore", headers=h, json={
        "items": [{"event_id": event_id, "archive_id": archive_id}]}).json()


def test_restore_returns_the_event_once_and_keeps_the_history(arch):
    project, client, run = arch
    eid = empties(project, run, 1)[0]
    h = login(client)
    first = archive(client, h, [eid]).json()["archived"][0]["archive_id"]
    assert restore(client, h, eid, first) == {"restored": [eid], "refused": []}
    assert state(project, eid) == "pending"
    assert restore(client, h, eid, first)["restored"] == []  # a repeat changes nothing
    assert scalar(project, "SELECT count(*) FROM review_action "
                           "WHERE action='restore_from_archive'") == 1
    assert scalar(project, "SELECT count(*) FROM archive_decision "
                           "WHERE restored_at IS NOT NULL") == 1
    # Archived again by someone else: the old Undo must not reverse the new choice.
    second = archive(client, login(client, "olga"), [eid]).json()["archived"][0]["archive_id"]
    assert second != first
    assert restore(client, login(client), eid, first)["refused"][0]["error"].startswith("changed")
    assert state(project, eid) == "archived_auto"


def test_an_auto_archived_event_needs_an_officer(arch):
    project, client, run = arch
    eid = empties(project, run, 1)[0]
    with project.conn:
        project.conn.execute("UPDATE event SET review_state='archived_auto' WHERE id=?", (eid,))
        log = project.conn.execute(
            "INSERT INTO audit_log(at, actor, action, entity, entity_id, after_json) "
            "VALUES (?, 'user:olga', 'auto_archive', 'event', ?, '{}')",
            (now_utc(), eid)).lastrowid
    h = login(client, "rani")
    row = client.get("/api/archive/events").json()["rows"][0]
    assert (row["manual"], row["can_restore"]) == (False, False)
    assert restore(client, h, eid, log)["restored"] == []
    assert restore(client, login(client, "olga"), eid, log)["restored"] == [eid]


# --- policy ----------------------------------------------------------------------------------

def test_policy_is_off_and_open_values_have_no_silent_default(arch):
    project, client, _ = arch
    login(client)
    assert "audit_sample_size = 30" in (project.root / "vanam.toml").read_text(encoding="utf-8")
    assert client.get("/api/archive/policy").json() == {
        "state": "off", "audit_sample_photos": None, "miss_rate_limit": None}


@pytest.mark.parametrize("line", ["audit_sample_photos = 0", "audit_sample_photos = true",
                                  'audit_sample_photos = "30"', "miss_rate_limit = 0.5\n"
                                  "audit_sample_photos = 2.5", "audit_sample_photos = = 3"])
def test_a_wrong_sample_size_counts_as_not_configured(arch, line):
    project, client, run = arch
    archive(client, login(client), empties(project, run, 1))
    configure(project, line)
    h = login(client, "olga")
    assert client.get("/api/archive/policy").json()["audit_sample_photos"] is None
    resp = client.post("/api/archive/audit", headers=h)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "sample_size_not_set"
    assert scalar(project, "SELECT sum(audit_sampled) FROM archive_decision") == 0


def test_policy_stays_off_even_with_auto_archive_enabled_and_a_calibration_file(arch):
    project, client, run = arch
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("enabled = false", "enabled = true"),
                    encoding="utf-8")
    (project.root / "calibration").mkdir(exist_ok=True)
    (project.root / "calibration" / "x.json").write_text("{}", encoding="utf-8")
    ids = empties(project, run, 1)
    login(client, "adam")
    assert client.get("/api/archive/policy").json()["state"] == "off"
    assert state(project, ids[0]) == "pending"


# --- random audit ----------------------------------------------------------------------------

def test_draw_is_random_repeatable_and_one_at_a_time(arch):
    project, client, run = arch
    h, _, view = drawn(project, client, run, n=12, size=4)
    sample = view["samples"][0]
    assert (sample["population"], sample["drawn"], sample["answered"]) == (12, 4, 0)
    assert view["not_drawn_yet"] == 8 and len(view["todo"]) == 4
    log = json.loads(scalar(project, "SELECT after_json FROM audit_log "
                                     "WHERE action='archive_audit_drawn'"))
    import random
    ids = [r[0] for r in project.conn.execute("SELECT id FROM archive_decision ORDER BY id")]
    random.Random(log["seed"]).shuffle(ids)
    assert ids[:4] == log["decision_ids"] == [i["id"] for i in view["todo"]]
    resp = client.post("/api/archive/audit", headers=h)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "audit_open"


def test_draw_with_nothing_archived(arch):
    project, client, _ = arch
    configure(project, "audit_sample_photos = 5")
    resp = client.post("/api/archive/audit", headers=login(client, "olga"))
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "nothing_to_draw"


def test_no_rate_until_every_photo_is_answered_then_an_exact_interval(arch):
    project, client, run = arch
    h, ids, view = drawn(project, client, run, n=5, size=3)
    for item in view["todo"][:2]:
        view = answer(client, h, item, "empty_confirmed").json()
        s = view["samples"][0]
        assert s["interval"] is None and s["found"] is None and s["counts"] is None
    s = answer(client, h, view["todo"][0], "empty_confirmed").json()["samples"][0]
    assert s["found"] == 0 and s["interval"]["low"] == 0
    assert s["interval"]["high"] == pytest.approx(1 - 0.025 ** (1 / 3), abs=1e-9)
    assert s["limit_shown_met"] is None  # no limit configured, so nothing is claimed
    assert {state(project, e) for e in ids} == {"archived_auto"}


def test_the_limit_is_compared_with_the_upper_end_never_the_point_value(arch):
    project, client, run = arch
    configure(project, "miss_rate_limit = 0.5")
    h, _, view = drawn(project, client, run)
    for item in view["todo"]:
        view = answer(client, h, item, "empty_confirmed").json()
    # 0 found of 3 is 0% as a point value, but the interval reaches 70.8%.
    assert view["samples"][0]["limit_shown_met"] is False


def test_limit_is_shown_met_only_by_a_real_run(arch):
    project, client, run = arch
    configure(project, "miss_rate_limit = 0.8")
    h, _, view = drawn(project, client, run)
    for item in view["todo"]:
        view = answer(client, h, item, "empty_confirmed").json()
    assert view["samples"][0]["limit_shown_met"] is True
    with project.conn:
        project.conn.execute("UPDATE model_run SET is_mock=1 WHERE id=?", (run,))
    s = client.get("/api/archive/audit").json()["samples"][0]
    assert s["mock"] is True and s["limit_shown_met"] is False


def test_a_find_returns_the_event_to_review_and_is_not_offered_again(arch):
    project, client, run = arch
    h, _, view = drawn(project, client, run)
    item = view["todo"][0]
    assert answer(client, h, item, "animal_found").status_code == 200
    assert state(project, item["event_id"]) == "pending"
    assert scalar(project, "SELECT audit_result FROM archive_decision WHERE id=?",
                  item["id"]) == "animal_found"
    login(client, "rani")
    assert item["event_id"] in {r["event_id"] for r in client.get("/api/queue").json()}
    assert item["event_id"] not in candidate_ids(client)


@pytest.mark.parametrize("found", ["person_found", "vehicle_found"])
def test_a_person_or_vehicle_found_hides_the_photo_from_rangers(arch, found):
    project, client, run = arch
    h, _, view = drawn(project, client, run)
    item = view["todo"][0]
    assert answer(client, h, item, found).status_code == 200
    assert scalar(project, "SELECT priority_class FROM event WHERE id=?",
                  item["event_id"]) == "protection"
    assert client.get("/api/queue").json()[0]["priority"] == "protection"
    login(client, "rani")
    assert item["event_id"] not in {r["event_id"] for r in client.get("/api/queue").json()}
    assert client.get(f"/api/events/{item['event_id']}").status_code == 404
    assert client.get(f"/api/frames/{item['frame_id']}").status_code == 404


def test_an_answer_is_given_once_and_only_for_a_drawn_photo(arch):
    project, client, run = arch
    h, _, view = drawn(project, client, run, n=2, size=1)
    item = view["todo"][0]
    assert answer(client, h, item, "nonsense").status_code == 422
    assert answer(client, h, item, "empty_confirmed").status_code == 200
    resp = answer(client, h, item, "animal_found")
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "already_answered"
    assert scalar(project, "SELECT audit_result FROM archive_decision WHERE id=?",
                  item["id"]) == "empty_confirmed"
    other = scalar(project, "SELECT id FROM archive_decision WHERE audit_sampled=0")
    assert answer(client, h, {"id": other}, "empty_confirmed").status_code == 404


def test_a_restored_event_in_the_sample_still_needs_its_answer(arch):
    project, client, run = arch
    h, _, view = drawn(project, client, run, n=1, size=1)
    item = view["todo"][0]
    log = scalar(project, "SELECT id FROM audit_log WHERE action='manual_archive'")
    assert restore(client, h, item["event_id"], log)["restored"]
    view = client.get("/api/archive/audit").json()
    assert view["todo"] == [item]
    s = answer(client, h, item, "animal_found").json()["samples"][0]
    assert s["found"] == 1 and s["interval"]["high"] == 1


def test_a_crash_while_saving_a_find_leaves_the_event_in_review(arch, monkeypatch):
    project, client, run = arch
    h, _, view = drawn(project, client, run)
    item = view["todo"][0]

    def broken(*args, **kwargs):
        raise RuntimeError("stopped")

    monkeypatch.setattr("vanam.web.api.archive.record_result", broken)
    assert answer(client, h, item, "person_found").status_code == 500
    assert state(project, item["event_id"]) == "pending"
    login(client, "rani")
    assert client.get(f"/api/frames/{item['frame_id']}").status_code == 404
    login(client, "olga")
    assert item["id"] in {i["id"] for i in client.get("/api/archive/audit").json()["todo"]}


@pytest.mark.parametrize(("hits", "n", "low", "high"), [
    (0, 50, 0.0, 0.0711), (4, 1000, 0.0011, 0.0102), (10, 10, 0.6915, 1.0),
    (5, 10, 0.1871, 0.8129), (0, 10000, 0.0, 0.00036882)])
def test_exact_interval_matches_known_values(hits, n, low, high):
    from vanam.web.api.archive import exact_interval
    got = exact_interval(hits, n)
    assert got[0] == pytest.approx(low, abs=6e-5) and got[1] == pytest.approx(high, abs=6e-5)


def test_exact_interval_refuses_an_empty_sample():
    from vanam.web.api.archive import exact_interval
    with pytest.raises(ValueError):
        exact_interval(0, 0)

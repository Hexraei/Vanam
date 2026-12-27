"""Visits routes: imports with their readiness, 'Prepare visits', the list and one visit.

Uses the real ingest, job runner, grouping and fusion with the mock models; ffmpeg is never
needed: video frames come from a fake extractor.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from fixtures.make_fixtures import jpeg_bytes
from fixtures.web import make_client

from vanam import jobs
from vanam.cameras import add_camera
from vanam.config import load_config
from vanam.db.repo import transaction
from vanam.ingest.run import ingest
from vanam.project import init_project, open_project
from vanam.review import event_is_restricted, record_review
from vanam.timeutil import now_utc
from vanam.users import add_user
from vanam.video.frames import FrameError
from vanam.web.api import visits

ROLES = {"rani": "ranger", "oviya": "range_officer", "perumal": "protection", "asha": "admin"}
SETTINGS = {"# event_gap_seconds = 300": "event_gap_seconds = 30",
            "placeholder_thresholds_accepted = false": "placeholder_thresholds_accepted = true"}


def make_project(tmp_path, settings=SETTINGS):
    root = init_project(tmp_path / "project", name="Visits test", mock=True)
    toml = root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    for old, new in settings.items():
        assert old in text
        text = text.replace(old, new)
    toml.write_text(text, encoding="utf-8")
    project = open_project(root)
    project.config = load_config(root)
    add_camera(project, "CAM-01", "Camera one")
    for name, role in ROLES.items():
        add_user(project, name, role, f"{name}-password-1", actor="test")
    return project


@pytest.fixture
def proj(tmp_path):
    project = make_project(tmp_path)
    yield project
    project.close()


def write_card(folder, offsets, *, seed=1, video=False):
    """A card with one photo per offset in seconds; pictures differ by seed."""
    dcim = folder / "DCIM" / "100MEDIA"
    dcim.mkdir(parents=True)
    start = datetime(2026, 3, 1, 6, 0, 0)
    for i, s in enumerate(offsets):
        (dcim / f"IMG_{i + 1:04d}.JPG").write_bytes(
            jpeg_bytes(seed * 1000 + i, when=start + timedelta(seconds=s)))
    if video:
        (dcim / "MOV_0001.MP4").write_bytes(b"not a real clip " + bytes([seed]) * 64)
    return folder


def copy_card(project, folder, **kw):
    """Copied with the command line: checked and in the project, but nothing prepared yet."""
    return ingest(project, folder, camera="CAM-01", actor="test", **kw).batch_id


def login(client, name="rani"):
    r = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    assert r.status_code == 200
    client.headers["X-Vanam-Token"] = r.json()["token"]
    return client


def run_jobs(project):
    while jobs.run_next(project, actor="test") is not None:
        pass


def prepare(client, batch_id):
    return client.post(f"/api/visits/batches/{batch_id}/prepare")


def batch_of(client, batch_id):
    body = client.get("/api/visits/batches").json()
    return next(b for b in body["batches"] if b["id"] == batch_id)


def one(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def set_event(project, event_id, **cols):
    with transaction(project.conn):
        for k, v in cols.items():
            project.conn.execute(f"UPDATE event SET {k}=? WHERE id=?", (v, event_id))


def real_pass(project):
    """Every frame checked by a real model that found nothing."""
    with transaction(project.conn):
        run = project.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, params_json, "
            "is_mock) VALUES (?, ?, 'stock', '{}', '{}', 0)", (now_utc(), now_utc())).lastrowid
        project.conn.execute(
            "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, at) "
            "SELECT id, ?, 'detect', 'done', ? FROM frame", (run, now_utc()))


# --- prepare -------------------------------------------------------------------------------

def test_prepare_turns_a_copied_card_into_visits_without_the_card(proj, tmp_path):
    card = write_card(tmp_path / "card", [0, 5, 10, 500, 1000])
    batch = copy_card(proj, card)
    (card / "DCIM").rename(card / "gone")  # the card has left: nothing may need it
    client = login(make_client(proj))
    before = batch_of(client, batch)
    assert before["needs_prepare"] and before["blocked"] is None and before["visits"] == 0

    r = prepare(client, batch)
    assert r.status_code == 202
    assert batch_of(client, batch)["blocked"] == "running"
    run_jobs(proj)

    after = batch_of(client, batch)
    assert after["job"]["state"] == "done"
    assert not after["needs_prepare"] and after["blocked"] == "nothing_to_prepare"
    assert one(proj, "SELECT count(*) FROM event") == 3
    assert one(proj, "SELECT count(*) FROM import_batch") == 1  # the card was not copied again


def test_prepare_twice_starts_one_job(proj, tmp_path):
    batch = copy_card(proj, write_card(tmp_path / "card", [0]))
    client = login(make_client(proj))
    assert prepare(client, batch).status_code == 202
    again = prepare(client, batch)
    assert again.status_code == 409 and again.json()["error"]["code"] == "running"
    run_jobs(proj)
    done = prepare(client, batch)
    assert done.status_code == 409 and done.json()["error"]["code"] == "nothing_to_prepare"
    assert one(proj, "SELECT count(*) FROM job WHERE kind='prepare'") == 1


def test_prepare_refuses_while_the_same_card_is_being_imported(proj, tmp_path):
    card = write_card(tmp_path / "card", [0])
    batch = copy_card(proj, card)
    jobs.submit_import(proj, source=str(card), camera=None, label=None, user_id=1)
    r = prepare(login(make_client(proj)), batch)
    assert r.status_code == 409 and r.json()["error"]["code"] == "running"


def test_a_failed_job_can_be_prepared_again_and_is_the_same_job(proj, tmp_path, monkeypatch):
    from vanam.analyze import AnalyzeError

    batch = copy_card(proj, write_card(tmp_path / "card", [0, 5]))
    client = login(make_client(proj))
    prepare(client, batch)

    def broken(*a, **k):
        raise AnalyzeError("no weights at C:\\secret\\weights")

    with monkeypatch.context() as m:
        m.setattr(jobs, "analyze", broken)
        run_jobs(proj)
    failed = client.get("/api/visits/batches")
    assert "secret" not in failed.text
    view = batch_of(client, batch)
    assert view["job"]["state"] == "failed" and view["job"]["step"] == "analyse"
    assert view["needs_prepare"] and view["blocked"] is None
    assert prepare(client, batch).status_code == 202
    run_jobs(proj)
    assert batch_of(client, batch)["visits"] >= 0
    assert one(proj, "SELECT count(*) FROM event") == 1
    assert one(proj, "SELECT count(*) FROM job WHERE kind='prepare'") == 1


@pytest.mark.parametrize("old, new, key", [
    ("event_gap_seconds = 30", "# event_gap_seconds = 30", "events.event_gap_seconds"),
    ("placeholder_thresholds_accepted = true", "placeholder_thresholds_accepted = false",
     "acceptance.placeholder_thresholds_accepted"),
    ("protection_conf = 0.2", "# protection_conf = 0.2", "fusion.protection_conf"),
    ("suggest_min_score = 0.2", "# suggest_min_score = 0.2", "fusion.suggest_min_score"),
    ("classify_min_conf = 0.1", "# classify_min_conf = 0.1", "model.classify_min_conf"),
])
def test_a_missing_setting_is_named_and_nothing_starts(tmp_path, old, new, key):
    project = make_project(tmp_path)
    try:
        toml = project.root / "vanam.toml"
        text = toml.read_text(encoding="utf-8")
        assert old in text
        toml.write_text(text.replace(old, new, 1), encoding="utf-8")
        project.config = load_config(project.root)
        batch = copy_card(project, write_card(tmp_path / "card", [0]))
        client = login(make_client(project))
        settings = client.get("/api/visits/batches").json()["settings"]
        assert settings["missing"] == [key]
        r = prepare(client, batch)
        assert r.status_code == 409 and r.json()["error"]["code"] == "settings_missing"
        assert one(project, "SELECT count(*) FROM job WHERE kind='prepare'") == 0
    finally:
        project.close()


def test_an_unfinished_copy_is_not_prepared(proj, tmp_path):
    batch = copy_card(proj, write_card(tmp_path / "card", [0]))
    with transaction(proj.conn):
        proj.conn.execute("UPDATE import_batch SET status='partial' WHERE id=?", (batch,))
    client = login(make_client(proj))
    assert batch_of(client, batch)["blocked"] == "copy_unfinished"
    r = prepare(client, batch)
    assert r.status_code == 409 and r.json()["error"]["code"] == "copy_unfinished"


# --- roles ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name, allowed", [
    ("rani", True), ("oviya", True), ("asha", True), ("perumal", False)])
def test_who_may_prepare(proj, tmp_path, name, allowed):
    batch = copy_card(proj, write_card(tmp_path / "card", [0]))
    client = login(make_client(proj), name)
    r = prepare(client, batch)
    assert r.status_code == (202 if allowed else 403)
    assert one(proj, "SELECT count(*) FROM job WHERE kind='prepare'") == int(allowed)


@pytest.mark.parametrize("name", list(ROLES))
def test_every_role_may_read(proj, tmp_path, name):
    batch = copy_card(proj, write_card(tmp_path / "card", [0]))
    client = login(make_client(proj), name)
    assert client.get("/api/visits/batches").status_code == 200
    assert client.get(f"/api/visits?batch_id={batch}").status_code == 200


def test_signed_out_and_tokenless_requests_are_refused(proj, tmp_path):
    batch = copy_card(proj, write_card(tmp_path / "card", [0]))
    client = make_client(proj)
    for path in ("/api/visits/batches", f"/api/visits?batch_id={batch}", "/api/visits/1"):
        assert client.get(path).status_code == 401
    assert prepare(client, batch).status_code == 401
    login(client)
    del client.headers["X-Vanam-Token"]
    assert prepare(client, batch).status_code == 403


def test_unknown_ids_are_404(proj):
    client = login(make_client(proj))
    assert prepare(client, 99).status_code == 404
    assert client.get("/api/visits?batch_id=99").status_code == 404
    assert client.get("/api/visits/99").status_code == 404


# --- the list and one visit ------------------------------------------------------------------

@pytest.fixture
def prepared(proj, tmp_path):
    batch = copy_card(proj, write_card(tmp_path / "card", [0, 5, 10, 500, 1000, 1500, 2000, 2500]))
    prepare(login(make_client(proj)), batch)
    run_jobs(proj)
    # Known starting point whatever the mock detector saw: nobody in any photo.
    with transaction(proj.conn):
        proj.conn.execute("UPDATE event SET has_person=0, has_vehicle=0")
        proj.conn.execute("UPDATE capture SET restricted=0")
    return proj, batch


def rows(client, batch, query=""):
    r = client.get(f"/api/visits?batch_id={batch}{query}")
    assert r.status_code == 200
    return r.json()


def test_the_list_describes_each_visit(prepared):
    proj, batch = prepared
    body = rows(login(make_client(proj), "oviya"), batch)
    assert [v["number"] for v in body["rows"]] == [1, 2, 3, 4, 5, 6]
    first = body["rows"][0]
    assert first["photos"] == 3 and first["videos"] == 0 and first["unchecked"] == 0
    assert first["start_local"] == "2026-03-01T06:00:00+05:30"  # the project's own zone
    assert first["camera"] == "CAM-01"
    assert len(first["frames"]) == 3 and all(f["viewable"] for f in first["frames"])
    s = body["summary"]
    assert (s["visits"], s["files"], s["unchecked"]) == (6, 8, 0)
    assert s["animal"] == sum(v["animal"] for v in body["rows"])
    assert s["no_animal"] == sum(v["no_animal"] for v in body["rows"])
    assert body["gap_seconds"] == 30
    assert body["models"]["mock"] is True and body["models"]["detector"]
    assert str(proj.root) not in json.dumps(body) and "originals/" not in json.dumps(body)


def test_suggestions_carry_the_score_of_each_frame(prepared):
    proj, batch = prepared
    body = rows(login(make_client(proj), "oviya"), batch)
    suggested = [v for v in body["rows"] if v["suggestions"]]
    assert suggested, "the mock models must suggest something for this test to mean anything"
    for v in suggested:
        top = v["suggestions"][0]
        assert top["label"]["raw"] and v["best"]["bbox"] and 0 <= v["best"]["score"] <= 1
        want = proj.conn.execute(
            "SELECT max(cl.score) FROM event_suggestion s JOIN event_suggestion_evidence x "
            "ON x.suggestion_id=s.id JOIN classification cl ON cl.detection_id=x.detection_id "
            "AND cl.label=s.label WHERE s.id=?", (top["id"],)).fetchone()[0]
        scores = [f["label_score"] for f in v["frames"] if f["label_score"] is not None]
        assert max(scores) == pytest.approx(want, abs=1e-4)


def test_paging_keeps_numbers_and_totals(prepared):
    proj, batch = prepared
    client = login(make_client(proj))
    page = rows(client, batch, "&limit=2&offset=2")
    assert [v["number"] for v in page["rows"]] == [3, 4]
    assert page["total"] == 6 and page["summary"]["visits"] == 6
    assert client.get(f"/api/visits?batch_id={batch}&limit=0").status_code == 422


def test_show_filters_the_rows_but_not_the_totals_or_numbers(prepared):
    proj, batch = prepared
    client = login(make_client(proj), "oviya")
    everything = rows(client, batch)
    want = {"detected": [v["number"] for v in everything["rows"] if v["best"]],
            "suggested": [v["number"] for v in everything["rows"] if v["suggestions"]]}
    assert 0 < len(want["suggested"]) and len(want["detected"]) < 6
    for show, numbers in want.items():
        page = rows(client, batch, f"&show={show}")
        assert [v["number"] for v in page["rows"]] == numbers and page["total"] == len(numbers)
        assert page["summary"] == everything["summary"]
    assert everything["summary"]["suggested"] == len(want["suggested"])
    assert client.get(f"/api/visits?batch_id={batch}&show=other").status_code == 422


def test_rangers_get_no_photo_until_a_real_model_has_checked_it(prepared):
    proj, batch = prepared
    client = login(make_client(proj), "rani")
    for v in rows(client, batch)["rows"]:
        assert all(not f["viewable"] for f in v["frames"])
        if v["best"]:
            assert v["best"]["viewable"] is False and v["best"]["bbox"] is None
        detail = client.get(f"/api/visits/{v['event_id']}").json()
        assert all(not f["viewable"] and f["boxes"] == [] for f in detail["frames"])
    real_pass(proj)
    v = rows(client, batch)["rows"][0]
    assert all(f["viewable"] for f in v["frames"])
    for f in v["frames"]:
        assert client.get(f"/api/frames/{f['frame_id']}/thumb").status_code == 200


@pytest.mark.parametrize("flag", ["has_person", "has_vehicle"])
def test_a_visit_with_a_person_or_vehicle_does_not_exist_for_a_ranger(prepared, flag):
    proj, batch = prepared
    real_pass(proj)
    hidden = rows(login(make_client(proj), "oviya"), batch)["rows"][1]["event_id"]
    set_event(proj, hidden, **{flag: 1})
    assert event_is_restricted(proj.conn, hidden)

    ranger = login(make_client(proj), "rani")
    seen = rows(ranger, batch)
    assert hidden not in [v["event_id"] for v in seen["rows"]]
    assert [v["number"] for v in seen["rows"]] == [1, 2, 3, 4, 5]  # no gap gives it away
    assert (seen["total"], seen["summary"]["visits"], seen["summary"]["files"]) == (5, 5, 7)
    assert "person" not in json.dumps(seen) and "vehicle" not in json.dumps(seen)
    assert batch_of(ranger, batch)["visits"] == 5
    assert ranger.get(f"/api/visits/{hidden}").status_code == 404

    for name in ("oviya", "perumal", "asha"):
        client = login(make_client(proj), name)
        full = rows(client, batch)
        assert full["total"] == 6 and full["summary"][flag[4:]] == 1
        assert client.get(f"/api/visits/{hidden}").status_code == 200


def test_a_ranger_is_not_told_about_a_weak_person_detection(prepared):
    """Below the protection limit the visit is not restricted, but the box is still not theirs."""
    proj, batch = prepared
    real_pass(proj)
    event = rows(login(make_client(proj), "oviya"), batch)["rows"][0]
    frame = event["frames"][0]["frame_id"]
    with transaction(proj.conn):
        run = one(proj, "SELECT max(id) FROM model_run")
        proj.conn.execute(
            "INSERT INTO detection(frame_id, model_run_id, category, conf, bbox_json) "
            "VALUES (?, ?, 'person', 0.15, '[0.1,0.1,0.2,0.2]')", (frame, run))
    boxes = lambda c: client_boxes(c, event["event_id"])  # noqa: E731
    assert [b["category"] for b in boxes(login(make_client(proj), "oviya"))] == ["person"]
    assert boxes(login(make_client(proj), "rani")) == []


def client_boxes(client, event_id):
    detail = client.get(f"/api/visits/{event_id}").json()
    return [b for f in detail["frames"] for b in f["boxes"]]


def test_unknown_and_estimated_times_are_marked(prepared):
    proj, batch = prepared
    client = login(make_client(proj))
    ids = [v["event_id"] for v in rows(client, batch)["rows"]]
    set_event(proj, ids[0], time_unknown=1, start_utc=None, end_utc=None)
    with transaction(proj.conn):
        proj.conn.execute(
            "UPDATE capture SET timestamp_quality='fs_fallback' WHERE id IN "
            "(SELECT capture_id FROM event_capture WHERE event_id=?)", (ids[1],))
    by_id = {v["event_id"]: v for v in rows(client, batch)["rows"]}
    assert by_id[ids[0]]["start_local"] is None and by_id[ids[0]]["time_unknown"]
    assert by_id[ids[1]]["time_estimated"] and not by_id[ids[2]]["time_estimated"]


def test_a_changed_gap_is_not_claimed_for_old_visits(prepared):
    from dataclasses import replace

    proj, batch = prepared
    proj.config = replace(proj.config, event_gap_seconds=77)
    assert rows(login(make_client(proj)), batch)["gap_seconds"] is None


# --- videos ----------------------------------------------------------------------------------

def test_without_ffmpeg_photos_are_prepared_and_the_video_is_reported(proj, tmp_path, monkeypatch):
    monkeypatch.setattr(visits, "find_tool", lambda name: None)
    monkeypatch.setattr("vanam.video.frames.find_tool", lambda name: None)
    batch = copy_card(proj, write_card(tmp_path / "card", [0], video=True))
    client = login(make_client(proj), "oviya")
    assert client.get("/api/visits/batches").json()["video"] == {
        "ready": False, "reason": "ffmpeg_missing"}
    prepare(client, batch)
    run_jobs(proj)
    view = batch_of(client, batch)
    assert view["job"]["state"] == "done" and view["videos_waiting"] == 1
    assert not view["needs_prepare"]  # pressing again could not help
    body = rows(client, batch)
    assert sum(v["photos"] for v in body["rows"]) == 1
    waiting = [v for v in body["rows"] if v["videos"]]
    # A video nobody looked at is "not checked", never "no animal detected".
    assert waiting and all(v["unchecked"] and not v["no_animal"] for v in waiting)
    assert body["summary"]["unchecked"] == len(waiting)


def test_missing_frame_interval_is_a_video_problem_only(proj, tmp_path, monkeypatch):
    from dataclasses import replace

    monkeypatch.setattr(visits, "find_tool", lambda name: name)
    proj.config = replace(proj.config, frame_interval_seconds=None)
    client = login(make_client(proj))
    body = client.get("/api/visits/batches").json()
    assert body["video"] == {"ready": False, "reason": "interval_missing"}
    assert body["settings"]["missing"] == []


def fake_extract(project):
    """Stands in for ffmpeg: two still pictures for every video without frames."""
    from vanam.video.frames import ExtractResult

    done = ExtractResult()
    for (media_id,) in project.conn.execute(
            "SELECT id FROM media m WHERE kind='video' AND NOT EXISTS "
            "(SELECT 1 FROM frame f WHERE f.media_id=m.id)").fetchall():
        folder = project.root / "frames" / str(media_id)
        folder.mkdir(parents=True)
        with transaction(project.conn):
            for i in range(2):
                (folder / f"{i}.jpg").write_bytes(jpeg_bytes(7000 + media_id * 10 + i, when=None))
                project.conn.execute(
                    "INSERT INTO frame(media_id, frame_index, t_offset_s, extract_rule, "
                    "frame_relpath) VALUES (?, ?, ?, 'fake', ?)",
                    (media_id, i, float(i), f"frames/{media_id}/{i}.jpg"))
                done.frames_written += 1
    return done


def test_videos_are_picked_up_once_ffmpeg_is_there(proj, tmp_path, monkeypatch):
    def no_ffmpeg(project):
        raise FrameError("ffmpeg and ffprobe are required")

    batch = copy_card(proj, write_card(tmp_path / "card", [0], video=True))
    client = login(make_client(proj), "oviya")
    monkeypatch.setattr(jobs, "extract_frames", no_ffmpeg)
    prepare(client, batch)
    run_jobs(proj)
    before = {v["event_id"] for v in rows(client, batch)["rows"]}

    monkeypatch.setattr(visits, "find_tool", lambda name: name)
    monkeypatch.setattr(jobs, "extract_frames", fake_extract)
    assert batch_of(client, batch)["needs_prepare"]
    assert prepare(client, batch).status_code == 202
    run_jobs(proj)
    after = rows(client, batch)
    assert {v["event_id"] for v in after["rows"]} == before
    video = next(v for v in after["rows"] if v["videos"])
    assert video["unchecked"] == 0
    found = one(proj, "SELECT count(*) FROM detection d JOIN frame f ON f.id=d.frame_id "
                      "WHERE f.extract_rule='fake'")
    coverage = one(proj, "SELECT analysis_coverage FROM event WHERE id=?", video["event_id"])
    assert coverage == ("complete" if found else "none")  # fused again after the video was read
    assert found, "choose other fake pictures: the mock detector saw nothing"
    assert not batch_of(client, batch)["needs_prepare"]


def test_preparing_again_leaves_reviewed_and_fused_visits_alone(proj, tmp_path, monkeypatch):
    batch = copy_card(proj, write_card(tmp_path / "card", [0, 500, 1000, 1500, 2000], video=True))
    client = login(make_client(proj), "oviya")
    monkeypatch.setattr(visits, "find_tool", lambda name: name)
    monkeypatch.setattr(jobs, "extract_frames", lambda p: (_ for _ in ()).throw(FrameError("x")))
    prepare(client, batch)
    run_jobs(proj)
    events = [r[0] for r in proj.conn.execute("SELECT id FROM event ORDER BY id")]
    video = next(v for v in rows(client, batch)["rows"] if v["videos"])["event_id"]
    record_review(proj, video, "skip", user_id=1)

    def state():
        return [[tuple(r) for r in proj.conn.execute(sql)] for sql in (
            "SELECT * FROM event ORDER BY id", "SELECT * FROM event_suggestion ORDER BY id",
            "SELECT * FROM review_action ORDER BY id")]
    before = state()
    monkeypatch.setattr(jobs, "extract_frames", fake_extract)
    assert prepare(client, batch).status_code == 202
    run_jobs(proj)
    assert state() == before and len(events) == len(before[0])


def test_polling_does_not_keep_an_unattended_session_alive(proj):
    from datetime import UTC

    client = login(make_client(proj))
    sessions = client.app.state.web.sessions
    now = datetime.now(UTC)
    for minutes in (20, 40):
        sessions.clock = lambda m=minutes: now + timedelta(minutes=m)
        status = client.get("/api/visits/batches").status_code
    assert status == 401


@pytest.mark.parametrize("change, fused_again", [
    ("", True),
    ("UPDATE event SET review_state='accepted' WHERE id=:e", False),
    ("UPDATE event SET has_person=1 WHERE id=:e", False),
    ("INSERT INTO event_suggestion(event_id, label, label_set_id, fused_score, rank, fusion_rule, "
     "model_run_id) VALUES (:e, 'x', 'set', 0.5, 1, 'fuse_v1', "
     "(SELECT max(id) FROM model_run))", False),
])
def test_only_an_untouched_empty_visit_is_fused_again(proj, tmp_path, change, fused_again):
    """Each reason to leave a visit alone holds by itself."""
    batch = copy_card(proj, write_card(tmp_path / "card", [0, 500]))
    client = login(make_client(proj))
    prepare(client, batch)
    run_jobs(proj)
    event = one(proj, "SELECT min(id) FROM event")
    with transaction(proj.conn):
        proj.conn.execute("DELETE FROM event_suggestion_evidence")
        proj.conn.execute("DELETE FROM event_suggestion")
        proj.conn.execute("UPDATE event SET analysis_coverage='none', has_person=0, has_vehicle=0, "
                          "review_state='pending'")
        if change:
            proj.conn.execute(change, {"e": event})
        # Another visit is not fused yet, so that there is something to prepare.
        proj.conn.execute("UPDATE batch_event SET fused_at=NULL WHERE event_id<>?", (event,))
    assert prepare(client, batch).status_code == 202
    fused_at = one(proj, "SELECT fused_at FROM batch_event WHERE event_id=?", event)
    assert (fused_at is None) is fused_again

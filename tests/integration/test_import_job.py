"""Card import as one resumable background job ("Import and prepare").

Required properties:
- importing another card never changes reviewed events, their labels or their history;
- a restart after a crash at any step duplicates no capture, event, suggestion or job;
- a failed or partial import is reported plainly and can be retried to completion;
- restricted (person/vehicle) files from a new card stay hidden from roles without access.
"""
from __future__ import annotations

import shutil

import pytest
from fixtures.make_fixtures import build_card

from vanam import jobs
from vanam.analyze import AnalyzeError
from vanam.cameras import add_camera
from vanam.config import load_config
from vanam.ingest import copy as ingest_copy
from vanam.ingest.lock import ProjectLock
from vanam.project import init_project, open_project
from vanam.review import record_review
from vanam.users import add_user


class Killed(BaseException):
    """Stands in for the process dying: not an Exception, so nothing handles it."""


@pytest.fixture
def proj(tmp_path):
    root = init_project(tmp_path / "project", name="Import test", mock=True)
    toml = root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 30").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project = open_project(root)
    project.config = load_config(root)
    add_camera(project, "CAM-01", "Camera one")
    for name, role in (("oviya", "range_officer"), ("rani", "ranger"),
                       ("perumal", "protection")):
        add_user(project, name, role, f"{name}-password-1", actor="test")
    yield project
    project.close()


def one(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def officer(project):
    return one(project, "SELECT id FROM app_user WHERE name='oviya'")


def run_to_end(project):
    while jobs.run_next(project, actor="test") is not None:
        pass


def submit(project, card, camera="CAM-01"):
    job_id, _ = jobs.submit_import(project, source=str(card.root), camera=camera, label=None,
                                   user_id=officer(project))
    return job_id


def snapshot_event(project, eid):
    conn = project.conn
    return {
        "event": tuple(conn.execute("SELECT * FROM event WHERE id=?", (eid,)).fetchone()),
        "captures": [tuple(r) for r in conn.execute(
            "SELECT * FROM event_capture WHERE event_id=? ORDER BY capture_id", (eid,))],
        "suggestions": [tuple(r) for r in conn.execute(
            "SELECT * FROM event_suggestion WHERE event_id=? ORDER BY id", (eid,))],
        "actions": [tuple(r) for r in conn.execute(
            "SELECT * FROM review_action WHERE event_id=? ORDER BY id", (eid,))],
        "labels": [tuple(r) for r in conn.execute(
            "SELECT eo.* FROM event_observation eo JOIN review_action ra "
            "ON ra.id = eo.review_action_id WHERE ra.event_id=? ORDER BY eo.id", (eid,))],
    }


def no_duplicates(project):
    conn = project.conn
    assert one(project, "SELECT count(*) FROM job WHERE kind='prepare'") == \
        one(project, "SELECT count(DISTINCT params_json) FROM job WHERE kind='prepare'")
    assert one(project, "SELECT count(*) FROM job WHERE kind='ingest'") == 0
    # one capture per (batch, source file); one event per capture in the active run
    assert one(project, "SELECT count(*) FROM capture") == one(
        project, "SELECT count(DISTINCT batch_id || ':' || original_relpath) FROM capture")
    assert one(project, """SELECT count(*) FROM event_capture ec JOIN event e ON e.id=ec.event_id
                           JOIN grouping_run g ON g.id=e.grouping_run_id
                           WHERE g.status='active'""") == one(
        project, """SELECT count(DISTINCT ec.capture_id) FROM event_capture ec
                    JOIN event e ON e.id=ec.event_id JOIN grouping_run g
                    ON g.id=e.grouping_run_id WHERE g.status='active'""")
    assert one(project, "SELECT count(*) FROM event_suggestion") == one(
        project, "SELECT count(DISTINCT event_id || ':' || label) FROM event_suggestion")
    assert conn.execute("SELECT count(*) FROM batch_event WHERE fused_at IS NULL"
                        ).fetchone()[0] == 0


# --- the happy path -------------------------------------------------------------------------

def test_import_job_copies_analyses_and_groups_a_card(proj, tmp_path):
    card = build_card(tmp_path / "card", seed=1)
    job_id = submit(proj, card)
    assert jobs.job_view(proj, job_id)["state"] == "queued"
    run_to_end(proj)
    view = jobs.job_view(proj, job_id)
    assert view["state"] == "done"
    assert [s["name"] for s in view["steps"]] == list(jobs.STEPS)
    s = view["summary"]
    assert s["copied"] + s["already_had"] > 0 and s["new_events"] > 0
    assert s["events_in_review"] == s["new_events"]
    assert one(proj, "SELECT count(*) FROM batch_event") == s["new_events"]
    no_duplicates(proj)


def test_same_card_submitted_twice_is_one_job(proj, tmp_path):
    card = build_card(tmp_path / "card", seed=1)
    first, created = jobs.submit_import(proj, source=str(card.root), camera=None, label=None,
                                        user_id=officer(proj))
    again, created_again = jobs.submit_import(proj, source=str(card.root), camera=None,
                                              label=None, user_id=officer(proj))
    assert created and not created_again and first == again
    assert one(proj, "SELECT count(*) FROM job") == 1


# --- reviewed work survives another card ---------------------------------------------------

def test_reviewed_events_survive_importing_another_card(proj, tmp_path):
    submit(proj, build_card(tmp_path / "a", seed=1))
    run_to_end(proj)
    run_id = one(proj, "SELECT id FROM grouping_run WHERE status='active'")
    reviewed = [r[0] for r in proj.conn.execute("SELECT id FROM event ORDER BY id LIMIT 3")]
    rani = one(proj, "SELECT id FROM app_user WHERE name='rani'")
    record_review(proj, reviewed[0], "accept", user_id=rani, labels=["axis axis"])
    record_review(proj, reviewed[1], "correct", user_id=rani, labels=["sus scrofa"])
    record_review(proj, reviewed[2], "skip", user_id=rani)
    before = {e: snapshot_event(proj, e) for e in reviewed}
    events_before = one(proj, "SELECT count(*) FROM event")

    # Same camera, same clock times as card A: must never merge into A's events.
    submit(proj, build_card(tmp_path / "b", seed=2))
    run_to_end(proj)

    assert one(proj, "SELECT id FROM grouping_run WHERE status='active'") == run_id
    assert one(proj, "SELECT count(*) FROM grouping_run") == 1
    assert {e: snapshot_event(proj, e) for e in reviewed} == before
    assert one(proj, "SELECT count(*) FROM event") > events_before
    b_batch = one(proj, "SELECT max(id) FROM import_batch")
    mixed = one(proj, """SELECT count(*) FROM event_capture ec JOIN capture c
                         ON c.id = ec.capture_id WHERE ec.event_id IN
                         (SELECT event_id FROM batch_event WHERE batch_id <> ?)
                         AND c.batch_id = ?""", b_batch, b_batch)
    assert mixed == 0
    no_duplicates(proj)


def test_card_with_no_camera_set_does_not_merge_media(proj, tmp_path):
    """One card is not assumed to be one camera: without a camera, media never merge."""
    card = build_card(tmp_path / "card", seed=1)
    submit(proj, card, camera=None)
    run_to_end(proj)
    multi = one(proj, """SELECT count(*) FROM (SELECT ec.event_id FROM event_capture ec
                         JOIN capture c ON c.id = ec.capture_id GROUP BY ec.event_id
                         HAVING count(DISTINCT c.media_id) > 1 AND max(c.camera_id) IS NULL)""")
    assert multi == 0


# --- crash at each step, then restart ------------------------------------------------------

@pytest.mark.parametrize("where", ["copy", "analyse", "group", "fuse", "fuse_midway"])
def test_restart_after_crash_duplicates_nothing(proj, tmp_path, monkeypatch, where):
    card = build_card(tmp_path / "card", seed=1)
    # Reference: the same card imported cleanly in another project.
    ref_root = init_project(tmp_path / "ref", name="ref", mock=True)
    (ref_root / "vanam.toml").write_text(
        (proj.root / "vanam.toml").read_text(encoding="utf-8"), encoding="utf-8")
    ref = open_project(ref_root)
    ref.config = load_config(ref_root)
    add_camera(ref, "CAM-01", "Camera one")
    add_user(ref, "oviya", "range_officer", "oviya-password-1", actor="test")
    submit(ref, card)
    run_to_end(ref)
    expected = {t: one(ref, f"SELECT count(*) FROM {t}")
                for t in ("capture", "event", "event_suggestion", "import_batch", "media")}
    ref.close()

    calls = {"n": 0}

    def die(*_a, **_k):
        raise Killed()

    if where == "copy":
        real = ingest_copy.copy_to_temp

        def die_on_fifth(src, dst):
            calls["n"] += 1
            if calls["n"] == 5:
                raise Killed()
            return real(src, dst)
        monkeypatch.setattr(ingest_copy, "copy_to_temp", die_on_fifth)
    elif where == "analyse":
        monkeypatch.setattr(jobs, "analyze", die)
    elif where == "group":
        monkeypatch.setattr(jobs, "group_batch", die)
    elif where == "fuse":
        monkeypatch.setattr(jobs, "fuse_events", die)
    else:  # dies after fusion has written some events' suggestions
        import vanam.events.fusion as fusion
        real_run = fusion._event_run

        def die_on_third(conn, eid):
            calls["n"] += 1
            if calls["n"] == 3:
                raise Killed()
            return real_run(conn, eid)
        monkeypatch.setattr(fusion, "_event_run", die_on_third)

    job_id = submit(proj, card)
    with pytest.raises(Killed):
        jobs.run_next(proj, actor="test")
    assert jobs.job_view(proj, job_id)["state"] == "running"  # as a killed process leaves it
    monkeypatch.undo()

    # Server restart: recovery, then the worker picks the same job up again.
    assert jobs.recover_jobs(proj, actor="test") == [job_id]
    run_to_end(proj)
    assert jobs.job_view(proj, job_id)["state"] == "done"
    assert one(proj, "SELECT count(*) FROM job") == 1
    got = {t: one(proj, f"SELECT count(*) FROM {t}") for t in expected}
    assert got == expected
    no_duplicates(proj)


# --- failures are plain and recoverable ----------------------------------------------------

def test_failed_analysis_is_explained_and_retry_finishes(proj, tmp_path, monkeypatch):
    card = build_card(tmp_path / "card", seed=1)

    def unavailable(*_a, **_k):
        raise AnalyzeError("model files not found")
    monkeypatch.setattr(jobs, "analyze", unavailable)
    job_id = submit(proj, card)
    run_to_end(proj)
    view = jobs.job_view(proj, job_id)
    assert view["state"] == "failed"
    assert "model files not found" in view["error"]
    assert "safely copied" in view["error"]  # the officer learns the photos are not lost
    assert {s["name"]: s["state"] for s in view["steps"]}["copy"] == "done"
    assert view["can_retry"]

    monkeypatch.undo()
    jobs.retry_job(proj, job_id, actor="test")
    run_to_end(proj)
    assert jobs.job_view(proj, job_id)["state"] == "done"
    assert one(proj, "SELECT count(*) FROM import_batch") == 1
    no_duplicates(proj)


def test_partial_import_is_flagged_and_retry_completes_it(proj, tmp_path, monkeypatch):
    card = build_card(tmp_path / "card", seed=1)
    real = ingest_copy.copy_to_temp

    def flaky(src, dst):
        if src.name == "IMG_0003.JPG":
            raise OSError("card read error")
        return real(src, dst)
    monkeypatch.setattr(ingest_copy, "copy_to_temp", flaky)
    job_id = submit(proj, card)
    run_to_end(proj)
    view = jobs.job_view(proj, job_id)
    assert view["state"] == "done" and view["summary"]["partial"]
    assert any("IMG_0003.JPG" in p["file"] for p in view["problems"])
    assert view["can_retry"]

    monkeypatch.undo()
    jobs.retry_job(proj, job_id, actor="test")
    run_to_end(proj)
    view = jobs.job_view(proj, job_id)
    assert not any("IMG_0003.JPG" in p["file"] for p in view["problems"])
    assert one(proj, "SELECT count(*) FROM import_batch") == 1
    no_duplicates(proj)


def test_missing_card_fails_with_a_plain_reason(proj, tmp_path):
    job_id, _ = jobs.submit_import(proj, source=str(tmp_path / "gone"), camera=None,
                                   label=None, user_id=officer(proj))
    run_to_end(proj)
    view = jobs.job_view(proj, job_id)
    assert view["state"] == "failed" and "not available" in view["error"]


def test_waits_while_another_import_holds_the_lock(proj, tmp_path):
    card = build_card(tmp_path / "card", seed=1)
    job_id = submit(proj, card)
    lock = ProjectLock(proj.root / ".ingest.lock")
    lock.acquire()
    try:
        assert jobs.run_next(proj, actor="test") is None  # nothing could run yet
        view = jobs.job_view(proj, job_id)
        assert view["state"] == "queued" and view["waiting"]
    finally:
        lock.release()
    run_to_end(proj)
    assert jobs.job_view(proj, job_id)["state"] == "done"


# --- privacy -------------------------------------------------------------------------------

def test_new_person_frames_are_restricted_before_anyone_reviews(proj, tmp_path):
    submit(proj, build_card(tmp_path / "card", seed=1))
    run_to_end(proj)
    person_events = [r[0] for r in proj.conn.execute(
        "SELECT id FROM event WHERE has_person=1 OR has_vehicle=1")]
    assert person_events, "fixture must produce a protection event"
    from vanam.review import event_is_restricted, queue_events
    assert all(event_is_restricted(proj.conn, e) for e in person_events)
    ranger_ids = {q.event_id for q in queue_events(proj, role="ranger")}
    assert not ranger_ids & set(person_events)


def test_restarted_import_never_puts_another_card_under_the_first_cards_camera(
        proj, tmp_path, monkeypatch):
    """The server dies mid-copy, the card is swapped, and the job is queued again at start."""
    slot = tmp_path / "slot"
    job_id = submit(proj, build_card(slot, seed=1, n_images=4))
    real, calls = ingest_copy.copy_to_temp, {"n": 0}

    def crash(src, tmp):
        calls["n"] += 1
        if calls["n"] == 3:
            raise Killed
        real(src, tmp)
    with monkeypatch.context() as mp:
        mp.setattr(ingest_copy, "copy_to_temp", crash)
        with pytest.raises(Killed):
            jobs.run_next(proj, actor="t")
    shutil.move(slot, tmp_path / "first")
    build_card(slot, seed=9, n_images=4)
    jobs.recover_jobs(proj, actor="t")
    jobs.run_next(proj, actor="t")
    view = jobs.job_view(proj, job_id)
    assert view["state"] == "failed" and "start a new import" in view["error"]
    assert one(proj, "SELECT count(*) FROM import_batch") == 1

    shutil.rmtree(slot)
    shutil.move(tmp_path / "first", slot)            # the first card goes back in: Retry works
    jobs.retry_job(proj, job_id, actor="t")
    jobs.run_next(proj, actor="t")
    assert jobs.job_view(proj, job_id)["state"] == "done"
    assert one(proj, "SELECT count(*) FROM import_batch") == 1

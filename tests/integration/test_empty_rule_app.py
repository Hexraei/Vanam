"""The empty-frame rule through the app (D-220), with non-mock stub models.

Stub models give each photo one of five behaviours, chosen from the photo's bytes so the detector
and classifier agree: nothing, weak clutter box + confident blank, strong animal, weak box the
classifier names a species for, and a person with a weak animal box + confident blank.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from fixtures.make_app_project import _configure
from fixtures.web import make_client

from vanam.analyze import analyze
from vanam.cameras import add_camera
from vanam.config import load_config
from vanam.empty_frames import (
    RestoreError,
    apply_rule,
    count_model_empty,
    is_model_empty,
    put_back,
    undo_put_back,
)
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.ingest.run import ingest
from vanam.models.api import ClassifyResult, Cls, ComponentInfo, Det, DetectResult
from vanam.models.mock import MockClassifier, MockDetector
from vanam.review import queue_count, queue_ids, record_review
from vanam.users import add_user

BLANK = "b1352c0b-9158-c0f72fd09ee6;;;;;;blank"
DEER = "uuid;mammalia;cetartiodactyla;cervidae;odocoileus;virginianus;white-tailed deer"
NONE, CLUTTER, STRONG, WEAK_SPECIES, PERSON = range(5)


def kind_of(path: str) -> int:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).digest()[0] % 5


class StubDetector(MockDetector):
    is_mock = False

    def info(self):
        i = super().info()
        return ComponentInfo(role="detector", name="stub-detector", version="1",
                             label_set_id=None, weights_sha256=[], license="x",
                             use_restriction=None, source_url=None) if i else i

    def detect(self, image_paths):
        out = []
        for p, base in zip(image_paths, super().detect(image_paths), strict=True):
            if base.error:
                out.append(base)
                continue
            k = kind_of(p)
            box = dict(x=0.1, y=0.1, w=0.1, h=0.1)
            dets = {NONE: [], CLUTTER: [Det("animal", 0.55, **box)],
                    STRONG: [Det("animal", 0.95, **box)],
                    WEAK_SPECIES: [Det("animal", 0.45, **box)],
                    PERSON: [Det("person", 0.9, **box), Det("animal", 0.55, **box)]}[k]
            out.append(DetectResult(path=p, detections=dets))
        return out


class StubClassifier(MockClassifier):
    is_mock = False
    applies_geofence = True

    def info(self):
        return ComponentInfo(role="classifier", name="stub-classifier", version="1",
                             label_set_id="stub-labels", weights_sha256=[], license="x",
                             use_restriction=None, source_url=None)

    def classify(self, items, *, country="IND", admin1=None):
        out = []
        for it in items:
            label, score = (BLANK, 0.97) if kind_of(it.path) in (CLUTTER, PERSON) else (DEER, 0.9)
            out.append(ClassifyResult(it.path, it.box, [Cls(label, score), Cls("other", 0.01)]))
        return out


def build(project, *, rule: str = "on"):
    toml = project.root / "vanam.toml"
    _configure(project.root, None)
    text = toml.read_text(encoding="utf-8").replace(
        "event_gap_seconds = 30", "event_gap_seconds = 1")
    toml.write_text(text.replace('empty_rule = "off"', f'empty_rule = "{rule}"')
                    .replace('classify_input = "crop"', 'classify_input = "frame"'),
                    encoding="utf-8")
    project.config = load_config(project.root)
    add_user(project, "rani", "ranger", "rani-password-1")
    add_user(project, "perumal", "protection", "perumal-password-1")
    add_camera(project, "C1", "Cam", actor="t")


@pytest.fixture
def env(project, card):
    build(project)
    ingest(project, card.root, camera="C1", actor="t")
    result = analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    run = group_events(project, actor="t")
    fuse_events(project, run.run_id)
    return project, result


def q(project, sql, *args):
    return project.conn.execute(sql, args).fetchall()


def frame_kinds(project, event_id):
    paths = q(project, "SELECT DISTINCT m.stored_relpath FROM event_capture ec JOIN capture c "
                       "ON c.id=ec.capture_id JOIN media m ON m.id=c.media_id WHERE "
                       "ec.event_id=?", event_id)
    return {kind_of(str(project.root / p[0])) for p in paths}


def all_events(project):
    return [r[0] for r in q(project, "SELECT id FROM event ORDER BY id")]


def test_verdicts_follow_the_rule_per_photo(env):
    project, result = env
    assert result.empty_rule_photos > 0 and not result.is_mock
    for r in q(project, "SELECT f.id, m.stored_relpath p, r.empty_by_rule v "
                        "FROM frame_empty_rule r JOIN frame f ON f.id=r.frame_id "
                        "JOIN media m ON m.id=f.media_id"):
        k = kind_of(str(project.root / r["p"]))
        assert r["v"] == int(k in (NONE, CLUTTER)), k      # weak+blank and no box are empty
    rule = json.loads(q(project, "SELECT rule_json FROM frame_empty_rule LIMIT 1")[0][0])
    assert rule == {"alarm_conf": 0.4, "blank_max_conf": 0.7, "blank_score": 0.9,
                    "version": "empty-v1"}


def test_detections_and_classifications_are_untouched_by_the_rule(project, card):
    build(project, rule="off")
    ingest(project, card.root, camera="C1", actor="t")
    analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    before = (q(project, "SELECT * FROM detection ORDER BY id"),
              q(project, "SELECT * FROM classification ORDER BY id"))
    before = [[tuple(r) for r in part] for part in before]
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'empty_rule = "off"', 'empty_rule = "on"'), encoding="utf-8")
    project.config = load_config(project.root)
    again = analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    assert again.frames_todo == 0 and again.empty_rule_photos > 0   # no model ran again
    after = [[tuple(r) for r in part] for part in (
        q(project, "SELECT * FROM detection ORDER BY id"),
        q(project, "SELECT * FROM classification ORDER BY id"))]
    assert before == after


def test_a_photo_with_a_person_is_never_empty(env):
    project, _ = env
    for e in all_events(project):
        if PERSON in frame_kinds(project, e):
            assert not is_model_empty(project.conn, project.config, e)
    persons = [e for e in all_events(project) if PERSON in frame_kinds(project, e)]
    assert persons and all(
        project.conn.execute("SELECT has_person FROM event WHERE id=?", (e,)).fetchone()[0]
        for e in persons)


def test_flagged_events_leave_the_default_queue_and_are_counted_separately(env):
    project, _ = env
    empty = [e for e in all_events(project) if is_model_empty(project.conn, project.config, e)]
    assert empty                                   # the card yields some
    for e in empty:
        assert frame_kinds(project, e) <= {NONE, CLUTTER}
    pending = set(queue_ids(project))
    assert not pending & set(empty)
    assert set(queue_ids(project, state="model_empty")) == set(empty)
    assert queue_count(project, state="model_empty") == len(empty) == count_model_empty(project)
    # everything else that was pending is still pending
    others = [e for e in all_events(project) if e not in empty]
    assert pending == set(others)


def test_off_gives_the_same_queue_as_before_and_flags_nothing(project, card):
    build(project, rule="off")
    ingest(project, card.root, camera="C1", actor="t")
    result = analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    group_events(project, actor="t")
    assert result.empty_rule_photos == 0
    assert q(project, "SELECT count(*) FROM frame_empty_rule")[0][0] == 0
    assert queue_count(project, state="model_empty") == 0
    assert len(queue_ids(project)) == len(all_events(project))


def test_mock_models_never_trigger_the_rule(project, card):
    build(project)
    ingest(project, card.root, camera="C1", actor="t")
    analyze(project, actor="t")                    # the mock detector and classifier
    assert q(project, "SELECT count(*) FROM frame_empty_rule")[0][0] == 0
    group_events(project, actor="t")
    assert queue_count(project, state="model_empty") == 0


def test_rerunning_analyze_is_idempotent(env):
    project, _ = env
    rows = q(project, "SELECT * FROM frame_empty_rule ORDER BY id")
    again = analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    assert again.empty_rule_photos == 0
    assert apply_rule(project, rows[0]["model_run_id"], actor="t") == 0
    assert [tuple(r) for r in q(project, "SELECT * FROM frame_empty_rule ORDER BY id")] == [
        tuple(r) for r in rows]


def test_a_change_of_rule_values_appends_new_verdicts_and_the_newest_counts(env):
    project, _ = env
    n_before = q(project, "SELECT count(*) FROM frame_empty_rule")[0][0]
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'empty_rule = "on"', 'empty_rule = "on"\nempty_blank_score = 0.99'), encoding="utf-8")
    project.config = load_config(project.root)
    analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    assert q(project, "SELECT count(*) FROM frame_empty_rule")[0][0] == 2 * n_before
    # the stub's blank is 0.97, below 0.99: clutter photos are no longer cleared by the rule
    for e in all_events(project):
        assert not (frame_kinds(project, e) == {CLUTTER})  or not is_model_empty(
            project.conn, project.config, e)


def test_burst_reuse_copies_carry_the_same_verdict(project, card):
    pytest.importorskip("numpy")
    build(project)
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "reuse_gate = false", "reuse_gate = true"), encoding="utf-8")
    project.config = load_config(project.root)
    ingest(project, card.root, camera="C1", actor="t")
    analyze(project, actor="t", detector=StubDetector(), classifier=StubClassifier())
    for r in q(project, "SELECT fr.frame_id, fr.source_frame_id FROM frame_reuse fr"):
        a, b = (q(project, "SELECT empty_by_rule FROM frame_empty_rule WHERE frame_id=?", f)
                for f in (r["frame_id"], r["source_frame_id"]))
        assert a and b and a[0][0] == b[0][0]


def test_put_back_returns_the_event_and_undo_hides_it_again(env):
    project, _ = env
    empty = [e for e in all_events(project) if is_model_empty(project.conn, project.config, e)]
    e = empty[0]
    uid = q(project, "SELECT id FROM app_user WHERE name='rani'")[0][0]
    put_back(project, e, user_id=uid, actor="t")
    assert e in queue_ids(project) and e not in queue_ids(project, state="model_empty")
    assert count_model_empty(project) == len(empty) - 1
    with pytest.raises(RestoreError):
        put_back(project, e, user_id=uid, actor="t")       # no longer marked empty
    undo_put_back(project, e, user_id=uid, actor="t")
    assert e not in queue_ids(project) and e in queue_ids(project, state="model_empty")
    with pytest.raises(RestoreError):
        undo_put_back(project, e, user_id=uid, actor="t")
    assert [r[0] for r in q(project, "SELECT action FROM empty_decision WHERE event_id=? "
                                     "ORDER BY id", e)] == ["not_empty", "undo_not_empty"]


def test_a_human_decision_beats_the_rule(env):
    project, _ = env
    e = next(e for e in all_events(project)
             if is_model_empty(project.conn, project.config, e))
    uid = q(project, "SELECT id FROM app_user WHERE name='rani'")[0][0]
    record_review(project, e, "skip", user_id=uid)
    assert not is_model_empty(project.conn, project.config, e)
    assert e not in queue_ids(project, state="model_empty")


def test_nothing_is_deleted_by_the_rule(env):
    project, _ = env
    assert q(project, "SELECT count(*) FROM detection")[0][0] > 0
    # every flagged photo still has its frame, media, detections and a capture in an event
    for r in q(project, "SELECT r.frame_id FROM frame_empty_rule r WHERE r.empty_by_rule=1"):
        assert q(project, "SELECT count(*) FROM frame f JOIN capture c ON c.media_id=f.media_id "
                          "JOIN event_capture ec ON ec.capture_id=c.id WHERE f.id=?",
                 r[0])[0][0] >= 1


def login(client, name):
    r = client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})
    return {"X-Vanam-Token": r.json()["token"]}


def test_api_view_counts_put_back_and_roles(env):
    project, _ = env
    client = make_client(project)
    h = login(client, "rani")
    empty = [e for e in all_events(project) if is_model_empty(project.conn, project.config, e)]
    counts = client.get("/api/queue/counts").json()
    assert counts["model_empty"] == len(empty)
    assert counts["pending"] == len(queue_ids(project, role="ranger"))
    listed = client.get("/api/queue", params={"state": "model_empty"}).json()
    assert {r["event_id"] for r in listed} == set(empty)
    assert all(r["priority"] != "protection" for r in listed)
    default = {r["event_id"] for r in client.get("/api/queue").json()}
    assert not default & set(empty)
    e = empty[0]
    detail = client.get(f"/api/events/{e}").json()
    assert detail["model_empty"] is True and detail["put_back"] is False
    # a write needs the token
    assert client.post(f"/api/events/{e}/put-back").status_code in (401, 403)
    assert client.post(f"/api/events/{e}/put-back", headers=h).status_code == 200
    assert client.post(f"/api/events/{e}/put-back", headers=h).status_code == 409
    assert e in {r["event_id"] for r in client.get("/api/queue").json()}
    d2 = client.get(f"/api/events/{e}").json()
    assert d2["model_empty"] is False and d2["put_back"] is True
    assert client.post(f"/api/events/{e}/put-back/undo", headers=h).status_code == 200
    assert client.post(f"/api/events/{e}/put-back/undo", headers=h).status_code == 409
    assert client.get(f"/api/events/{e}").json()["model_empty"] is True
    audited = [r[0] for r in q(project, "SELECT action FROM audit_log WHERE entity='event' "
                                        "AND entity_id=? ORDER BY id", e)]
    assert audited == ["empty_put_back", "empty_put_back_undone"]


def test_api_person_events_never_appear_in_the_model_empty_view(env):
    project, _ = env
    client = make_client(project)
    login(client, "perumal")
    ids = {r["event_id"] for r in client.get("/api/queue", params={"state": "model_empty"}).json()}
    persons = {e for e in all_events(project) if PERSON in frame_kinds(project, e)}
    assert persons and not ids & persons
    protect = {r["event_id"] for r in client.get("/api/queue").json()}
    assert persons <= protect                        # protection flow unchanged
    # put-back of a person event is refused (not empty by the rule)
    h = login(client, "perumal")
    assert client.post(f"/api/events/{next(iter(persons))}/put-back", headers=h).status_code == 409


def test_home_and_report_count_model_empty_on_their_own(env, tmp_path):
    project, _ = env
    empty = [e for e in all_events(project) if is_model_empty(project.conn, project.config, e)]
    client = make_client(project)
    login(client, "rani")
    home = client.get("/api/home").json()
    assert home["totals"]["model_empty_events"] == len(empty)
    from vanam.export.report import export_report
    export_report(project, tmp_path / "rep")
    csv_text = (tmp_path / "rep" / "range_report.csv").read_text(encoding="utf-8")
    import csv
    import io
    lines = [r for r in csv.reader(io.StringIO(csv_text))
             if len(r) == 5 and r[1] == "events the model says are empty"]
    assert lines and sum(int(r[4]) for r in lines) == len(empty)
    assert "empty-frame rule" in csv_text


def test_verdict_rows_are_append_only(env):
    import sqlite3
    project, _ = env
    for sql in ("UPDATE frame_empty_rule SET empty_by_rule = 1 - empty_by_rule",
                "DELETE FROM frame_empty_rule"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            project.conn.execute(sql)

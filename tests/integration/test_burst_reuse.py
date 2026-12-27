"""Burst reuse gate in `vanam analyze` (D-056), end to end with mock adapters."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import SimulatedCrash
from fixtures.make_fixtures import jpeg_bytes
from typer.testing import CliRunner

import vanam.analyze as analyze_mod
from vanam.analyze import analyze
from vanam.cameras import add_camera
from vanam.cli import app
from vanam.config import load_config
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.ingest.run import ingest
from vanam.models.api import Det, DetectResult
from vanam.models.mock import MockClassifier, MockDetector
from vanam.timeutil import now_utc

T0 = datetime(2026, 3, 1, 18, 0, 0)
BURST = ("B1.JPG", "B2.JPG", "B3.JPG")        # pixel-identical stills, 1 s apart


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def rows(project, sql, *args):
    return [tuple(r) for r in project.conn.execute(sql, args).fetchall()]


def set_toml(project, *pairs):
    toml = project.root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text
        text = text.replace(old, new)
    toml.write_text(text, encoding="utf-8")
    project.config = load_config(project.root)


def gate_on(project):
    set_toml(project, ("reuse_gate = false", "reuse_gate = true"))


def write_burst_card(root: Path) -> Path:
    """B1-B3: same pixels (different EXIF time, so different bytes and media) 1 s apart; D1:
    a different picture 1 s later (same burst, detected); S1: alone ten minutes later."""
    root.mkdir(parents=True)
    for i, name in enumerate(BURST):
        (root / name).write_bytes(jpeg_bytes(101, when=T0 + timedelta(seconds=i)))
    (root / "D1.JPG").write_bytes(jpeg_bytes(202, when=T0 + timedelta(seconds=3)))
    (root / "S1.JPG").write_bytes(jpeg_bytes(303, when=T0 + timedelta(minutes=10)))
    return root


@pytest.fixture
def burst_project(project, tmp_path):
    add_camera(project, "C1")
    ingest(project, write_burst_card(tmp_path / "burst_card"), camera="C1")
    # These tests count classifier inputs per box, which is what "crop" mode sends (the
    # default "frame" mode sends one whole-frame input per photo, tested in test_analyze).
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'classify_input = "frame"', 'classify_input = "crop"'), encoding="utf-8")
    project.config = load_config(project.root)
    return project


def frame_of(project, filename):
    return scalar(project, "SELECT f.id FROM frame f JOIN capture c ON c.media_id=f.media_id "
                           "WHERE c.original_filename=?", filename)


class CountingDetector(MockDetector):
    """Mock detector that records every path it is given; optional fixed outputs/errors."""

    def __init__(self, fixed: list[Det] | None = None, fail: tuple[str, ...] = (),
                 crash_on_call: int | None = None):
        self.paths: list[str] = []
        self.calls = 0
        self.fixed = fixed
        self.fail = fail
        self.crash_on_call = crash_on_call

    def detect(self, image_paths):
        self.calls += 1
        if self.crash_on_call == self.calls:
            raise SimulatedCrash()
        self.paths.extend(image_paths)
        out = super().detect(image_paths)
        res = []
        for r in out:
            if any(Path(r.path).name == f for f in self.fail) or \
                    any(r.path.endswith(f) for f in self.fail):
                res.append(DetectResult(r.path, [], error="simulated detector failure"))
            elif self.fixed is not None and not r.error:
                res.append(DetectResult(r.path, list(self.fixed)))
            else:
                res.append(r)
        return res


class CountingClassifier(MockClassifier):
    def __init__(self):
        self.items = []

    def classify(self, items, **kw):
        self.items.extend(items)
        return super().classify(items, **kw)


ANIMAL = [Det("animal", 0.9, 0.1, 0.1, 0.3, 0.3), Det("animal", 0.5, 0.5, 0.5, 0.2, 0.2)]


def stored_path(project, filename):
    rel = scalar(project, "SELECT m.stored_relpath FROM media m JOIN capture c ON "
                          "c.media_id=m.id WHERE c.original_filename=?", filename)
    return str(project.root / rel)


# --- gate off: unchanged behaviour -------------------------------------------------------

def test_gate_off_keeps_params_and_runs_the_detector_on_every_frame(burst_project):
    det = CountingDetector()
    result = analyze(burst_project, actor="t", detector=det)
    params = json.loads(scalar(burst_project, "SELECT params_json FROM model_run"))
    assert set(params) == {"classify_min_conf", "country", "admin1", "detector_spec",
                           "classifier_spec"}
    assert scalar(burst_project, "SELECT params_json FROM model_run") == json.dumps(
        params, sort_keys=True, separators=(",", ":"))
    assert len(det.paths) == 5 == result.detector_frames
    assert result.frames_reused == 0 and result.reuse_rule is None
    assert scalar(burst_project, "SELECT count(*) FROM frame_reuse") == 0
    session = json.loads(scalar(burst_project, "SELECT hardware_json FROM model_run"))
    assert "frames_reused" not in session["sessions"][0]


# --- gate on --------------------------------------------------------------------------------

def test_gate_on_detects_a_static_burst_once_and_copies_with_provenance(burst_project):
    gate_on(burst_project)
    det, cls = CountingDetector(fixed=ANIMAL), CountingClassifier()
    result = analyze(burst_project, actor="t", detector=det, classifier=cls)
    run = result.run_id
    sent = sorted(Path(p).name for p in det.paths)
    assert sent == sorted(Path(stored_path(burst_project, n)).name
                          for n in ("B1.JPG", "D1.JPG", "S1.JPG"))
    assert result.detector_frames == 3 and result.frames_reused == 2
    assert result.detect_done == 5 and result.detect_errors == 0
    assert result.reuse_rule == "burst_gate_v1;z=1.0;max=0.02;win=10"

    b1, b2, b3 = (frame_of(burst_project, n) for n in BURST)
    reuse = rows(burst_project, "SELECT frame_id, source_frame_id, change_score, rule FROM "
                                "frame_reuse WHERE model_run_id=? ORDER BY frame_id", run)
    assert reuse == [(b2, b1, 0.0, result.reuse_rule), (b3, b1, 0.0, result.reuse_rule)]
    params = json.loads(scalar(burst_project, "SELECT params_json FROM model_run WHERE id=?",
                               run))
    assert params["reuse_gate"] == result.reuse_rule

    src = rows(burst_project, "SELECT category, conf, bbox_json FROM detection WHERE "
                              "frame_id=? AND model_run_id=? ORDER BY id", b1, run)
    assert len(src) == 2
    for fid in (b2, b3):
        assert rows(burst_project, "SELECT category, conf, bbox_json FROM detection WHERE "
                                   "frame_id=? AND model_run_id=? ORDER BY id", fid, run) == src
        assert scalar(burst_project, "SELECT state FROM frame_analysis WHERE frame_id=? AND "
                                     "model_run_id=? AND stage='detect'", fid, run) == "done"
        assert scalar(burst_project, "SELECT state FROM frame_analysis WHERE frame_id=? AND "
                                     "model_run_id=? AND stage='classify'", fid, run) == "done"
    pairs = rows(burst_project,
                 "SELECT dc.detection_id, dc.source_detection_id FROM detection_copy dc")
    assert len(pairs) == 4
    for copy_id, src_id in pairs:
        assert scalar(burst_project, "SELECT frame_id FROM detection WHERE id=?", src_id) == b1
        cls_rows = "SELECT rank, label, score, label_set_id FROM classification " \
                   "WHERE detection_id=? ORDER BY rank"
        assert rows(burst_project, cls_rows, copy_id) == rows(burst_project, cls_rows, src_id)
        assert len(rows(burst_project, cls_rows, copy_id)) == 5

    # Copies never go to the classifier: 3 detected frames x 2 animal boxes.
    assert len(cls.items) == 6
    session = json.loads(scalar(burst_project, "SELECT hardware_json FROM model_run"))
    assert session["sessions"][-1]["frames_reused"] == 2
    assert session["sessions"][-1]["detector_frames"] == 3
    assert rows(burst_project, "SELECT DISTINCT state FROM capture") == [("analyzed",)]


def test_gate_on_and_off_are_different_runs(burst_project):
    off = analyze(burst_project, actor="t")
    gate_on(burst_project)
    on = analyze(burst_project, actor="t", detector=CountingDetector())
    assert on.run_id != off.run_id and on.frames_todo == 5 and on.frames_reused == 2


def test_copied_person_detection_restricts_the_reused_media(burst_project):
    gate_on(burst_project)
    analyze(burst_project, actor="t", detector=CountingDetector(
        fixed=[Det("person", 0.95, 0.2, 0.2, 0.3, 0.5)]))
    for name in BURST:
        assert scalar(burst_project, "SELECT restricted FROM capture WHERE "
                                     "original_filename=?", name) == 1


def test_copied_animal_detections_do_not_restrict(burst_project):
    gate_on(burst_project)
    analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL))
    assert scalar(burst_project, "SELECT max(restricted) FROM capture") == 0


def test_reused_frames_are_detected_normally_when_the_source_failed(burst_project):
    gate_on(burst_project)
    b1_path = stored_path(burst_project, "B1.JPG")
    det = CountingDetector(fixed=ANIMAL, fail=(Path(b1_path).name,))
    result = analyze(burst_project, actor="t", detector=det)
    assert result.detect_errors == 1 and result.frames_reused == 0
    assert result.detector_frames == 5
    assert scalar(burst_project, "SELECT count(*) FROM frame_reuse") == 0
    assert scalar(burst_project, "SELECT count(*) FROM detection_copy") == 0
    for name in ("B2.JPG", "B3.JPG"):
        assert scalar(burst_project, "SELECT state FROM frame_analysis WHERE frame_id=? AND "
                                     "stage='detect'", frame_of(burst_project, name)) == "done"


def test_changed_follow_up_frame_is_detected(burst_project):
    gate_on(burst_project)
    det = CountingDetector()
    analyze(burst_project, actor="t", detector=det)
    d1 = frame_of(burst_project, "D1.JPG")
    assert scalar(burst_project, "SELECT count(*) FROM frame_reuse WHERE frame_id=?", d1) == 0
    assert stored_path(burst_project, "D1.JPG") in det.paths


def test_crash_mid_detect_resumes_with_the_same_plan(burst_project):
    gate_on(burst_project)
    with pytest.raises(SimulatedCrash):
        analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL,
                                                                    crash_on_call=2),
                batch_size=1)
    again = CountingDetector(fixed=ANIMAL)
    result = analyze(burst_project, actor="t", detector=again, batch_size=1)
    assert result.resumed and scalar(burst_project, "SELECT count(*) FROM model_run") == 1
    assert sorted(again.paths) == sorted(stored_path(burst_project, n)
                                         for n in ("D1.JPG", "S1.JPG"))
    assert scalar(burst_project, "SELECT count(*) FROM frame_reuse") == 2
    assert scalar(burst_project, "SELECT count(*) FROM detection") == 10      # 5 frames x 2
    assert scalar(burst_project, "SELECT count(*) FROM frame_analysis WHERE stage='classify' "
                                 "AND state='done'") == 5


def test_crash_while_copying_classifications_is_completed_by_rerunning(burst_project,
                                                                        monkeypatch):
    gate_on(burst_project)
    real = analyze_mod._record_stage
    with burst_project.conn:
        analyze_mod.ensure_still_frames(burst_project.conn)     # frames exist before analyze
    b3 = frame_of(burst_project, "B3.JPG")

    def crashing(conn, frame_id, run_id, stage, error):
        if stage == "classify" and frame_id == b3:
            raise SimulatedCrash()
        return real(conn, frame_id, run_id, stage, error)

    monkeypatch.setattr(analyze_mod, "_record_stage", crashing)
    with pytest.raises(SimulatedCrash):
        analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL),
                batch_size=1)
    monkeypatch.setattr(analyze_mod, "_record_stage", real)
    cls = CountingClassifier()
    result = analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL),
                     classifier=cls, batch_size=1)
    assert result.resumed and cls.items == []      # nothing new for the classifier
    assert scalar(burst_project, "SELECT count(*) FROM frame_analysis WHERE stage='classify' "
                                 "AND state='done'") == 5
    dupes = scalar(burst_project, "SELECT count(*) FROM (SELECT detection_id, rank FROM "
                                  "classification GROUP BY 1, 2 HAVING count(*) > 1)")
    assert dupes == 0
    assert scalar(burst_project, "SELECT count(*) FROM classification c JOIN detection_copy "
                                 "dc ON dc.detection_id=c.detection_id") == 4 * 5


def test_source_classify_error_is_recorded_on_the_reused_frame(burst_project):
    gate_on(burst_project)

    class FailingClassifier(MockClassifier):
        def classify(self, items, **kw):
            from vanam.models.api import ClassifyResult
            return [ClassifyResult(i.path, i.box, [], error="boom") for i in items]

    result = analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL),
                     classifier=FailingClassifier())
    b1, b2 = frame_of(burst_project, "B1.JPG"), frame_of(burst_project, "B2.JPG")
    err = scalar(burst_project, "SELECT error FROM frame_analysis WHERE frame_id=? AND "
                                "stage='classify'", b2)
    assert err.startswith(f"source frame {b1}: ") and "boom" in err
    assert result.classify_errors == 5


def test_cli_summary_reports_reused_frames(burst_project):
    gate_on(burst_project)
    r = CliRunner().invoke(app, ["--project", str(burst_project.root), "analyze"])
    assert "frames reused      2" in r.output and "detector frames    3" in r.output
    assert "not validated" in r.output


# --- video frames: fusion equivalence -----------------------------------------------------

def _seed_with_animal() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for seed in range(1000, 1100):
            p = Path(d) / f"{seed}.jpg"
            p.write_bytes(jpeg_bytes(seed))
            [r] = MockDetector().detect([str(p)])
            if any(x.category == "animal" and x.conf >= 0.5 for x in r.detections):
                return seed
    raise AssertionError("no seed found")


def add_video_with_frames(project, frame_bytes: list[bytes]) -> int:
    conn = project.conn
    with conn:
        batch = conn.execute("INSERT INTO import_batch(started_at, finished_at, source_label, "
                             "status) VALUES (?, ?, 'v', 'complete')",
                             (now_utc(), now_utc())).lastrowid
        cam = conn.execute("SELECT id FROM camera WHERE code='C1'").fetchone()[0]
        mid = conn.execute("INSERT INTO media(sha256, kind, size_bytes, stored_relpath, "
                           "duration_s, created_at) VALUES ('v'||hex(randomblob(16)), 'video', "
                           "10, 'originals/vv/x.mp4', 3.0, ?)", (now_utc(),)).lastrowid
        conn.execute("INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
                     "captured_utc, timestamp_quality, was_duplicate_content, created_at) "
                     "VALUES (?, ?, ?, 'VID.MP4', '2026-03-01T12:00:00+00:00', 'container', "
                     "0, ?)", (mid, batch, cam, now_utc()))
        for i, data in enumerate(frame_bytes):
            rel = f"frames/{mid}/f{i:04d}.jpg"
            (project.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (project.root / rel).write_bytes(data)
            conn.execute("INSERT INTO frame(media_id, frame_index, t_offset_s, extract_rule, "
                         "frame_relpath) VALUES (?, ?, ?, 'interval:1.0', ?)",
                         (mid, i, float(i), rel))
    return mid


def suggestions(project, grouping_run):
    return rows(project, "SELECT s.label, s.label_set_id, round(s.fused_score, 9), s.rank "
                         "FROM event_suggestion s JOIN event e ON e.id=s.event_id WHERE "
                         "e.grouping_run_id=? ORDER BY e.id, s.rank", grouping_run)


def events(project, grouping_run):
    return rows(project, "SELECT analysis_coverage, has_person, has_vehicle, priority_class "
                         "FROM event WHERE grouping_run_id=? ORDER BY id", grouping_run)


def load_eval_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "burst_gate_eval.py"
    spec = importlib.util.spec_from_file_location("burst_gate_eval", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_reuse_on_identical_video_frames_gives_the_same_fused_suggestions(project, capsys):
    set_toml(project, ("# event_gap_seconds = 300", "event_gap_seconds = 300"),
             ("placeholder_thresholds_accepted = false",
              "placeholder_thresholds_accepted = true"))
    add_camera(project, "C1")
    same = jpeg_bytes(_seed_with_animal())
    add_video_with_frames(project, [same, same, same, jpeg_bytes(7)])

    off = analyze(project, actor="t", detector=CountingDetector())
    g_off = group_events(project).run_id
    fuse_events(project, g_off)
    assert events(project, g_off)[0][0] == "complete"

    gate_on(project)
    det = CountingDetector()
    on = analyze(project, actor="t", detector=det)
    assert len(det.paths) == 2 and on.frames_reused == 2
    g_on = group_events(project).run_id
    fuse_events(project, g_on)

    assert suggestions(project, g_on) and suggestions(project, g_on) == suggestions(project,
                                                                                     g_off)
    assert events(project, g_on) == events(project, g_off)
    assert events(project, g_on)[0][0] == "complete"
    on_run = scalar(project, "SELECT DISTINCT s.model_run_id FROM event_suggestion s JOIN "
                             "event e ON e.id=s.event_id WHERE e.grouping_run_id=?", g_on)
    assert on_run == on.run_id

    # The read-only comparison script agrees.
    mod = load_eval_script()
    assert mod.main(["--compare-runs", "--project", str(project.root), "--run-a",
                     str(off.run_id), "--run-b", str(on.run_id), "--conf", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "animal   presence at conf>=0.1: 4/4 frames agree" in out
    assert "same suggestion set: 1/1" in out and "same protection flag: 1/1" in out


def test_eval_script_manifest_mode(tmp_path, capsys):
    root = tmp_path / "data"
    (root / "img").mkdir(parents=True)
    lines = ["dataset,image_path,seq_id,frame_num,bbox_count"]
    for i in range(3):
        (root / "img" / f"a{i}.jpg").write_bytes(jpeg_bytes(11, when=T0 + timedelta(seconds=i)))
        lines.append(f"ds1,img/a{i}.jpg,s1,{i + 1},1")
    (root / "img" / "b0.jpg").write_bytes(jpeg_bytes(12))
    (root / "img" / "b1.jpg").write_bytes(jpeg_bytes(13))
    lines += ["ds1,img/b0.jpg,s2,1,", "ds1,img/b1.jpg,s2,2,2", "ds1,../escape.jpg,s3,1,0"]
    (root / "manifest.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    mod = load_eval_script()
    assert mod.main(["--manifest", str(root / "manifest.csv"), "--root", str(root),
                     "--max-change", "0.02"]) == 0
    out = capsys.readouterr().out
    assert "frames 5  sequences 2  follow-up frames 3  refused paths 1" in out
    assert "reused 2/5 frames = 40.0%" in out
    assert "reused pairs with box counts on both frames: 2; box-count disagreements: 0" in out


def test_gate_on_without_numpy_refuses_with_a_clear_message(burst_project, monkeypatch):
    gate_on(burst_project)
    monkeypatch.setattr(analyze_mod, "numpy_available", lambda: False)
    with pytest.raises(analyze_mod.AnalyzeError, match="needs numpy"):
        analyze(burst_project, actor="t", detector=CountingDetector())
    assert scalar(burst_project, "SELECT count(*) FROM model_run") == 0


# --- best boxes per burst (model.max_crops_per_burst, D-057) -------------------------------

def classified(project):
    return rows(project, "SELECT DISTINCT d.id FROM detection d JOIN classification c ON "
                         "c.detection_id=d.id ORDER BY d.id")


def test_burst_crop_cap_classifies_only_the_best_boxes_of_each_burst(burst_project):
    set_toml(burst_project, ("classify_min_conf = 0.1",
                             "classify_min_conf = 0.1\nmax_crops_per_burst = 2"))
    assert burst_project.config.crop_burst_window_seconds == 10.0
    cls = CountingClassifier()
    analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL), classifier=cls)
    params = json.loads(scalar(burst_project, "SELECT params_json FROM model_run"))
    assert params["max_crops_per_burst"] == 2
    assert params["crop_burst_window_seconds"] == 10.0
    # B1, B2, B3 and D1 form one burst (1 s apart): 8 animal boxes, only the best 2 go to the
    # classifier (both 0.9 boxes, the earliest detections first). S1 is a burst of its own.
    assert len(cls.items) == 4
    burst = [frame_of(burst_project, f) for f in (*BURST, "D1.JPG")]
    best = rows(burst_project, "SELECT id FROM detection WHERE frame_id IN (?,?,?,?) AND "
                               "conf=0.9 ORDER BY id LIMIT 2", *burst)
    s1 = rows(burst_project, "SELECT id FROM detection WHERE frame_id=?",
              frame_of(burst_project, "S1.JPG"))
    assert classified(burst_project) == sorted(best + s1)
    # Every frame finishes its classify stage; skipped boxes keep their detections.
    assert scalar(burst_project, "SELECT count(*) FROM frame_analysis WHERE stage='classify' "
                                 "AND state='done'") == 5
    assert scalar(burst_project, "SELECT count(*) FROM detection") == 10


def test_burst_crop_cap_window_splits_bursts(burst_project):
    set_toml(burst_project, ("classify_min_conf = 0.1",
                             "classify_min_conf = 0.1\nmax_crops_per_burst = 2\n"
                             "crop_burst_window_seconds = 0.5"))
    cls = CountingClassifier()
    analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL), classifier=cls)
    assert len(cls.items) == 10      # every still is its own burst: both boxes each


def test_burst_crop_cap_off_classifies_every_box(burst_project):
    cls = CountingClassifier()
    analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL), classifier=cls)
    assert len(cls.items) == 10
    assert burst_project.config.max_crops_per_burst is None


def test_burst_crop_cap_events_still_get_suggestions(burst_project):
    set_toml(burst_project, ("classify_min_conf = 0.1",
                             "classify_min_conf = 0.1\nmax_crops_per_burst = 1"),
             ("# event_gap_seconds = 300", "event_gap_seconds = 300"),
             ("placeholder_thresholds_accepted = false",
              "placeholder_thresholds_accepted = true"))
    analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL),
            classifier=CountingClassifier())
    fuse_events(burst_project, group_events(burst_project, actor="t").run_id)
    assert scalar(burst_project, "SELECT count(*) FROM event") > 0
    assert scalar(burst_project, "SELECT count(*) FROM event e WHERE NOT EXISTS "
                                 "(SELECT 1 FROM event_suggestion s WHERE s.event_id=e.id) "
                                 "AND e.analysis_coverage='complete'") == 0


def test_burst_crop_cap_with_gate_copies_the_chosen_classifications(burst_project):
    gate_on(burst_project)
    set_toml(burst_project, ("classify_min_conf = 0.1",
                             "classify_min_conf = 0.1\nmax_crops_per_burst = 1"))
    cls = CountingClassifier()
    result = analyze(burst_project, actor="t", detector=CountingDetector(fixed=ANIMAL),
                     classifier=cls)
    assert result.frames_reused == 2
    # Detected frames: B1, D1 (one burst) and S1: one box each.
    assert len(cls.items) == 2
    assert scalar(burst_project, "SELECT count(*) FROM frame_analysis WHERE stage='classify' "
                                 "AND state='done'") == 5

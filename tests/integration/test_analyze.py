"""`vanam analyze` (section 10 step 4) with mock models: runs, frames, resume, errors."""

from __future__ import annotations

import json

import pytest
from conftest import SimulatedCrash

from vanam.analyze import AnalyzeError, analyze
from vanam.config import load_config
from vanam.ingest.run import ingest
from vanam.models.api import ComponentInfo, DetectResult
from vanam.models.mock import MockClassifier, MockDetector


def q(project, sql, *args):
    return project.conn.execute(sql, args).fetchall()


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


@pytest.fixture
def ingested(project, card):
    ingest(project, card.root)
    return project


def test_analyze_records_a_mock_model_run(ingested):
    result = analyze(ingested, actor="tester")
    run = q(ingested, "SELECT * FROM model_run WHERE id=?", result.run_id)[0]
    assert run["is_mock"] == 1 and run["adapter"] == "mock" and run["finished_at"]
    det = json.loads(run["detector_json"])
    assert det["name"] == "mock-detector" and det["role"] == "detector"
    assert json.loads(run["classifier_json"])["label_set_id"]
    params = json.loads(run["params_json"])
    assert params["country"] == "IND" and "classify_min_conf" in params
    assert "platform" in json.loads(run["hardware_json"])
    assert result.is_mock


def test_one_still_frame_per_image_content_and_none_for_videos_yet(ingested, card):
    result = analyze(ingested, actor="tester")
    n_images = scalar(ingested, "SELECT count(*) FROM media WHERE kind='image'")
    assert scalar(ingested, "SELECT count(*) FROM frame") == n_images
    assert scalar(ingested, "SELECT count(*) FROM frame WHERE frame_index IS NOT NULL "
                            "OR frame_relpath IS NOT NULL") == 0
    assert result.videos_without_frames == len(card.videos)


def test_bad_files_are_counted_errors_not_fatal(ingested):
    result = analyze(ingested, actor="tester")
    assert result.detect_errors == 2                      # the corrupt and truncated JPEGs
    errs = q(ingested, "SELECT error FROM frame_analysis WHERE stage='detect' AND state='error'")
    assert len(errs) == 2 and all(e[0] for e in errs)
    assert result.detect_done == scalar(ingested, "SELECT count(*) FROM frame") - 2


def test_detections_and_classifications_are_stored_per_rules(ingested):
    result = analyze(ingested, actor="tester")
    min_conf = load_config(ingested.root).classify_min_conf
    for d in q(ingested, "SELECT * FROM detection WHERE model_run_id=?", result.run_id):
        x, y, w, h = json.loads(d["bbox_json"])
        assert 0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1
        ranks = [r[0] for r in q(ingested, "SELECT rank FROM classification WHERE "
                                           "detection_id=? ORDER BY rank", d["id"])]
        should_classify = d["category"] == "animal" and d["conf"] >= min_conf
        assert ranks == ([1, 2, 3, 4, 5] if should_classify else [])
    assert result.detections.get("animal", 0) > 0


def test_results_are_shared_across_captures_of_the_same_content(ingested, card):
    analyze(ingested, actor="tester")
    rows = q(ingested, "SELECT c.media_id FROM capture c WHERE c.original_filename IN (?, ?)",
             card.same_content[0].name, card.same_content[1].name)
    media_ids = {r[0] for r in rows}
    assert len(media_ids) == 1
    assert scalar(ingested, "SELECT count(*) FROM frame WHERE media_id=?", media_ids.pop()) == 1


def test_captures_become_analyzed(ingested):
    analyze(ingested, actor="tester")
    states = dict(q(ingested, "SELECT m.kind || ':' || c.state, count(*) FROM capture c "
                              "JOIN media m ON m.id=c.media_id GROUP BY 1"))
    assert "image:imported" not in states or states["image:imported"] == 2   # errored files
    assert states.get("video:analyzed") is None


def test_second_analyze_with_same_config_has_nothing_to_do(ingested):
    analyze(ingested, actor="tester")
    second = analyze(ingested, actor="tester")
    assert second.run_id is None and second.frames_todo == 0
    assert scalar(ingested, "SELECT count(*) FROM model_run") == 1


def test_retry_errors_reattempts_failed_frames(ingested):
    analyze(ingested, actor="tester")
    again = analyze(ingested, actor="tester", retry_errors=True)
    assert again.frames_todo == 2 and again.detect_errors == 2


def test_new_ingest_only_analyzes_new_frames(ingested, make_card):
    analyze(ingested, actor="tester")
    before = scalar(ingested, "SELECT count(*) FROM frame")
    ingest(ingested, make_card("card_b", seed=5, n_images=4).root)
    second = analyze(ingested, actor="tester")
    assert second.frames_todo == scalar(ingested, "SELECT count(*) FROM frame") - before


def test_changed_parameters_start_a_new_run_and_keep_the_old(ingested):
    first = analyze(ingested, actor="tester")
    toml = ingested.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "classify_min_conf = 0.1", "classify_min_conf = 0.5"), encoding="utf-8")
    ingested.config = load_config(ingested.root)
    second = analyze(ingested, actor="tester")
    assert second.run_id != first.run_id
    assert second.frames_todo == scalar(ingested, "SELECT count(*) FROM frame")
    assert scalar(ingested, "SELECT count(*) FROM detection WHERE model_run_id=?",
                  first.run_id) > 0


class CrashingDetector(MockDetector):
    def __init__(self, crash_on_call: int):
        self.calls = 0
        self.crash_on_call = crash_on_call

    def detect(self, image_paths):
        self.calls += 1
        if self.calls == self.crash_on_call:
            raise SimulatedCrash()
        return super().detect(image_paths)


def test_crash_mid_detect_resumes_same_run_without_duplicates(ingested, project, card,
                                                             tmp_path):
    with pytest.raises(SimulatedCrash):
        analyze(ingested, actor="t", detector=CrashingDetector(2), batch_size=5)
    run_id = scalar(ingested, "SELECT id FROM model_run")
    assert scalar(ingested, "SELECT finished_at FROM model_run") is None
    result = analyze(ingested, actor="t", batch_size=5)
    assert result.resumed and result.run_id == run_id
    assert scalar(ingested, "SELECT count(*) FROM model_run") == 1
    per_frame = q(ingested, "SELECT frame_id, count(*) FROM frame_analysis WHERE stage='detect' "
                            "GROUP BY frame_id HAVING count(*) > 1")
    assert per_frame == []
    fresh = analyze_fresh_copy(card, tmp_path)
    assert scalar(ingested, "SELECT count(*) FROM detection") == fresh["detections"]
    assert scalar(ingested, "SELECT count(*) FROM classification") == fresh["classifications"]


class CrashingClassifier(MockClassifier):
    def __init__(self):
        self.calls = 0

    def classify(self, items, *, country="IND", admin1=None):
        self.calls += 1
        if self.calls == 2:
            raise SimulatedCrash()
        return super().classify(items, country=country, admin1=admin1)


def test_crash_mid_classify_resumes_without_duplicate_classifications(ingested, card, tmp_path):
    with pytest.raises(SimulatedCrash):
        analyze(ingested, actor="t", classifier=CrashingClassifier(), batch_size=3)
    analyze(ingested, actor="t", batch_size=3)
    dupes = q(ingested, "SELECT detection_id, rank, count(*) FROM classification "
                        "GROUP BY detection_id, rank HAVING count(*) > 1")
    assert dupes == []
    fresh = analyze_fresh_copy(card, tmp_path)
    assert scalar(ingested, "SELECT count(*) FROM classification") == fresh["classifications"]


def analyze_fresh_copy(card, tmp_path):
    from vanam.project import init_project, open_project
    p = open_project(init_project(tmp_path / "fresh", name="fresh", mock=True))
    try:
        ingest(p, card.root)
        analyze(p, actor="t")
        return {"detections": scalar(p, "SELECT count(*) FROM detection"),
                "classifications": scalar(p, "SELECT count(*) FROM classification")}
    finally:
        p.close()


class WrongCountDetector(MockDetector):
    def detect(self, image_paths):
        return super().detect(image_paths)[:-1]


class InfoDetector(MockDetector):
    def info(self) -> ComponentInfo:
        return ComponentInfo(role="classifier", name="x", version="1", label_set_id=None,
                             weights_sha256=[], license="x", use_restriction=None,
                             source_url=None)


def test_adapter_breaking_the_contract_stops_the_run_and_records_nothing(ingested):
    with pytest.raises(AnalyzeError, match="contract"):
        analyze(ingested, actor="t", detector=WrongCountDetector())
    assert scalar(ingested, "SELECT count(*) FROM detection") == 0
    with pytest.raises(AnalyzeError, match="role"):
        analyze(ingested, actor="t", detector=InfoDetector())


class PathSwapDetector(MockDetector):
    def detect(self, image_paths):
        out = super().detect(image_paths)
        return [DetectResult(path="elsewhere", detections=r.detections) for r in out]


def test_results_must_come_back_for_the_paths_given(ingested):
    with pytest.raises(AnalyzeError, match="contract"):
        analyze(ingested, actor="t", detector=PathSwapDetector())


def test_missing_classify_min_conf_is_refused(ingested):
    toml = ingested.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("classify_min_conf = 0.1", ""),
                    encoding="utf-8")
    ingested.config = load_config(ingested.root)
    with pytest.raises(AnalyzeError, match="classify_min_conf"):
        analyze(ingested, actor="t")


def test_stock_models_refuse_clearly_without_weights(ingested, monkeypatch):
    monkeypatch.delenv("VANAM_STOCK_DETECTOR_WEIGHTS", raising=False)
    monkeypatch.delenv("VANAM_STOCK_CLASSIFIER_DIR", raising=False)
    toml = ingested.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace('detector = "mock"',
                                                             'detector = "stock"'),
                    encoding="utf-8")
    ingested.config = load_config(ingested.root)
    with pytest.raises(AnalyzeError, match="weights"):
        analyze(ingested, actor="t")


def test_concurrent_analyze_is_refused(ingested, monkeypatch):
    monkeypatch.setattr("vanam.ingest.lock.DEFAULT_WAIT_SECONDS", 0.2)
    from vanam.analyze import LOCK_FILE
    from vanam.ingest.lock import ProjectLock
    with ProjectLock(ingested.root / LOCK_FILE), pytest.raises(AnalyzeError, match="another"):
        analyze(ingested, actor="t")


def test_model_outputs_are_never_deleted(ingested):
    analyze(ingested, actor="t")
    for table in ("model_run", "detection", "classification", "frame_analysis", "frame"):
        with pytest.raises(Exception, match="never deleted"):
            ingested.conn.execute(f"DELETE FROM {table}")


class HalfFailingClassifier(MockClassifier):
    """Errors on every other item, so frames with several animals end up half classified."""

    def classify(self, items, *, country="IND", admin1=None):
        out = super().classify(items, country=country, admin1=admin1)
        from vanam.models.api import ClassifyResult
        return [ClassifyResult(r.path, r.box, [], error="simulated out-of-memory")
                if i % 2 else r for i, r in enumerate(out)]


def test_reclassifying_a_half_classified_frame_adds_no_duplicates(ingested, card, tmp_path):
    from vanam.analyze import AnalyzeResult, _classify_pass
    result = analyze(ingested, actor="t", classifier=HalfFailingClassifier(), batch_size=100)
    multi = q(ingested, "SELECT frame_id FROM detection WHERE category='animal' AND conf>=0.1 "
                        "GROUP BY frame_id HAVING count(*) >= 2")
    assert multi, "fixture precondition: some frame has two classifiable animals"
    assert result.classify_errors > 0
    _classify_pass(ingested, MockClassifier(), result.run_id, MockClassifier().info(), 100,
                   AnalyzeResult(run_id=result.run_id, resumed=True, is_mock=True,
                                 frames_todo=0))
    dupes = q(ingested, "SELECT detection_id, rank FROM classification "
                        "GROUP BY detection_id, rank HAVING count(*) > 1")
    assert dupes == []
    fresh = analyze_fresh_copy(card, tmp_path)
    assert scalar(ingested, "SELECT count(*) FROM classification") == fresh["classifications"]


class PersonDetector(MockDetector):
    def detect(self, image_paths):
        out = super().detect(image_paths)
        from vanam.models.api import Det
        return [DetectResult(path=r.path, detections=[Det("person", 0.9, 0.1, 0.1, 0.2, 0.2)])
                for r in out]


def test_person_detection_marks_capture_restricted(ingested):
    assert scalar(ingested, "SELECT count(*) FROM capture WHERE restricted=0") > 0
    analyze(ingested, actor="t", detector=PersonDetector())
    # every capture whose media has an analyzed frame is restricted
    assert scalar(ingested,
                  "SELECT count(*) FROM capture c WHERE c.restricted=0 AND EXISTS "
                  "(SELECT 1 FROM frame f WHERE f.media_id=c.media_id)") == 0
    assert scalar(ingested, "SELECT count(*) FROM capture WHERE restricted=1") > 0


class LowConfPersonDetector(MockDetector):
    """A junk person proposal like stock detectors emit on every frame (below the floor)."""
    def detect(self, image_paths):
        out = super().detect(image_paths)
        from vanam.models.api import Det
        return [DetectResult(path=r.path, detections=[Det("person", 0.05, 0.1, 0.1, 0.2, 0.2)])
                for r in out]


def test_sub_floor_person_proposal_does_not_restrict(ingested):
    analyze(ingested, actor="t", detector=LowConfPersonDetector())
    assert scalar(ingested, "SELECT count(*) FROM capture WHERE restricted=1") == 0


def test_animal_only_detections_leave_capture_unrestricted(ingested):
    analyze(ingested, actor="t")  # mock detector rolls are 85% animal but may vary
    restricted = scalar(ingested, "SELECT count(*) FROM capture WHERE restricted=1")
    assert restricted == scalar(
        ingested,
        "SELECT count(DISTINCT c.id) FROM capture c JOIN frame f ON f.media_id=c.media_id "
        "JOIN detection d ON d.frame_id=f.id "
        "WHERE d.category IN ('person','vehicle') AND d.conf >= 0.2")


def test_max_crops_per_frame_classifies_only_the_top_boxes(ingested):
    toml = ingested.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "classify_min_conf = 0.1", "classify_min_conf = 0.1\nmax_crops_per_frame = 1"),
        encoding="utf-8")
    ingested.config = load_config(ingested.root)
    result = analyze(ingested, actor="tester")
    assert json.loads(q(ingested, "SELECT params_json FROM model_run WHERE id=?",
                        result.run_id)[0][0])["max_crops_per_frame"] == 1
    capped = 0
    for (fid,) in q(ingested, "SELECT DISTINCT frame_id FROM detection WHERE model_run_id=?",
                    result.run_id):
        eligible = q(ingested, "SELECT id, conf FROM detection WHERE frame_id=? AND "
                               "model_run_id=? AND category='animal' AND conf>=0.1 "
                               "ORDER BY conf DESC, id", fid, result.run_id)
        done = [r[0] for r in q(ingested, "SELECT DISTINCT d.id FROM detection d JOIN "
                                          "classification c ON c.detection_id=d.id WHERE "
                                          "d.frame_id=? AND d.model_run_id=?", fid,
                                result.run_id)]
        assert done == [r[0] for r in eligible[:1]]
        capped += max(0, len(eligible) - 1)
    assert capped > 0            # the mock card has frames with several animal boxes


def test_default_run_records_cpu_and_no_crop_cap(ingested):
    result = analyze(ingested, actor="tester")
    run = q(ingested, "SELECT params_json, hardware_json FROM model_run WHERE id=?",
            result.run_id)[0]
    assert "max_crops_per_frame" not in json.loads(run[0])
    hw = json.loads(run[1])
    assert hw["device"] == "cpu" and hw["sessions"][0]["device"] == "cpu"


class RecordingClassifier(MockClassifier):
    calls: list = []
    applies_geofence = True        # records classify_input in the run's params, as stock does

    def classify(self, items, **kw):
        type(self).calls.append((list(items), kw))
        return super().classify(items, **kw)


def _set_classify_input(project, value):
    toml = project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'classify_input = "frame"', f'classify_input = "{value}"'), encoding="utf-8")
    project.config = load_config(project.root)


def test_frame_mode_classifies_each_photo_once_and_labels_every_animal_box(ingested):
    RecordingClassifier.calls = []
    result = analyze(ingested, actor="tester", classifier=RecordingClassifier())
    items = [i for call, _ in RecordingClassifier.calls for i in call]
    assert items and all(i.box is None for i in items)           # whole frames
    assert len({i.path for i in items}) == len(items)            # once per photo
    assert RecordingClassifier.calls[0][1] == {"country": "IND", "admin1": None}
    run = json.loads(q(ingested, "SELECT params_json FROM model_run WHERE id=?",
                       result.run_id)[0][0])
    assert run["classify_input"] == "frame"
    for (fid,) in q(ingested, "SELECT DISTINCT frame_id FROM detection WHERE model_run_id=? "
                              "AND category='animal' AND conf>=0.1", result.run_id):
        labels = {tuple(r) for r in q(
            ingested, "SELECT group_concat(c.label || c.score) FROM detection d JOIN "
                      "classification c ON c.detection_id=d.id WHERE d.frame_id=? AND "
                      "d.model_run_id=? GROUP BY d.id", fid, result.run_id)}
        assert len(labels) <= 1                                   # same result on every box


def test_crop_mode_keeps_one_input_per_box_and_a_separate_run(ingested):
    frame_run = analyze(ingested, actor="tester", classifier=RecordingClassifier())
    _set_classify_input(ingested, "crop")
    RecordingClassifier.calls = []
    crop_run = analyze(ingested, actor="tester", classifier=RecordingClassifier())
    items = [i for call, _ in RecordingClassifier.calls for i in call]
    assert items and all(i.box is not None for i in items)
    assert crop_run.run_id != frame_run.run_id

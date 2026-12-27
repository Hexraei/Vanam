"""`vanam analyze` (docs/CONTEXT.md section 10 step 4).

Runs the Detector over every frame not yet analysed under the same configuration, then the
Classifier over each animal detection at or above `classify_min_conf`. Results are stored per
frame, so they are shared by every capture of the same content. Per-file failures are recorded
and counted, never fatal. An interrupted run is resumed by running the command again.

With `[analysis] reuse_gate = true` (off by default; D-056), a follow-up frame of a burst that
looks the same as the last frame the detector saw reuses that frame's detections and
classifications as recorded copies (frame_reuse, detection_copy) instead of running the models
again. See burst_gate.py.
"""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import sys
import time
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from typing import TypeVar

from vanam.burst_gate import (
    Fingerprint,
    GateFrame,
    Reuse,
    group_bursts,
    load_fingerprint,
    numpy_available,
    plan_burst,
    rule_string,
)
from vanam.config import Config
from vanam.db.repo import audit, transaction
from vanam.empty_frames import apply_rule as apply_empty_rule
from vanam.ingest.lock import LockedError, ProjectLock
from vanam.models.api import (
    CATEGORIES,
    Classifier,
    ClassifyResult,
    ClassInput,
    ComponentInfo,
    Detector,
    DetectResult,
    box_is_valid,
)
from vanam.models.registry import ModelUnavailable, is_mock, load_classifier, load_detector
from vanam.project import Project
from vanam.timeutil import now_utc

LOCK_FILE = ".analyze.lock"
STILL_RULE = "still"
T = TypeVar("T")


class AnalyzeError(Exception):
    pass


@dataclass
class AnalyzeResult:
    run_id: int | None
    resumed: bool
    is_mock: bool
    frames_todo: int
    detect_done: int = 0
    detect_errors: int = 0
    detector_frames: int = 0      # frames sent to the detector in this session
    frames_reused: int = 0        # frames that reused a burst frame's detections (gate on)
    reuse_rule: str | None = None  # burst reuse gate rule when [analysis] reuse_gate = true
    classify_done: int = 0
    classify_errors: int = 0
    empty_rule_photos: int = 0    # photos given an empty-frame verdict in this session (D-220)
    detections: dict[str, int] = field(default_factory=dict)   # whole run, by category
    videos_without_frames: int = 0
    errors: list[tuple[str, str, str]] = field(default_factory=list)  # (stage, file, error)
    detector: ComponentInfo | None = None
    classifier: ComponentInfo | None = None


def _chunks(items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _canonical(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def ensure_still_frames(conn: sqlite3.Connection) -> int:
    """One analysis frame per still image (shared by all its captures)."""
    cur = conn.execute(
        "INSERT INTO frame(media_id, frame_index, t_offset_s, extract_rule, frame_relpath) "
        "SELECT m.id, NULL, NULL, ?, NULL FROM media m WHERE m.kind='image' AND NOT EXISTS "
        "(SELECT 1 FROM frame f WHERE f.media_id=m.id AND f.frame_index IS NULL)",
        (STILL_RULE,))
    return cur.rowcount


def _hardware(device: str = "cpu") -> dict[str, object]:
    return {"platform": platform.platform(), "python": sys.version.split()[0],
            "machine": platform.machine(), "processor": platform.processor(),
            "cpu_count": os.cpu_count(), "device": device}


def _load(project: Project, detector: Detector | None,
          classifier: Classifier | None) -> tuple[Detector, Classifier]:
    try:
        det = detector or load_detector(project.config.detector, project=project)
        cls = classifier or load_classifier(project.config.classifier, project=project)
    except (ModelUnavailable, ValueError) as e:
        raise AnalyzeError(str(e)) from e
    return det, cls


def analyze(project: Project, *, actor: str, detector: Detector | None = None,
            classifier: Classifier | None = None, batch_size: int = 16,
            retry_errors: bool = False,
            hardware_extra: dict[str, object] | None = None) -> AnalyzeResult:
    cfg = project.config
    if cfg.reuse_gate and not numpy_available():
        raise AnalyzeError("[analysis] reuse_gate = true needs numpy, which comes with the "
                           "stock extra (uv sync --extra stock). Install it or turn the gate "
                           "off.")
    if cfg.classify_min_conf is None:
        raise AnalyzeError("set [model] classify_min_conf in vanam.toml before analysing "
                           "(no silent default; see the comment in the default config)")
    det, cls = _load(project, detector, classifier)
    det_info, cls_info = det.info(), cls.info()
    if det_info.role != "detector" or cls_info.role != "classifier":
        raise AnalyzeError(f"adapter role mismatch: detector reports role {det_info.role!r}, "
                           f"classifier reports role {cls_info.role!r}")
    lock = ProjectLock(project.root / LOCK_FILE, what="analyze")
    try:
        lock.acquire()
    except LockedError as e:
        raise AnalyzeError(str(e)) from e
    try:
        return _analyze_locked(project, det, cls, det_info, cls_info, actor, batch_size,
                               retry_errors, hardware_extra or {})
    finally:
        lock.release()


def _analyze_locked(project: Project, det: Detector, cls: Classifier, det_info: ComponentInfo,
                    cls_info: ComponentInfo, actor: str, batch_size: int,
                    retry_errors: bool, hardware_extra: dict[str, object]) -> AnalyzeResult:
    conn = project.conn
    cfg = project.config
    with transaction(conn):
        ensure_still_frames(conn)
    videos_waiting = conn.execute(
        "SELECT count(*) FROM media m WHERE m.kind='video' AND NOT EXISTS "
        "(SELECT 1 FROM frame f WHERE f.media_id=m.id)").fetchone()[0]

    det_json = _canonical(asdict(det_info))
    cls_json = _canonical(asdict(cls_info))
    params = {"classify_min_conf": cfg.classify_min_conf, "country": cfg.country,
              "admin1": cfg.admin1, "detector_spec": cfg.detector,
              "classifier_spec": cfg.classifier}
    if getattr(cls, "applies_geofence", False):
        # The classifier filters by country and takes its input as configured (D-180); runs
        # from before that differ. Other classifiers keep their params unchanged.
        params["geofence"] = "speciesnet-v1"
        params["classify_input"] = cfg.classify_input
        if cfg.local_species != "off":
            # Only when on, so existing runs keep their params (D-200); labels are unchanged.
            params["local_species"] = cfg.local_species
    if cfg.max_crops_per_frame is not None:
        # Only when set, so existing projects keep their params and are not re-analysed.
        params["max_crops_per_frame"] = cfg.max_crops_per_frame
    if cfg.max_crops_per_burst is not None:
        params["max_crops_per_burst"] = cfg.max_crops_per_burst
        params["crop_burst_window_seconds"] = cfg.crop_burst_window_seconds
    rule: str | None = None
    if cfg.reuse_gate:
        # Only when enabled, so runs with the gate off keep byte-identical params_json and
        # keep matching their earlier runs.
        assert cfg.reuse_tile_z is not None and cfg.reuse_max_change is not None
        assert cfg.reuse_window_seconds is not None
        rule = rule_string(cfg.reuse_tile_z, cfg.reuse_max_change, cfg.reuse_window_seconds)
        params["reuse_gate"] = rule
    params_json = _canonical(params)
    mock = is_mock(det) or is_mock(cls)
    same = [r[0] for r in conn.execute(
        "SELECT id FROM model_run WHERE detector_json=? AND classifier_json=? AND params_json=?",
        (det_json, cls_json, params_json))]
    marks = ",".join("?" * len(same)) or "NULL"
    done_states = ("'done'",) if retry_errors else ("'done'", "'error'")
    todo = [r[0] for r in conn.execute(
        f"SELECT f.id FROM frame f WHERE (f.frame_index IS NULL OR f.frame_relpath IS NOT NULL) "
        f"AND NOT EXISTS (SELECT 1 FROM frame_analysis a WHERE a.frame_id=f.id "
        f"AND a.stage='detect' AND a.state IN ({','.join(done_states)}) "
        f"AND a.model_run_id IN ({marks})) ORDER BY f.id", same)]
    unfinished = conn.execute(
        f"SELECT id FROM model_run WHERE finished_at IS NULL AND id IN ({marks}) "
        f"ORDER BY id DESC LIMIT 1", same).fetchone()

    result = AnalyzeResult(run_id=None, resumed=unfinished is not None, is_mock=mock,
                           frames_todo=len(todo), videos_without_frames=videos_waiting,
                           detector=det_info, classifier=cls_info, reuse_rule=rule)
    if not todo and unfinished is None:
        # Nothing to detect, but the empty-frame rule may have been turned on or changed since.
        for rid in same:
            result.empty_rule_photos += apply_empty_rule(project, rid, actor=actor)
        return result

    if unfinished is not None:
        run_id = int(unfinished[0])
        with transaction(conn):
            audit(conn, actor, "model_run_resumed", "model_run", run_id)
    else:
        adapter = "mock" if mock else (
            "package" if "package:" in cfg.detector + cfg.classifier else "stock")
        with transaction(conn):
            new_id = conn.execute(
                "INSERT INTO model_run(started_at, adapter, detector_json, classifier_json, "
                "params_json, hardware_json, is_mock) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now_utc(), adapter, det_json, cls_json, params_json,
                 _canonical({**_hardware(_device_of(det, cls)), **hardware_extra, "sessions": []}),
                 int(mock))).lastrowid
            assert new_id is not None
            run_id = new_id
            audit(conn, actor, "model_run_started", "model_run", run_id,
                  after={"adapter": adapter, "is_mock": mock, "detector": det_info.name,
                         "classifier": cls_info.name, "params": params})
    result.run_id = run_id

    t0 = time.perf_counter()
    if rule is not None:
        detect_ids, reuse = _plan_reuse(project, run_id, todo)
    else:
        detect_ids, reuse = list(todo), []
    for chunk in _chunks(detect_ids, batch_size):
        _detect_chunk(project, det, run_id, chunk, result)
    if reuse:
        assert rule is not None
        _apply_reuse(project, det, run_id, reuse, rule, batch_size, result)
    t1 = time.perf_counter()
    _classify_pass(project, cls, run_id, cls_info, batch_size, result)
    _copy_classifications(project, run_id, batch_size, result)
    result.empty_rule_photos += apply_empty_rule(project, run_id, actor=actor)
    t2 = time.perf_counter()

    with transaction(conn):
        hw = json.loads(conn.execute("SELECT hardware_json FROM model_run WHERE id=?",
                                     (run_id,)).fetchone()[0] or "{}")
        session: dict[str, object] = {
            "at": now_utc(), "frames": len(todo), "device": _device_of(det, cls),
            "detect_seconds": round(t1 - t0, 3),
            "classify_seconds": round(t2 - t1, 3)}
        if rule is not None:
            session.update(frames_reused=result.frames_reused,
                           detector_frames=result.detector_frames)
        hw.setdefault("sessions", []).append(session)
        conn.execute("UPDATE model_run SET finished_at=?, hardware_json=? WHERE id=?",
                     (now_utc(), _canonical(hw), run_id))
        conn.execute(
            "UPDATE capture SET state='analyzed' WHERE state='imported' AND media_id IN ("
            "SELECT f.media_id FROM frame f GROUP BY f.media_id HAVING min(EXISTS("
            "SELECT 1 FROM frame_analysis a WHERE a.frame_id=f.id AND a.stage='detect' "
            "AND a.state='done'))=1)")
        result.detections = {r[0]: r[1] for r in conn.execute(
            "SELECT category, count(*) FROM detection WHERE model_run_id=? GROUP BY category",
            (run_id,))}
        audit(conn, actor, "model_run_finished", "model_run", run_id,
              after={"frames": len(todo), "detect_errors": result.detect_errors,
                     "classify_errors": result.classify_errors,
                     "detections": result.detections,
                     **({"frames_reused": result.frames_reused,
                         "detector_frames": result.detector_frames} if rule else {})})
    return result


def _device_of(det: Detector, cls: Classifier) -> str:
    devices = {str(getattr(m, "device", "cpu")) for m in (det, cls)}
    return devices.pop() if len(devices) == 1 else "+".join(sorted(devices))


def _frame_path(project: Project, frame_id: int) -> str:
    row = project.conn.execute(
        "SELECT f.frame_relpath, m.stored_relpath FROM frame f JOIN media m ON m.id=f.media_id "
        "WHERE f.id=?", (frame_id,)).fetchone()
    return str(project.root / (row["frame_relpath"] or row["stored_relpath"]))


def _frame_label(project: Project, frame_id: int) -> str:
    row = project.conn.execute(
        "SELECT c.original_relpath FROM frame f JOIN capture c ON c.media_id=f.media_id "
        "WHERE f.id=? ORDER BY c.id LIMIT 1", (frame_id,)).fetchone()
    return row[0] if row else f"frame {frame_id}"


def _record_stage(conn: sqlite3.Connection, frame_id: int, run_id: int, stage: str,
                  error: str | None) -> None:
    conn.execute(
        "INSERT INTO frame_analysis(frame_id, model_run_id, stage, state, error, at) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(frame_id, model_run_id, stage) DO UPDATE SET "
        "state=excluded.state, error=excluded.error, at=excluded.at",
        (frame_id, run_id, stage, "error" if error else "done", error, now_utc()))


def _check_detect(paths: Sequence[str], results: list[DetectResult]) -> None:
    if len(results) != len(paths):
        raise AnalyzeError(f"detector broke the contract: {len(paths)} inputs, "
                           f"{len(results)} results")
    for p, r in zip(paths, results, strict=True):
        if r.path != p:
            raise AnalyzeError(f"detector broke the contract: result for {r.path!r} where "
                               f"{p!r} was expected (order and paths must match)")
        for d in r.detections:
            if d.category not in CATEGORIES or not 0.0 <= d.conf <= 1.0 or \
                    not box_is_valid(d.x, d.y, d.w, d.h):
                raise AnalyzeError(f"detector broke the contract: malformed detection {d}")


def _restrict_floor(cfg: Config) -> float:
    # Privacy by default (M8): a person/vehicle detection at or above the protection
    # threshold restricts the capture. Stock detectors return every proposal above a 0.01
    # floor, so restricting on raw proposals would restrict essentially every frame.
    floor = cfg.protection_conf if cfg.protection_conf is not None else cfg.classify_min_conf
    assert floor is not None  # analyze() refuses to run without classify_min_conf
    return floor


def _detect_chunk(project: Project, det: Detector, run_id: int, frame_ids: Sequence[int],
                  result: AnalyzeResult) -> None:
    conn = project.conn
    paths = [_frame_path(project, fid) for fid in frame_ids]
    results = det.detect(paths)
    _check_detect(paths, results)
    result.detector_frames += len(frame_ids)
    floor = _restrict_floor(project.config)
    with transaction(conn):
        restricted_media: set[int] = set()
        for fid, r in zip(frame_ids, results, strict=True):
            if r.error:
                _record_stage(conn, fid, run_id, "detect", r.error)
                result.detect_errors += 1
                result.errors.append(("detect", _frame_label(project, fid), r.error))
                continue
            for d in r.detections:
                conn.execute("INSERT INTO detection(frame_id, model_run_id, category, conf, "
                             "bbox_json) VALUES (?, ?, ?, ?, ?)",
                             (fid, run_id, d.category, d.conf, json.dumps([d.x, d.y, d.w, d.h])))
                if d.category in ("person", "vehicle") and d.conf >= floor:
                    restricted_media.add(conn.execute(
                        "SELECT media_id FROM frame WHERE id=?", (fid,)).fetchone()[0])
            _record_stage(conn, fid, run_id, "detect", None)
            result.detect_done += 1
        for media_id in restricted_media:
            conn.execute("UPDATE capture SET restricted=1 WHERE media_id=?", (media_id,))


def _gate_frames(conn: sqlite3.Connection, frame_ids: Sequence[int]) -> list[GateFrame]:
    """Frame, camera and capture time for burst planning (stills: corrected else raw time).

    A still is given a camera only when all its (non-quarantined) captures share one known
    camera, and a time only when every one of those captures has one; otherwise it is a burst
    of its own, as events/grouping.py never merges across media without a camera."""
    ids = json.dumps(list(frame_ids))
    rows = conn.execute(
        "SELECT f.id, f.media_id, f.frame_index FROM frame f "
        "WHERE f.id IN (SELECT value FROM json_each(?)) ORDER BY f.id", (ids,)).fetchall()
    caps: dict[int, list[tuple[int | None, str | None]]] = {}
    for c in conn.execute(
            "SELECT c.media_id, c.camera_id, COALESCE(c.captured_corrected_utc, "
            "c.captured_utc) AS t FROM capture c WHERE c.state != 'quarantined' AND "
            "c.media_id IN (SELECT f.media_id FROM frame f WHERE f.id IN "
            "(SELECT value FROM json_each(?)))", (ids,)):
        caps.setdefault(c["media_id"], []).append((c["camera_id"], c["t"]))
    out = []
    for r in rows:
        camera: int | None = None
        when: str | None = None
        if r["frame_index"] is None:
            mine = caps.get(r["media_id"], [])
            cams = {cam for cam, _ in mine}
            if len(cams) == 1 and None not in cams:
                camera = next(iter(cams))
            times = [t for _, t in mine]
            if times and all(t is not None for t in times):
                when = min(t for t in times if t is not None)
        out.append(GateFrame(frame_id=r["id"], media_id=r["media_id"],
                             frame_index=r["frame_index"], camera_id=camera, time_utc=when))
    return out


def _plan_reuse(project: Project, run_id: int,
                todo: Sequence[int]) -> tuple[list[int], list[Reuse]]:
    """Split todo into frames for the detector and frames that reuse a burst frame.

    Frames this run already handled (on resume) take part in the plan without being redone:
    a frame the detector saw is a reference, a frame already reused is passed over. A source
    is always a frame of the same model run."""
    conn = project.conn
    cfg = project.config
    assert cfg.reuse_tile_z is not None and cfg.reuse_max_change is not None
    assert cfg.reuse_window_seconds is not None
    todo_set = set(todo)
    fixed: dict[int, str] = {}
    for r in conn.execute(
            "SELECT a.frame_id, EXISTS (SELECT 1 FROM frame_reuse x WHERE "
            "x.frame_id=a.frame_id AND x.model_run_id=a.model_run_id) AS reused "
            "FROM frame_analysis a WHERE a.model_run_id=? AND a.stage='detect'", (run_id,)):
        if r["frame_id"] not in todo_set:
            fixed[r["frame_id"]] = "skip" if r["reused"] else "ref"
    frames = _gate_frames(conn, sorted(todo_set | set(fixed)))
    detect: list[int] = []
    reuse: list[Reuse] = []

    def fingerprint(fid: int) -> Fingerprint | None:
        return load_fingerprint(_frame_path(project, fid))

    for burst in group_bursts(frames, float(cfg.reuse_window_seconds)):
        if not any(fid in todo_set for fid in burst):
            continue
        d, r = plan_burst(burst, fingerprint, z=cfg.reuse_tile_z,
                          max_change=cfg.reuse_max_change, fixed=fixed)
        detect.extend(d)
        reuse.extend(r)
    return sorted(detect), sorted(reuse, key=lambda x: x.frame_id)


def _apply_reuse(project: Project, det: Detector, run_id: int, reuse: Sequence[Reuse],
                 rule: str, batch_size: int, result: AnalyzeResult) -> None:
    """Copy each source frame's detections to its reused frame, or detect the frame normally
    when the source has no finished detect pass in this run (it errored or is missing)."""
    conn = project.conn
    sources = json.dumps(sorted({r.source_frame_id for r in reuse}))
    ok = {row[0] for row in conn.execute(
        "SELECT frame_id FROM frame_analysis WHERE model_run_id=? AND stage='detect' AND "
        "state='done' AND frame_id IN (SELECT value FROM json_each(?))", (run_id, sources))}
    fallback = [r.frame_id for r in reuse if r.source_frame_id not in ok]
    for chunk in _chunks(fallback, batch_size):
        _detect_chunk(project, det, run_id, chunk, result)
    floor = _restrict_floor(project.config)
    copies = [r for r in reuse if r.source_frame_id in ok]
    for part in _chunks(copies, batch_size):
        with transaction(conn):
            restricted_media: set[int] = set()
            for r in part:
                for d in conn.execute(
                        "SELECT id, category, conf, bbox_json FROM detection WHERE frame_id=? "
                        "AND model_run_id=? ORDER BY id", (r.source_frame_id, run_id)).fetchall():
                    new_id = conn.execute(
                        "INSERT INTO detection(frame_id, model_run_id, category, conf, "
                        "bbox_json) VALUES (?, ?, ?, ?, ?)",
                        (r.frame_id, run_id, d["category"], d["conf"], d["bbox_json"])).lastrowid
                    conn.execute("INSERT INTO detection_copy(detection_id, source_detection_id) "
                                 "VALUES (?, ?)", (new_id, d["id"]))
                    if d["category"] in ("person", "vehicle") and d["conf"] >= floor:
                        restricted_media.add(conn.execute(
                            "SELECT media_id FROM frame WHERE id=?", (r.frame_id,)).fetchone()[0])
                conn.execute(
                    "INSERT INTO frame_reuse(frame_id, model_run_id, source_frame_id, "
                    "change_score, rule, at) VALUES (?, ?, ?, ?, ?, ?)",
                    (r.frame_id, run_id, r.source_frame_id, r.change_score, rule, now_utc()))
                _record_stage(conn, r.frame_id, run_id, "detect", None)
                result.detect_done += 1
                result.frames_reused += 1
            for media_id in restricted_media:
                conn.execute("UPDATE capture SET restricted=1 WHERE media_id=?", (media_id,))


def _check_classify(items: Sequence[ClassInput], results: list[ClassifyResult]) -> None:
    if len(results) != len(items):
        raise AnalyzeError(f"classifier broke the contract: {len(items)} inputs, "
                           f"{len(results)} results")
    for item, r in zip(items, results, strict=True):
        if r.path != item.path or r.box != item.box:
            raise AnalyzeError("classifier broke the contract: results out of order")
        scores = [c.score for c in r.top_k]
        if scores != sorted(scores, reverse=True) or any(not 0.0 <= s <= 1.0 for s in scores):
            raise AnalyzeError("classifier broke the contract: top_k must be sorted scores "
                               "in [0, 1]")


def classify_boxes(cls: Classifier, work: Sequence[tuple[int, int, ClassInput]], *,
                   classify_input: str, country: str, admin1: str | None,
                   ) -> list[tuple[int, int, ClassifyResult]]:
    """Classify the picked boxes of some frames and give each (frame, box) its result.

    work holds (frame key, box key, ClassInput) in frame order. country/admin1 reach the
    classifier, which applies SpeciesNet's geofence to its top-5 (D-180); a classifier that
    cannot filter ignores them. In "frame" mode each frame with boxes is classified once, as
    the whole frame, and every picked box of that frame gets the frame's result (boxes stay the
    detector's). `vanam eval` calls this too, so an evaluation uses the app's own path."""
    if classify_input == "frame":
        frame_items: dict[int, ClassInput] = {}
        for fid, _, item in work:
            frame_items.setdefault(fid, ClassInput(item.path, None))
        items = list(frame_items.values())
    else:
        items = [w[2] for w in work]
    results = cls.classify(items, country=country, admin1=admin1) if items else []
    _check_classify(items, results)
    if classify_input == "frame":
        by_frame = dict(zip(frame_items, results, strict=True))
        return [(fid, det_id, by_frame[fid]) for fid, det_id, _ in work]
    return [(fid, det_id, r) for (fid, det_id, _), r in zip(work, results, strict=True)]


def _classify_pass(project: Project, cls: Classifier, run_id: int, cls_info: ComponentInfo,
                   batch_size: int, result: AnalyzeResult) -> None:
    conn = project.conn
    cfg = project.config
    assert cfg.classify_min_conf is not None
    frames = [r[0] for r in conn.execute(
        "SELECT a.frame_id FROM frame_analysis a WHERE a.model_run_id=? AND a.stage='detect' "
        "AND a.state='done' AND NOT EXISTS (SELECT 1 FROM frame_analysis b WHERE "
        "b.frame_id=a.frame_id AND b.model_run_id=a.model_run_id AND b.stage='classify' "
        "AND b.state='done') AND NOT EXISTS (SELECT 1 FROM frame_reuse r WHERE "
        "r.frame_id=a.frame_id AND r.model_run_id=a.model_run_id) "
        "ORDER BY a.frame_id", (run_id,))]
    label_set = cls_info.label_set_id or ""
    # Optional caps: model.max_crops_per_frame keeps the highest-scoring animal boxes of each
    # frame; model.max_crops_per_burst then keeps the best boxes of each burst. Boxes left out
    # keep their detections but get no classification. A burst is classified and recorded in
    # one chunk, so a crash never leaves half a burst done.
    cap = cfg.max_crops_per_frame
    units = _classify_units(project, frames)
    for chunk_units in _pack_units(units, batch_size):
        chunk = [fid for unit in chunk_units for fid in unit]
        work: list[tuple[int, int, ClassInput]] = []      # (frame_id, detection_id, input)
        for unit in chunk_units:
            picked: list[tuple[float, int, int, ClassInput]] = []
            for fid in unit:
                path = _frame_path(project, fid)
                for d in conn.execute(
                        "SELECT d.id, d.conf, d.bbox_json FROM detection d WHERE d.frame_id=? "
                        "AND d.model_run_id=? AND d.category='animal' AND d.conf>=? AND NOT "
                        "EXISTS (SELECT 1 FROM classification c WHERE c.detection_id=d.id) AND "
                        "NOT EXISTS (SELECT 1 FROM detection_copy dc WHERE dc.detection_id=d.id) "
                        + ("ORDER BY d.conf DESC, d.id LIMIT ?" if cap else "ORDER BY d.id"),
                        (fid, run_id, cfg.classify_min_conf, *((cap,) if cap else ()))):
                    box = tuple(json.loads(d["bbox_json"]))
                    assert len(box) == 4
                    picked.append((d["conf"], d["id"], fid,
                                   ClassInput(path, (box[0], box[1], box[2], box[3]))))
            if cfg.max_crops_per_burst is not None:
                picked = sorted(picked, key=lambda p: (-p[0], p[1]))[:cfg.max_crops_per_burst]
                picked.sort(key=lambda p: (p[2], p[1]))
            work.extend((fid, det_id, item) for _, det_id, fid, item in picked)
        rows = classify_boxes(cls, work, classify_input=cfg.classify_input,
                              country=cfg.country, admin1=cfg.admin1)
        frame_errors: dict[int, list[str]] = {}
        with transaction(conn):
            for fid, det_id, r in rows:
                if r.error:
                    frame_errors.setdefault(fid, []).append(f"detection {det_id}: {r.error}")
                    continue
                for rank, c in enumerate(r.top_k, start=1):
                    conn.execute("INSERT INTO classification(detection_id, rank, label, score, "
                                 "label_set_id) VALUES (?, ?, ?, ?, ?)",
                                 (det_id, rank, c.label, c.score, label_set))
            for fid in chunk:
                err = "; ".join(frame_errors[fid]) if fid in frame_errors else None
                _record_stage(conn, fid, run_id, "classify", err)
                if err:
                    result.classify_errors += 1
                    result.errors.append(("classify", _frame_label(project, fid), err))
                else:
                    result.classify_done += 1


def _classify_units(project: Project, frames: Sequence[int]) -> list[list[int]]:
    """Frames grouped for the classify pass: one frame each, or whole bursts when
    model.max_crops_per_burst is set (same burst rule as the reuse gate, own window)."""
    cfg = project.config
    if cfg.max_crops_per_burst is None:
        return [[fid] for fid in frames]
    assert cfg.crop_burst_window_seconds is not None
    bursts = group_bursts(_gate_frames(project.conn, frames), cfg.crop_burst_window_seconds)
    return sorted(bursts, key=min)


def _pack_units(units: Sequence[list[int]], size: int) -> Iterator[list[list[int]]]:
    """Whole units, packed until a chunk holds at least `size` frames (a big burst may make a
    chunk larger than `size`; it is never split)."""
    chunk: list[list[int]] = []
    count = 0
    for unit in units:
        chunk.append(unit)
        count += len(unit)
        if count >= size:
            yield chunk
            chunk, count = [], 0
    if chunk:
        yield chunk


def _copy_classifications(project: Project, run_id: int, batch_size: int,
                          result: AnalyzeResult) -> None:
    """Give each reused frame its source frame's classifications (never the classifier).

    Runs after the normal pass, for reused frames without a finished classify stage: if the
    source frame's classify stage is done, each copied detection gets its source detection's
    classification rows; if it errored, the reused frame records the error. Copies that are
    already there are not repeated, so a crash mid-way is completed by running analyze again.
    """
    conn = project.conn
    pending = conn.execute(
        "SELECT r.frame_id, r.source_frame_id FROM frame_reuse r WHERE r.model_run_id=? AND "
        "NOT EXISTS (SELECT 1 FROM frame_analysis b WHERE b.frame_id=r.frame_id AND "
        "b.model_run_id=r.model_run_id AND b.stage='classify' AND b.state='done') "
        "ORDER BY r.frame_id", (run_id,)).fetchall()
    for part in _chunks(pending, batch_size):
        with transaction(conn):
            for row in part:
                fid, src = row["frame_id"], row["source_frame_id"]
                stage = conn.execute(
                    "SELECT state, error FROM frame_analysis WHERE frame_id=? AND "
                    "model_run_id=? AND stage='classify'", (src, run_id)).fetchone()
                if stage is None:
                    continue    # source not classified yet; the next analyze completes it
                if stage["state"] == "done":
                    conn.execute(
                        "INSERT INTO classification(detection_id, rank, label, score, "
                        "label_set_id) SELECT dc.detection_id, c.rank, c.label, c.score, "
                        "c.label_set_id FROM detection_copy dc JOIN detection d ON "
                        "d.id=dc.detection_id JOIN classification c ON "
                        "c.detection_id=dc.source_detection_id WHERE d.frame_id=? AND "
                        "d.model_run_id=? AND NOT EXISTS (SELECT 1 FROM classification x "
                        "WHERE x.detection_id=dc.detection_id) ORDER BY dc.detection_id, c.rank",
                        (fid, run_id))
                    _record_stage(conn, fid, run_id, "classify", None)
                    result.classify_done += 1
                else:
                    err = f"source frame {src}: {stage['error']}"
                    _record_stage(conn, fid, run_id, "classify", err)
                    result.classify_errors += 1
                    result.errors.append(("classify", _frame_label(project, fid), err))

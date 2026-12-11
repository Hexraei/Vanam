"""`vanam analyze` (docs/CONTEXT.md section 10 step 4).

Runs the Detector over every frame not yet analysed under the same configuration, then the
Classifier over each animal detection at or above `classify_min_conf`. Results are stored per
frame, so they are shared by every capture of the same content. Per-file failures are recorded
and counted, never fatal. An interrupted run is resumed by running the command again.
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

from vanam.db.repo import audit, transaction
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
    classify_done: int = 0
    classify_errors: int = 0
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
            retry_errors: bool = False) -> AnalyzeResult:
    cfg = project.config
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
                               retry_errors)
    finally:
        lock.release()


def _analyze_locked(project: Project, det: Detector, cls: Classifier, det_info: ComponentInfo,
                    cls_info: ComponentInfo, actor: str, batch_size: int,
                    retry_errors: bool) -> AnalyzeResult:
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
    if cfg.max_crops_per_frame is not None:
        # Only when set, so existing projects keep their params and are not re-analysed.
        params["max_crops_per_frame"] = cfg.max_crops_per_frame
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
                           detector=det_info, classifier=cls_info)
    if not todo and unfinished is None:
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
                 _canonical({**_hardware(_device_of(det, cls)), "sessions": []}),
                 int(mock))).lastrowid
            assert new_id is not None
            run_id = new_id
            audit(conn, actor, "model_run_started", "model_run", run_id,
                  after={"adapter": adapter, "is_mock": mock, "detector": det_info.name,
                         "classifier": cls_info.name, "params": params})
    result.run_id = run_id

    t0 = time.perf_counter()
    for chunk in _chunks(todo, batch_size):
        _detect_chunk(project, det, run_id, chunk, result)
    t1 = time.perf_counter()
    _classify_pass(project, cls, run_id, cls_info, batch_size, result)
    t2 = time.perf_counter()

    with transaction(conn):
        hw = json.loads(conn.execute("SELECT hardware_json FROM model_run WHERE id=?",
                                     (run_id,)).fetchone()[0] or "{}")
        hw.setdefault("sessions", []).append(
            {"at": now_utc(), "frames": len(todo), "device": _device_of(det, cls),
             "detect_seconds": round(t1 - t0, 3),
             "classify_seconds": round(t2 - t1, 3)})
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
                     "detections": result.detections})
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


def _detect_chunk(project: Project, det: Detector, run_id: int, frame_ids: Sequence[int],
                  result: AnalyzeResult) -> None:
    conn = project.conn
    paths = [_frame_path(project, fid) for fid in frame_ids]
    results = det.detect(paths)
    _check_detect(paths, results)
    cfg = project.config
    # Privacy by default (M8): a person/vehicle detection at or above the protection
    # threshold restricts the capture. Stock detectors return every proposal above a 0.01
    # floor, so restricting on raw proposals would restrict essentially every frame.
    floor = cfg.protection_conf if cfg.protection_conf is not None else cfg.classify_min_conf
    assert floor is not None  # analyze() refuses to run without classify_min_conf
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


def _classify_pass(project: Project, cls: Classifier, run_id: int, cls_info: ComponentInfo,
                   batch_size: int, result: AnalyzeResult) -> None:
    conn = project.conn
    cfg = project.config
    assert cfg.classify_min_conf is not None
    frames = [r[0] for r in conn.execute(
        "SELECT a.frame_id FROM frame_analysis a WHERE a.model_run_id=? AND a.stage='detect' "
        "AND a.state='done' AND NOT EXISTS (SELECT 1 FROM frame_analysis b WHERE "
        "b.frame_id=a.frame_id AND b.model_run_id=a.model_run_id AND b.stage='classify' "
        "AND b.state='done') ORDER BY a.frame_id", (run_id,))]
    label_set = cls_info.label_set_id or ""
    # Optional cap (model.max_crops_per_frame): only the highest-scoring animal boxes of a
    # frame are classified; the rest keep their detections but get no classification.
    cap = cfg.max_crops_per_frame
    for chunk in _chunks(frames, batch_size):
        work: list[tuple[int, int, ClassInput]] = []      # (frame_id, detection_id, input)
        for fid in chunk:
            path = _frame_path(project, fid)
            for d in conn.execute(
                    "SELECT d.id, d.bbox_json FROM detection d WHERE d.frame_id=? AND "
                    "d.model_run_id=? AND d.category='animal' AND d.conf>=? AND NOT EXISTS "
                    "(SELECT 1 FROM classification c WHERE c.detection_id=d.id) "
                    + ("ORDER BY d.conf DESC, d.id LIMIT ?" if cap else "ORDER BY d.id"),
                    (fid, run_id, cfg.classify_min_conf, *((cap,) if cap else ()))):
                box = tuple(json.loads(d["bbox_json"]))
                assert len(box) == 4
                work.append((fid, d["id"], ClassInput(path, (box[0], box[1], box[2], box[3]))))
        items = [w[2] for w in work]
        results = cls.classify(items, country=cfg.country, admin1=cfg.admin1) if items else []
        _check_classify(items, results)
        frame_errors: dict[int, list[str]] = {}
        with transaction(conn):
            for (fid, det_id, _), r in zip(work, results, strict=True):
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


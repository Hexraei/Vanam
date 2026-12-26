"""Trusted prediction generation for registered classifier candidates (7A.6).

A prediction_set is produced ONLY by this module: it loads the registered package through
the allowlisted loader (models/package.py; arbitrary package Python never runs), runs it on
the current frozen event set computed by model_control._frozen, and records the run,
weights hash, truth snapshot hash, generator and schema versions in an append-only table.
User-authored JSON prediction files can be compared, but activation requires an evaluation
built from prediction_set rows generated here (model_control.activate enforces it).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from vanam.db.repo import audit, transaction
from vanam.models.registry import ModelUnavailable
from vanam.project import Project
from vanam.timeutil import now_utc

GENERATOR_VERSION = "vanam-predict-1"
SCHEMA_VERSION = 1


class PredictError(Exception):
    pass


def _package_path(p: Project, candidate_id: int) -> Path:
    row = p.conn.execute("SELECT value FROM app_setting WHERE key=?",
                         (f"candidate_path:{candidate_id}",)).fetchone()
    if row is None:
        raise PredictError("candidate has no verified package path; register it first")
    return Path(row[0])


def _frozen_frames(p: Project, event_ids: list[int]) -> dict[int, list[tuple[str, Any]]]:
    """(image path, box) per event from the newest completed detect run covering each frame.

    Boxes come from the active analysis detections (category animal); frames without animal
    detections contribute a whole-image item so an event is never dropped from generation."""
    items: dict[int, list[tuple[str, Any]]] = {}
    for eid in event_ids:
        rows = p.conn.execute(
            "SELECT f.id, COALESCE(f.frame_relpath, m.stored_relpath) AS rel FROM event_capture "
            "ec JOIN capture c ON c.id=ec.capture_id JOIN media m ON m.id=c.media_id "
            "LEFT JOIN frame f ON f.media_id=m.id WHERE ec.event_id=? ORDER BY f.id IS NULL, "
            "f.id", (eid,)).fetchall()
        out: list[tuple[str, Any]] = []
        for r in rows:
            path = str(p.root / r["rel"])
            box = None
            if r["id"] is not None:
                det = p.conn.execute(
                    "SELECT d.bbox_json FROM detection d WHERE d.frame_id=? AND "
                    "d.category='animal' AND d.model_run_id=(SELECT max(model_run_id) FROM "
                    "frame_analysis WHERE frame_id=? AND stage='detect' AND state='done') "
                    "ORDER BY d.conf DESC LIMIT 1", (r["id"], r["id"])).fetchone()
                if det is not None:
                    try:
                        box = tuple(json.loads(det["bbox_json"]))
                    except (ValueError, TypeError):
                        box = None
            out.append((path, box))
        items[eid] = out
    return items


def generate_predictions(p: Project, candidate_id: int, *, user_id: int,
                         batch_size: int = 8) -> int:
    from vanam.model_control import _frozen
    from vanam.models.api import ClassInput
    from vanam.models.package import load_package

    model = p.conn.execute("SELECT * FROM candidate_model WHERE id=?",
                           (candidate_id,)).fetchone()
    if model is None:
        raise PredictError("candidate not found")
    if model["role"] != "classifier":
        raise PredictError("prediction generation currently supports classifier candidates; "
                           "detector events need box ground truth generation rules first")
    try:
        classifier = load_package(_package_path(p, candidate_id), "classifier")
    except ModelUnavailable as e:
        raise PredictError(str(e)) from e
    info = classifier.info()
    if sorted(info.weights_sha256) != sorted([model["weights_sha256"]]):
        raise PredictError("registered weights hash does not match the loaded package")
    truth = _frozen(p)
    if not truth:
        raise PredictError("no labelled frozen test events to predict")
    snapshot = {str(eid): {"labels": sorted(v[0]), "camera": v[1], "action_id": v[2]}
                for eid, v in truth.items()}
    truth_sha = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    frames = _frozen_frames(p, sorted(truth))
    predictions: dict[int, list[str]] = {}
    errors: dict[int, str] = {}
    for eid, items in frames.items():
        labels: set[str] = set()
        for path, box in items:
            [res] = classifier.classify([ClassInput(path=path, box=box)])
            if res.error:
                errors.setdefault(eid, res.error)
                continue
            if res.top_k:
                labels.add(res.top_k[0].label)
        predictions[eid] = sorted(labels)
    if errors and len(errors) == len(frames):
        raise PredictError(f"every event failed inference: {next(iter(errors.values()))}")
    payload = {"schema_version": SCHEMA_VERSION, "candidate_id": candidate_id,
               "component": {"name": info.name, "version": info.version,
                             "label_set_id": info.label_set_id},
               "truth_snapshot_sha256": truth_sha,
               "predictions": {str(k): v for k, v in sorted(predictions.items())}}
    pred_sha = hashlib.sha256(
        json.dumps(payload["predictions"], sort_keys=True).encode()).hexdigest()
    with transaction(p.conn):
        cur = p.conn.execute(
            "INSERT INTO model_run(started_at, finished_at, adapter, detector_json, "
            "classifier_json, params_json, hardware_json, is_mock) "
            "VALUES (?, ?, 'package', '{}', ?, ?, ?, 0)",
            (now_utc(), now_utc(), json.dumps({
                "role": "classifier", "name": info.name, "version": info.version,
                "label_set_id": info.label_set_id,
                "weights_sha256": info.weights_sha256, "license": info.license,
                "use_restriction": info.use_restriction,
                "source_url": info.source_url}, sort_keys=True),
             json.dumps({"purpose": "candidate frozen predictions",
                         "candidate_id": candidate_id, "batch_size": batch_size},
                        sort_keys=True),
             json.dumps({"note": "candidate inference run; frozen events only"})))
        run_id = cur.lastrowid
        cur = p.conn.execute(
            "INSERT INTO prediction_set(candidate_id, role, generated_at, generated_by, "
            "generator_version, schema_version, weights_sha256, truth_snapshot_sha256, "
            "predictions_json, predictions_sha256, model_run_id) "
            "VALUES (?, 'classifier', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (candidate_id, now_utc(), user_id, GENERATOR_VERSION, SCHEMA_VERSION,
             model["weights_sha256"], truth_sha, json.dumps(payload, sort_keys=True),
             pred_sha, run_id))
        assert cur.lastrowid is not None
        audit(p.conn, f"user:{user_id}", "predictions_generated", "prediction_set",
              cur.lastrowid, after={"candidate_id": candidate_id, "events": len(predictions),
                                    "errors": errors, "truth_sha256": truth_sha})
        return cur.lastrowid


def load_prediction_set(p: Project, prediction_set_id: int) \
        -> tuple[sqlite3.Row, dict[int, list[str]]]:
    row = p.conn.execute("SELECT * FROM prediction_set WHERE id=?",
                         (prediction_set_id,)).fetchone()
    if row is None:
        raise PredictError(f"prediction_set {prediction_set_id} not found")
    payload = json.loads(row["predictions_json"])
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise PredictError("prediction_set schema version unsupported; regenerate it")
    if hashlib.sha256(json.dumps(payload["predictions"], sort_keys=True).encode()
                      ).hexdigest() != row["predictions_sha256"]:
        raise PredictError("prediction_set payload hash mismatch (append-only table corrupted)")
    return row, {int(k): [str(x) for x in v] for k, v in payload["predictions"].items()}

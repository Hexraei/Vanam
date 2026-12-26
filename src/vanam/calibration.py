"""Detector archive threshold calibration on explicitly human-labelled frames only.

The Wilson bound is conditional on the would-be archived portion of this calibration
sample. It is not an overall missed-animal guarantee or an independent validation.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from vanam.archive.audit_sample import wilson_interval
from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc


class CalibrationError(Exception):
    pass


def calibrate(p: Project, labels: list[dict[str, Any]], *, run_id: int,
              miss_upper_limit: float, approved_by: int, out: Path) -> Path:
    if not math.isfinite(miss_upper_limit) or not 0 < miss_upper_limit < 1:
        raise CalibrationError("miss_upper_limit must be explicit and between 0 and 1")
    if out.exists():
        raise CalibrationError("output exists; calibration records are immutable")
    run = p.conn.execute("SELECT * FROM model_run WHERE id=?", (run_id,)).fetchone()
    if run is None or not run["finished_at"]:
        raise CalibrationError("a finished model run is required")
    if run["is_mock"]:
        raise CalibrationError("mock runs cannot calibrate archive policy")
    info = json.loads(run["detector_json"])
    if not info.get("name") or not info.get("version"):
        raise CalibrationError("detector name and version are required")
    if not labels:
        raise CalibrationError("a human-labelled frame sample is required")
    scores: list[tuple[int, float, bool]] = []
    seen: set[int] = set()
    for label in labels:
        fid = label.get("frame_id")
        if not isinstance(fid, int) or isinstance(fid, bool) or fid in seen:
            raise CalibrationError("frame ids must be unique integers")
        seen.add(fid)
        if not isinstance(label.get("has_animal"), bool):
            raise CalibrationError("has_animal must be a human-supplied boolean for each frame")
        splits = p.conn.execute(
            "SELECT sa.split FROM frame f JOIN capture c ON c.media_id=f.media_id "
            "JOIN event_capture ec ON ec.capture_id=c.id JOIN event e ON e.id=ec.event_id "
            "JOIN grouping_run g ON g.id=e.grouping_run_id "
            "LEFT JOIN split_group_member gm ON gm.event_id=e.id "
            "LEFT JOIN split_assignment sa ON sa.group_key=gm.group_key "
            "WHERE f.id=? AND g.status='active'", (fid,)).fetchall()
        if not splits or any(r["split"] != "calibration" for r in splits):
            raise CalibrationError(f"frame {fid} is not exclusively in the calibration split")
        done = p.conn.execute(
            "SELECT 1 FROM frame_analysis WHERE frame_id=? AND model_run_id=? "
            "AND stage='detect' AND state='done'", (fid, run_id)).fetchone()
        if not done:
            raise CalibrationError(f"frame {fid} has no completed detection in this run")
        score = p.conn.execute(
            "SELECT COALESCE(max(conf),0) FROM detection WHERE frame_id=? AND model_run_id=?",
            (fid, run_id)).fetchone()[0]
        scores.append((fid, float(score), label["has_animal"]))
    user = p.conn.execute("SELECT name,role FROM app_user WHERE id=?", (approved_by,)).fetchone()
    if user is None or user["role"] not in ("range_officer", "admin"):
        raise CalibrationError("a range officer or admin must approve calibration")
    # The threshold is selected only here, never on frozen-test outcomes.
    choices = []
    for threshold in sorted({s[1] for s in scores}):
        archived = [r for r in scores if r[1] <= threshold]
        misses = sum(r[2] for r in archived)
        ci = wilson_interval(misses, len(archived))
        if ci[1] <= miss_upper_limit:
            choices.append((threshold, len(archived), misses, ci))
    if not choices:
        raise CalibrationError("no threshold meets the explicit Wilson upper-bound limit; "
                               "collect more labels or review the operating target")
    threshold, size, misses, ci = choices[-1]
    reliability = []
    for index in range(10):
        rows = [r for r in scores if min(int(r[1] * 10), 9) == index]
        if rows:
            positives = sum(r[2] for r in rows)
            reliability.append({"score_bin": [index / 10, (index + 1) / 10],
                                "n": len(rows), "animal_fraction": positives / len(rows),
                                "ci95": wilson_interval(positives, len(rows))})
    now = now_utc()
    sample_sha = hashlib.sha256(json.dumps(labels, sort_keys=True).encode()).hexdigest()
    data = {"calibration_id": "cal-" + sample_sha[:12] + "-" + str(run_id),
            "empty_max_conf": threshold, "model_name": info["name"],
            "model_version": info["version"], "detector_metadata": info,
            "approved_by": user["name"], "approved_at": now, "split": "calibration",
            "sample": {"size": size, "misses": misses}, "miss_ci95": ci,
            "source_frame_ids": sorted(seen), "source_labels_sha256": sample_sha,
            "source_labels": labels, "model_run_id": run_id,
            "miss_upper_limit": miss_upper_limit, "reliability_table": reliability,
            "scope": "Would-be archived calibration frames only; selected on this sample, "
                     "not independent validation, not overall animal miss rate. "
                     "Real division validation and audit remain required."}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, sort_keys=True, indent=2)
        stream.write("\n")
    with transaction(p.conn):
        audit(p.conn, f"user:{user['name']}", "calibration_approved", "model_run", run_id,
              after={"path": str(out), "sample_sha256": sample_sha,
                     "threshold": threshold, "ci95": ci})
    return out

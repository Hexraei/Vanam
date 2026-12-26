"""Model checks routes: what is recorded about the models, and the admin's switch (D-110, D-111).

GET is read-only and never computes a result: it reports what the CLI already recorded, with the
size, date and interval of each measurement. Only an admin may change the model in use, one
explicit request at a time; the gates themselves stay in vanam.model_control. No path,
prediction or event id leaves the server.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from vanam.archive.policy import ArchiveError, load_calibration
from vanam.model_control import ControlError, activate, rollback
from vanam.models import package
from vanam.models.registry import ModelUnavailable, _stock_paths
from vanam.predictions import PredictError
from vanam.project import Project
from vanam.web.api.deps import require_csrf, require_user, web_of

router = APIRouter()

VIEW_ROLES = ("range_officer", "admin")
MAX_BENCHMARKS = 3


def require_viewer(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    if user["role"] not in VIEW_ROLES:
        raise HTTPException(status_code=403, detail="your role cannot open model checks")
    return user


def require_admin_csrf(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="only an admin can change the model in use")
    return user


def _local(p: Project, stamp: Any) -> str | None:
    """A stored UTC time in the project's time zone; None when it is not a time."""
    try:
        at = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    return at.astimezone(ZoneInfo(p.config.timezone)).isoformat(timespec="seconds")


def _names(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["package_name"], "version": row["package_version"]}


def _candidate(p: Project, candidate_id: int | None) -> sqlite3.Row | None:
    return p.conn.execute("SELECT * FROM candidate_model WHERE id=?", (candidate_id,)).fetchone()


def _activation(p: Project, role: str) -> sqlite3.Row | None:
    return p.conn.execute(
        "SELECT ma.*, u.name AS by_name FROM model_activation ma LEFT JOIN app_user u "
        "ON u.id=ma.activated_by WHERE ma.role=? ORDER BY ma.id DESC LIMIT 1", (role,)).fetchone()


def _has_package(p: Project, candidate_id: int) -> bool:
    return p.conn.execute("SELECT 1 FROM app_setting WHERE key=?",
                          (f"candidate_path:{candidate_id}",)).fetchone() is not None


# --- models in use -----------------------------------------------------------------------

def _last_runs(p: Project) -> dict[str, dict]:
    """Per role, the component of the newest finished analysis. A candidate's test predictions
    are also stored as a model_run, but they analysed nothing for the project."""
    found: dict[str, dict] = {}
    for run in p.conn.execute("SELECT * FROM model_run WHERE finished_at IS NOT NULL "
                              "ORDER BY id DESC"):
        if json.loads(run["params_json"]).get("purpose") == "candidate frozen predictions":
            continue
        for role in ("detector", "classifier"):
            info = json.loads(run[f"{role}_json"] or "{}")
            if role not in found and info.get("name"):
                found[role] = {"name": info["name"], "version": info.get("version"),
                               "is_mock": bool(run["is_mock"]),
                               "at": _local(p, run["finished_at"])}
        if len(found) == 2:
            break
    return found


def _in_use(p: Project) -> list[dict]:
    runs = _last_runs(p)
    weights = dict(zip(("detector", "classifier"), _stock_paths(p), strict=True))
    out = []
    for role in ("detector", "classifier"):
        item: dict[str, Any] = {"role": role, "candidate": None, "previous": None,
                                "activated_at": None, "activated_by": None,
                                "weights_configured": None, "last_run": runs.get(role)}
        active = _activation(p, role)
        if active is not None:
            current = _candidate(p, active["candidate_id"])
            previous = _candidate(p, active["previous_candidate_id"])
            item |= {"kind": "registered", "candidate": _names(current) if current else None,
                     "previous": _names(previous) if previous else None,
                     "activated_at": _local(p, active["activated_at"]),
                     "activated_by": active["by_name"]}
        else:
            spec = getattr(p.config, role)
            item["kind"] = (spec if spec in ("mock", "stock")
                            else "package" if spec.startswith("package:") else "unknown")
            if spec == "stock":
                item["weights_configured"] = weights[role] is not None
        out.append(item)
    return out


# --- recorded comparisons ---------------------------------------------------------------

def _result(metrics: dict) -> dict:
    n = metrics["n"]
    return {"events": n, "matched": round(metrics["exact_event_accuracy"] * n),
            "ci95": metrics["accuracy_ci95"], "labelled_events": metrics["animal_events"],
            "labelled_events_missed": metrics["missed_animal_events"]}


def _latest_evaluation(p: Project, candidate_id: int) -> sqlite3.Row | None:
    return p.conn.execute(
        "SELECT er.*, EXISTS(SELECT 1 FROM evaluation_invalidation inv WHERE "
        "inv.evaluation_id=er.id) AS withdrawn FROM evaluation_result er "
        "WHERE er.candidate_id=? ORDER BY er.id DESC LIMIT 1", (candidate_id,)).fetchone()


def _evaluation(p: Project, row: sqlite3.Row) -> dict:
    metrics = json.loads(row["metrics_json"])
    baseline = _candidate(p, row["compared_to_candidate_id"])
    targets = metrics["targets"]
    return {
        "id": row["id"], "at": _local(p, row["evaluated_at"]), "test_set": row["test_set"],
        "passed": bool(row["passed"]), "withdrawn": bool(row["withdrawn"]),
        "trusted": len(metrics.get("prediction_sets") or []) == 2,
        "baseline": _names(baseline) if baseline else None,
        "targets": {"min_match": targets["min_accuracy"], "max_drop": targets["max_regression"]},
        "baseline_result": _result(metrics["active"]),
        "candidate_result": _result(metrics["candidate"]),
        "per_label": [{"label": label, "found": c["tp"], "missed": c["fn"], "extra": c["fp"]}
                      for label, c in sorted(metrics["candidate"]["per_class"].items())],
    }


def _blockers(p: Project, model: sqlite3.Row, row: sqlite3.Row | None) -> list[str]:
    """Why this candidate cannot be activated now, from the records alone. Activation checks
    again and also compares labels, splits and weights with the comparison (model_control)."""
    active = _activation(p, model["role"])
    if active is not None and active["candidate_id"] == model["id"]:
        return ["active"]
    out = []
    if not model["licence_chain_ok"]:
        out.append("licence")
    if not _has_package(p, model["id"]):
        out.append("package")
    if row is None:
        return [*out, "no_comparison"]
    if row["withdrawn"]:
        out.append("comparison_withdrawn")
    if not row["passed"]:
        out.append("comparison_failed")
    if len(json.loads(row["metrics_json"]).get("prediction_sets") or []) != 2:
        out.append("comparison_untrusted")
    if active is not None and row["compared_to_candidate_id"] != active["candidate_id"]:
        out.append("baseline_changed")
    return out


def _candidates(p: Project) -> list[dict]:
    out = []
    for model in p.conn.execute("SELECT * FROM candidate_model ORDER BY id DESC").fetchall():
        row = _latest_evaluation(p, model["id"])
        blockers = _blockers(p, model, row)
        out.append({**_names(model), "role": model["role"], "active": blockers == ["active"],
                    "licence_reviewed": bool(model["licence_chain_ok"]),
                    "registered_at": _local(p, model["created_at"]),
                    "evaluation": _evaluation(p, row) if row is not None else None,
                    "blockers": blockers})
    return out


# --- calibration, benchmarks, settings ---------------------------------------------------

def _calibration(p: Project) -> dict:
    folder = p.root / "calibration"
    if not folder.is_dir() or not any(folder.rglob("*.json")):
        return {"state": "none"}
    try:
        cal = load_calibration(p)
        ci = json.loads(Path(cal.path).read_text(encoding="utf-8")).get("miss_ci95")
    except (ArchiveError, AttributeError, OSError, TypeError, ValueError):
        return {"state": "unreadable"}
    return {"state": "ok", "limit": cal.empty_max_conf, "model": cal.model_name,
            "version": cal.model_version, "approved_by": cal.approved_by,
            "approved_at": _local(p, cal.approved_at), "sample_size": cal.sample_size,
            "sample_misses": cal.sample_misses,
            "ci95": ci if isinstance(ci, list) and len(ci) == 2 else None}


def _benchmarks(p: Project) -> tuple[list[dict], int]:
    """The newest `vanam benchmark` records, and how many files could not be read."""
    records, unreadable = [], 0
    for path in (p.root / "benchmarks").glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            record = {k: data[k] for k in (
                "is_mock", "images", "crops", "load_seconds", "detect_seconds",
                "classify_seconds", "detect_errors", "classify_errors", "platform")}
            record |= {"at": _local(p, data["at"]),
                       "detector": data["detector"]["name"],
                       "classifier": data["classifier"]["name"]}
        except (KeyError, OSError, TypeError, ValueError):
            unreadable += 1
            continue
        records.append(record)
    records.sort(key=lambda r: r["at"] or "", reverse=True)
    return records[:MAX_BENCHMARKS], unreadable


def _settings(p: Project) -> dict:
    """As written in vanam.toml; None means not set, and is never filled in."""
    cfg = p.config
    return {"event_gap_seconds": cfg.event_gap_seconds,
            "split_buffer_hours": cfg.split_buffer_hours,
            "split_test_frozen": cfg.split_test_frozen,
            "split_calibration": cfg.split_calibration,
            "classify_min_conf": cfg.classify_min_conf,
            "archive_empty_max_conf": cfg.archive_empty_max_conf,
            "placeholders_accepted": cfg.placeholder_thresholds_accepted}


@router.get("/model-checks")
def overview(request: Request, user: sqlite3.Row = Depends(require_viewer)) -> dict:  # noqa: B008
    p = web_of(request).project
    benchmarks, unreadable = _benchmarks(p)
    test_events = p.conn.execute(
        "SELECT count(*) FROM event e JOIN grouping_run g ON g.id=e.grouping_run_id "
        "JOIN split_group_member m ON m.event_id=e.id "
        "JOIN split_assignment sa ON sa.group_key=m.group_key "
        "WHERE g.status='active' AND sa.split='test_frozen'").fetchone()[0]
    return {"in_use": _in_use(p), "test_events": test_events, "candidates": _candidates(p),
            "calibration": _calibration(p), "benchmarks": benchmarks,
            "benchmarks_unreadable": unreadable, "settings": _settings(p)}


# --- the admin's switch -----------------------------------------------------------------

def _conflict(code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=409)


class ActivateBody(BaseModel):
    evaluation_id: int  # the comparison the admin was looking at


@router.post("/model-checks/candidates/{candidate_id}/activate", response_model=None)
def activate_candidate(candidate_id: int, body: ActivateBody, request: Request,
                       user: sqlite3.Row = Depends(require_admin_csrf),  # noqa: B008
                       ) -> dict | JSONResponse:
    """Same steps as `vanam model activate`: load the package, then the gates of activate()."""
    p = web_of(request).project
    model = _candidate(p, candidate_id)
    if model is None:
        raise HTTPException(status_code=404, detail="no such candidate")
    row = _latest_evaluation(p, candidate_id)
    if row is not None and row["id"] != body.evaluation_id:
        return _conflict("changed", "a newer comparison exists; look at it first")
    blockers = _blockers(p, model, row)
    if blockers:
        return _conflict(blockers[0], "this candidate cannot be activated")
    path = p.conn.execute("SELECT value FROM app_setting WHERE key=?",
                          (f"candidate_path:{candidate_id}",)).fetchone()["value"]
    try:
        package.load_package(Path(path), model["role"])
    except ModelUnavailable:  # its text may name folders
        return _conflict("package_unusable", "the model package cannot be used")
    try:
        activate(p, candidate_id, user_id=user["id"], reason="activated in the web app")
    except (ControlError, PredictError) as exc:
        stale = "stale" in str(exc) or "frozen" in str(exc)
        return _conflict("comparison_stale" if stale else "refused", str(exc))
    return {"role": model["role"], "active_candidate_id": candidate_id}


class RollbackBody(BaseModel):
    role: Literal["detector", "classifier"]
    active_candidate_id: int  # the model the admin saw as active


@router.post("/model-checks/rollback", response_model=None)
def rollback_model(body: RollbackBody, request: Request,
                   user: sqlite3.Row = Depends(require_admin_csrf),  # noqa: B008
                   ) -> dict | JSONResponse:
    p = web_of(request).project
    active = _activation(p, body.role)
    if active is None or active["previous_candidate_id"] is None:
        return _conflict("nothing_to_restore", "no previous model to restore")
    if active["candidate_id"] != body.active_candidate_id:
        return _conflict("changed", "the model in use has changed")
    return {"role": body.role,
            "active_candidate_id": rollback(p, body.role, user_id=user["id"])}

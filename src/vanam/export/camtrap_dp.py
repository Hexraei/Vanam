"""Camtrap DP export (docs/CONTEXT.md section 10 'Camtrap DP export', M9).

Writes datapackage.json + deployments.csv + media.csv + observations.csv following
Camtrap DP 1.0.2 (tdwg/camtrap-dp tag 1.0.2; table schemas vendored under
src/vanam/export/schemas/). Each resource embeds the vendored table schema, so the
package validates with frictionless offline.

Mapping: cameras -> deployments, captures -> media, event_observation rows ->
observations with classificationMethod 'human', event_suggestion rows -> 'machine'
with the model name/version and fused score. Restricted (person/vehicle) media are
EXCLUDED from media.csv and no files are copied for them; their event-level
observations are kept as counts. Missing required fields (coordinates, times) are
reported in a checklist, never guessed. Mock runs refuse export. M-STrIPES
compatibility is NOT claimed.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from vanam.batches import EVENT_REPORTABLE_SQL, REPORTABLE_SQL, report_notes
from vanam.empty_frames import model_empty_sql
from vanam.export.csvsafe import safe_cell
from vanam.export.report import ExportError, _check_not_mock, _latest_grouping_run
from vanam.project import Project
from vanam.review import latest_decision

SCHEMA_DIR = Path(__file__).parent / "schemas"
PERSON_VEHICLE = {"person": "human", "vehicle": "vehicle", "blank": "blank"}


@dataclass
class CamtrapResult:
    out_dir: Path
    package_path: Path
    checklist: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)


def _obs_type(label: str) -> str:
    low = label.strip().lower()
    if not low:
        return "blank"
    if low in PERSON_VEHICLE:
        return PERSON_VEHICLE[low]
    if low.endswith(";human") or low == "human":
        return "human"
    if low.endswith(";vehicle") or low.endswith(";blank"):
        return low.rsplit(";", 1)[1]
    return "animal"


def _write_table(path: Path, schema: dict, rows: list[dict]) -> None:
    names = [f["name"] for f in schema["fields"]]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=names, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else safe_cell(r.get(k))) for k in names})


def export_camtrap_dp(project: Project, out_dir: Path) -> CamtrapResult:
    conn = project.conn
    run = _latest_grouping_run(conn)
    if run is None:
        raise ExportError("no grouping run; run 'vanam group' first")
    _check_not_mock(conn, run["id"])

    checklist = report_notes(conn, run["id"])
    schemas = {t: json.loads((SCHEMA_DIR / f"{t}-table-schema.json").read_text())
               for t in ("deployments", "media", "observations")}

    cameras = conn.execute("SELECT * FROM camera ORDER BY code").fetchall()
    deployments = []
    for c in cameras:
        times = conn.execute(
            "SELECT min(cap.captured_utc) AS lo, max(cap.captured_utc) AS hi FROM capture cap "
            "JOIN import_batch b ON b.id=cap.batch_id "
            f"WHERE cap.camera_id=? AND cap.captured_utc IS NOT NULL AND {REPORTABLE_SQL}",
            (c["id"],)).fetchone()
        if c["lat"] is None or c["lon"] is None:
            checklist.append(f"camera {c['code']}: coordinates missing (required by "
                             "Camtrap DP) - set them with 'vanam camera add'")
        if not times["lo"]:
            checklist.append(f"camera {c['code']}: no captures with known times; "
                             "deploymentStart/End left empty")
        deployments.append({
            "deploymentID": c["code"], "locationName": c["name"],
            "latitude": c["lat"], "longitude": c["lon"],
            "deploymentStart": (times["lo"] or "").replace(" ", "T"),
            "deploymentEnd": (times["hi"] or "").replace(" ", "T"),
        })

    events = conn.execute(
        "SELECT e.*, c.code AS camera_code FROM event e LEFT JOIN camera c ON "
        f"c.id=e.camera_id WHERE e.grouping_run_id=? AND {EVENT_REPORTABLE_SQL} ORDER BY e.id",
        (run["id"],)).fetchall()

    media_rows = []
    media_ids: dict[int, str] = {}
    caps = conn.execute(
        "SELECT cap.id, cap.captured_utc, cap.captured_corrected_utc, cap.restricted, "
        "cam.code AS camera_code, m.stored_relpath, m.kind FROM capture cap "
        "JOIN media m ON m.id=cap.media_id LEFT JOIN camera cam ON cam.id=cap.camera_id "
        f"JOIN import_batch b ON b.id=cap.batch_id WHERE {REPORTABLE_SQL} "
        "ORDER BY cap.id").fetchall()
    for cap in caps:
        media_ids[cap["id"]] = f"med-{cap['id']}"
        if cap["restricted"]:
            continue  # privacy: restricted media never leave the project in an export
        ts = cap["captured_corrected_utc"] or cap["captured_utc"]
        if not ts:
            checklist.append(f"capture {cap['id']}: capture time missing (required by "
                             "Camtrap DP) - timestamp left empty")
        media_rows.append({
            "mediaID": f"med-{cap['id']}",
            "deploymentID": cap["camera_code"] or "",
            "timestamp": (ts or "").replace(" ", "T"),
            "filePath": cap["stored_relpath"],
            "filePublic": "false",
            "fileMediatype": "image/jpeg" if cap["kind"] == "image" else "video/mp4",
        })

    observations: list[dict] = []
    obs_seq = 0

    def add_obs(event: sqlite3.Row, label: str, method: str, by: str | None,
                score: float | None, when: str | None) -> None:
        nonlocal obs_seq
        obs_seq += 1
        observations.append({
            "observationID": f"obs-{obs_seq}",
            "deploymentID": event["camera_code"] or "",
            "eventID": f"evt-{event['id']}",
            "eventStart": (event["start_utc"] or "").replace(" ", "T"),
            "eventEnd": (event["end_utc"] or "").replace(" ", "T"),
            "observationLevel": "event",
            "observationType": _obs_type(label),
            "scientificName": label or None,
            "classificationMethod": method,
            "classifiedBy": by,
            "classificationTimestamp": (when or "").replace(" ", "T") or None,
            "classificationProbability": score,
        })

    # D-220: an event the empty-frame rule marked empty gets no machine species observation.
    model_empty = {r[0] for r in conn.execute(
        f"SELECT e.id FROM event e WHERE e.grouping_run_id=? AND "
        f"{model_empty_sql(project.config)}", (run["id"],))}
    for e in events:
        if not e["start_utc"]:
            checklist.append(f"event {e['id']}: event times unknown - eventStart/End "
                             "left empty")
        # A person's latest decision wins (D-074): an event marked empty is one human "blank", and
        # a suggestion marked wrong is not exported.
        actions = latest_decision(conn, e["id"])
        rejected: set[int] = set()
        if actions is not None:
            rejected = {r[0] for r in conn.execute(
                "SELECT suggestion_id FROM event_rejection WHERE review_action_id=?",
                (actions["id"],))}
            reviewer = conn.execute("SELECT name FROM app_user WHERE id=?",
                                    (actions["user_id"],)).fetchone()
            rows = conn.execute(
                "SELECT COALESCE(s.common_en, eo.free_text_label) AS label "
                "FROM event_observation eo LEFT JOIN species s ON s.id=eo.species_id "
                "WHERE eo.review_action_id=?", (actions["id"],)).fetchall()
            if actions["action"] == "mark_empty":
                add_obs(e, "", "human", reviewer["name"], None, actions["at"])
                continue
            for r in rows:
                if r["label"]:
                    add_obs(e, r["label"], "human", reviewer["name"], None, actions["at"])
        if actions is None and e["id"] in model_empty:
            checklist.append(f"event {e['id']}: marked empty by the model's empty-frame rule; "
                             "no machine species observation exported")
            continue
        sugg = conn.execute(
            "SELECT s.id, s.label, s.fused_score, mr.detector_json FROM event_suggestion s "
            "JOIN model_run mr ON mr.id=s.model_run_id WHERE s.event_id=? "
            "ORDER BY s.rank", (e["id"],)).fetchall()
        for srow in sugg:
            if srow["id"] in rejected:
                continue
            det = json.loads(srow["detector_json"])
            add_obs(e, srow["label"], "machine",
                    f"{det['name']} {det['version']}", srow["fused_score"], None)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_table(out_dir / "deployments.csv", schemas["deployments"], deployments)
    _write_table(out_dir / "media.csv", schemas["media"], media_rows)
    _write_table(out_dir / "observations.csv", schemas["observations"], observations)

    package = {
        "profile": "tabular-data-package",
        "name": "vanam-camtrap-export",
        "title": "Vanam camera-trap export (Camtrap DP 1.0.2)",
        "licenses": [],
        "resources": [
            {"name": "deployments", "path": "deployments.csv",
             "profile": "tabular-data-resource", "scheme": "file", "format": "csv",
             "mediatype": "text/csv", "encoding": "utf-8",
             "schema": schemas["deployments"]},
            {"name": "media", "path": "media.csv",
             "profile": "tabular-data-resource", "scheme": "file", "format": "csv",
             "mediatype": "text/csv", "encoding": "utf-8",
             "schema": schemas["media"]},
            {"name": "observations", "path": "observations.csv",
             "profile": "tabular-data-resource", "scheme": "file", "format": "csv",
             "mediatype": "text/csv", "encoding": "utf-8",
             "schema": schemas["observations"]},
        ],
    }
    package_path = out_dir / "datapackage.json"
    package_path.write_text(json.dumps(package, indent=2), encoding="utf-8")

    res = CamtrapResult(out_dir=out_dir, package_path=package_path, checklist=checklist)
    res.validation_errors = validate_camtrap(package_path)
    return res


def validate_camtrap(package_path: Path) -> list[str]:
    """Validate with frictionless (the spec's validator engine), offline."""
    from frictionless import validate

    report = validate(str(package_path))
    errors: list[str] = []
    for task in report.tasks:
        for err in task.errors:
            errors.append(f"{err.title}: {err.message}")
    return errors

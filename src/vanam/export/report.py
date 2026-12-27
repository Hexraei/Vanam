"""Range report export: CSV + HTML (docs/CONTEXT.md section 10 'Range report', M9).

Per camera and period: detection-event counts per species (human-confirmed labels and,
separately, machine-only suggestions), person/vehicle event counts (never images),
time-unknown events, archive stats, and the provenance (model versions, thresholds,
grouping run) the numbers depend on.

Hard rules (spec): refuse to export from mock runs; the footer must say the counts are
detection events grouped by a time gap, not numbers of animals; multi-species events are
counted once per species and the report says so.
"""

from __future__ import annotations

import csv
import html
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from vanam.batches import EVENT_REPORTABLE_SQL, report_notes
from vanam.empty_frames import model_empty_sql
from vanam.export.csvsafe import safe_cell
from vanam.project import Project
from vanam.review import latest_decision

FOOTER = ("Counts are detection events grouped by a time gap, not numbers of animals.")
MULTI = ("Events with more than one confirmed species are counted once per species.")


class _SafeWriter:
    """csv.writer wrapper: every cell goes through safe_cell (formula injection, D-160)."""

    def __init__(self, writer) -> None:
        self._w = writer

    def writerow(self, row) -> None:
        self._w.writerow([safe_cell(c) for c in row])


class ExportError(Exception):
    pass


@dataclass
class ReportResult:
    out_dir: Path
    csv_path: Path
    html_path: Path
    checklist: list[str]


def _latest_grouping_run(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM grouping_run ORDER BY id DESC LIMIT 1").fetchone()


def _check_not_mock(conn: sqlite3.Connection, run_id: int) -> None:
    runs = conn.execute(
        "SELECT DISTINCT mr.id, mr.is_mock, mr.adapter FROM model_run mr "
        "JOIN event_suggestion s ON s.model_run_id=mr.id "
        "JOIN event e ON e.id=s.event_id WHERE e.grouping_run_id=?", (run_id,)).fetchall()
    mocks = [r for r in runs if r["is_mock"]]
    if mocks:
        raise ExportError(
            "refusing to export: analysis used MOCK model runs "
            f"{[m['id'] for m in mocks]} (fake outputs). Re-run analysis with stock or "
            "package models before exporting.")
    if not runs:
        # no suggestions at all: check detections exist for this run's events
        det = conn.execute(
            "SELECT mr.is_mock FROM model_run mr WHERE mr.id = "
            "(SELECT max(model_run_id) FROM detection)").fetchone()
        if det is None:
            raise ExportError("no analysis has been run; nothing to report")
        if det["is_mock"]:
            raise ExportError(
                "refusing to export: analysis used a MOCK model run (fake outputs). "
                "Re-run analysis with stock or package models before exporting.")


def _final_labels(conn: sqlite3.Connection, event_id: int) -> tuple[str, list[str]]:
    """('human', labels), ('empty', []) or ('machine', [top suggestion]). Once a person has
    decided, the machine label is never used: a rejected event has no label at all (D-074)."""
    decision = latest_decision(conn, event_id)
    if decision is None:
        sugg = conn.execute(
            "SELECT label FROM event_suggestion WHERE event_id=? ORDER BY rank LIMIT 1",
            (event_id,)).fetchone()
        return "machine", [sugg["label"]] if sugg else []
    if decision["action"] == "mark_empty":
        return "empty", []
    if decision["action"] == "reject":
        return "human", []
    rows = conn.execute(
        "SELECT DISTINCT COALESCE(s.common_en, eo.free_text_label) AS label "
        "FROM event_observation eo LEFT JOIN species s ON s.id=eo.species_id "
        "WHERE eo.review_action_id=? ORDER BY label", (decision["id"],)).fetchall()
    return "human", [r["label"] for r in rows if r["label"]]


def export_report(project: Project, out_dir: Path) -> ReportResult:
    conn = project.conn
    run = _latest_grouping_run(conn)
    if run is None:
        raise ExportError("no grouping run; run 'vanam group' first")
    _check_not_mock(conn, run["id"])

    events = conn.execute(
        "SELECT e.*, c.code AS camera_code, c.name AS camera_name FROM event e "
        "LEFT JOIN camera c ON c.id=e.camera_id WHERE e.grouping_run_id=? "
        f"AND {EVENT_REPORTABLE_SQL} ORDER BY e.id", (run["id"],)).fetchall()

    # D-220: events the empty-frame rule marked empty and nobody acted on get their own line.
    # They are not detection events and are never dropped silently.
    model_empty = {r[0] for r in conn.execute(
        f"SELECT e.id FROM event e WHERE e.grouping_run_id=? AND "
        f"{model_empty_sql(project.config)}", (run["id"],))}
    counts: dict[tuple[str, str, str, str], int] = {}
    checklist = report_notes(conn, run["id"])
    empty_but_flagged: list[int] = []
    for e in events:
        cam = e["camera_code"] or "(no camera)"
        if e["review_state"] == "archived_auto":
            continue  # archived events are reported in the archive stats, not species
        if e["id"] in model_empty:
            key = (cam, "events the model says are empty", "-", "model")
            counts[key] = counts.get(key, 0) + 1
            continue
        source, labels = _final_labels(conn, e["id"])
        if e["time_unknown"]:
            counts[(cam, "time-unknown events", "-", "-")] = \
                counts.get((cam, "time-unknown events", "-", "-"), 0) + 1
        if source == "empty":
            key = (cam, "events marked empty", "-", "human")
            counts[key] = counts.get(key, 0) + 1
            if e["has_person"] or e["has_vehicle"]:
                empty_but_flagged.append(e["id"])
            continue
        if e["has_person"]:
            counts[(cam, "person/vehicle events", "person", "-")] = \
                counts.get((cam, "person/vehicle events", "person", "-"), 0) + 1
        if e["has_vehicle"]:
            counts[(cam, "person/vehicle events", "vehicle", "-")] = \
                counts.get((cam, "person/vehicle events", "vehicle", "-"), 0) + 1
        if not labels:
            counts[(cam, "events with no label", "-", source)] = \
                counts.get((cam, "events with no label", "-", source), 0) + 1
        for label in labels:
            key = (cam, "detection events by label", label, source)
            counts[key] = counts.get(key, 0) + 1
    if any(e["camera_id"] is None for e in events):
        checklist.append("some events have no camera; they are grouped under '(no camera)'")
    if any(e["time_unknown"] for e in events):
        checklist.append("some events have unknown capture times (counted separately)")

    n_model_empty = sum(1 for e in events if e["id"] in model_empty
                        and e["review_state"] != "archived_auto")
    if n_model_empty:
        checklist.append(
            f"{n_model_empty} event(s) were marked empty by the model's empty-frame rule and "
            "are listed as 'events the model says are empty', not as detection events; "
            "no person has looked at them unless they were put back in the queue")

    if empty_but_flagged:
        checklist.append(
            f"{len(empty_but_flagged)} event(s) where the model saw a person or vehicle were "
            "marked empty by a reviewer and are counted as empty: event "
            + ", ".join(str(i) for i in empty_but_flagged))

    # Both kinds share the state 'archived_auto' (D-090); the latest archive entry in the
    # audit log tells a person's archive from an automatic one. No entry counts as automatic.
    archived_manual = conn.execute(
        "SELECT count(*) AS n FROM event e WHERE e.review_state='archived_auto' "
        f"AND {EVENT_REPORTABLE_SQL} AND (SELECT l.action FROM audit_log l "
        "WHERE l.entity='event' AND l.entity_id=e.id "
        "AND l.action IN ('manual_archive', 'auto_archive') "
        "ORDER BY l.id DESC LIMIT 1) = 'manual_archive'").fetchone()["n"]
    archived_total = conn.execute(
        "SELECT count(*) AS n FROM event e WHERE e.review_state='archived_auto' "
        f"AND {EVENT_REPORTABLE_SQL}").fetchone()["n"]
    archived = archived_total - archived_manual
    restores = conn.execute(
        "SELECT count(*) AS n FROM review_action ra JOIN event e ON e.id=ra.event_id "
        f"WHERE ra.action='restore_from_archive' AND {EVENT_REPORTABLE_SQL}").fetchone()["n"]

    runs = conn.execute(
        "SELECT id, adapter, detector_json, classifier_json, params_json, is_mock "
        "FROM model_run ORDER BY id").fetchall()
    gap_seconds = run["gap_seconds"]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "range_report.csv"
    html_path = out_dir / "range_report.html"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = _SafeWriter(csv.writer(f))
        w.writerow(["camera", "section", "label", "label_source", "event_count"])
        for (cam, section, label, source), n in sorted(counts.items()):
            w.writerow([cam, section, label, source, n])
        w.writerow([])
        w.writerow(["archive stats", "", "", "", ""])
        w.writerow(["detection events archived automatically", "", "", "", archived])
        w.writerow(["detection events archived by a person", "", "", "", archived_manual])
        w.writerow(["restores from archive", "", "", "", restores])
        w.writerow([])
        w.writerow(["provenance", "", "", "", ""])
        w.writerow(["grouping_run_id", run["id"], f"gap_seconds={gap_seconds}", "", ""])
        for r in runs:
            det = json.loads(r["detector_json"])
            cls = json.loads(r["classifier_json"]) if r["classifier_json"] else None
            w.writerow([f"model_run {r['id']}", r["adapter"],
                        f"detector {det['name']} {det['version']}" + (
                            f"; classifier {cls['name']} {cls['version']}" if cls else ""),
                        f"mock={r['is_mock']}", r["params_json"]])
        if checklist:
            w.writerow([])
            w.writerow(["checklist", "", "", "", ""])
            for note in checklist:
                w.writerow([note])
        w.writerow([])
        w.writerow([FOOTER])
        w.writerow([MULTI])

    rows_html = "".join(
        f"<tr><td>{html.escape(cam)}</td><td>{html.escape(section)}</td>"
        f"<td>{html.escape(label)}</td><td>{html.escape(source)}</td><td>{n}</td></tr>"
        for (cam, section, label, source), n in sorted(counts.items()))
    prov_html = "".join(
        f"<li>run {r['id']} ({html.escape(r['adapter'])}): "
        f"{html.escape(json.loads(r['detector_json'])['name'])} "
        f"{html.escape(json.loads(r['detector_json'])['version'])}, "
        f"params {html.escape(r['params_json'])}</li>" for r in runs)
    check_html = "" if not checklist else (
        "<h2>Checklist (missing or left-out data, not guessed)</h2><ul>"
        + "".join(f"<li>{html.escape(c)}</li>" for c in checklist) + "</ul>")
    gap_s = f"{gap_seconds} s"
    html_path.write_text(f"""<!doctype html><html><head><meta charset="utf-8">
<title>Vanam range report</title></head><body>
<h1>Range report</h1>
<p>Grouping run {run['id']} (gap rule: {gap_s}). Person/vehicle events are counted only;
no person or vehicle images are included in any routine export.</p>
<table border="1">
<tr><th>camera</th><th>section</th><th>label</th><th>label source</th>
<th>event count</th></tr>
{rows_html}
</table>
<h2>Archive stats</h2>
<p>detection events archived automatically: {archived};
detection events archived by a person: {archived_manual}; restores from archive: {restores}</p>
<h2>Provenance</h2>
<ul>{prov_html}</ul>
{check_html}
<footer><p><b>{FOOTER}</b> {MULTI}</p></footer>
</body></html>""", encoding="utf-8")

    return ReportResult(out_dir=out_dir, csv_path=csv_path, html_path=html_path,
                        checklist=checklist)

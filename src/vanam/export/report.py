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

from vanam.project import Project

FOOTER = ("Counts are detection events grouped by a time gap, not numbers of animals.")
MULTI = ("Events with more than one confirmed species are counted once per species.")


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
    """Latest non-superseded accept/correct labels, or ('machine', [top suggestion])."""
    action = conn.execute(
        "SELECT * FROM review_action WHERE event_id=? AND action IN ('accept','correct') "
        "ORDER BY id DESC LIMIT 1", (event_id,)).fetchone()
    if action is not None:
        rows = conn.execute(
            "SELECT COALESCE(s.common_en, eo.free_text_label) AS label "
            "FROM event_observation eo LEFT JOIN species s ON s.id=eo.species_id "
            "WHERE eo.review_action_id=? ORDER BY label", (action["id"],)).fetchall()
        labels = [r["label"] for r in rows if r["label"]]
        if labels:
            return "human", labels
    sugg = conn.execute(
        "SELECT label FROM event_suggestion WHERE event_id=? ORDER BY rank LIMIT 1",
        (event_id,)).fetchone()
    return "machine", [sugg["label"]] if sugg else []


def export_report(project: Project, out_dir: Path) -> ReportResult:
    conn = project.conn
    run = _latest_grouping_run(conn)
    if run is None:
        raise ExportError("no grouping run; run 'vanam group' first")
    _check_not_mock(conn, run["id"])

    events = conn.execute(
        "SELECT e.*, c.code AS camera_code, c.name AS camera_name FROM event e "
        "LEFT JOIN camera c ON c.id=e.camera_id WHERE e.grouping_run_id=? "
        "ORDER BY e.id", (run["id"],)).fetchall()

    # rows: (camera, section, label, source, count)
    counts: dict[tuple[str, str, str, str], int] = {}
    checklist: list[str] = []
    for e in events:
        cam = e["camera_code"] or "(no camera)"
        if e["review_state"] == "archived_auto":
            continue  # archived events are reported in the archive stats, not species
        source, labels = _final_labels(conn, e["id"])
        if e["has_person"]:
            counts[(cam, "person/vehicle events", "person", "-")] = \
                counts.get((cam, "person/vehicle events", "person", "-"), 0) + 1
        if e["has_vehicle"]:
            counts[(cam, "person/vehicle events", "vehicle", "-")] = \
                counts.get((cam, "person/vehicle events", "vehicle", "-"), 0) + 1
        if e["time_unknown"]:
            counts[(cam, "time-unknown events", "-", "-")] = \
                counts.get((cam, "time-unknown events", "-", "-"), 0) + 1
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

    archived = conn.execute(
        "SELECT count(*) AS n FROM event WHERE review_state='archived_auto'").fetchone()["n"]
    restores = conn.execute(
        "SELECT count(*) AS n FROM review_action WHERE action='restore_from_archive'"
        ).fetchone()["n"]

    runs = conn.execute(
        "SELECT id, adapter, detector_json, classifier_json, params_json, is_mock "
        "FROM model_run ORDER BY id").fetchall()
    gap_seconds = run["gap_seconds"]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "range_report.csv"
    html_path = out_dir / "range_report.html"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["camera", "section", "label", "label_source", "event_count"])
        for (cam, section, label, source), n in sorted(counts.items()):
            w.writerow([cam, section, label, source, n])
        w.writerow([])
        w.writerow(["archive stats", "", "", "", ""])
        w.writerow(["auto-archived events", "", "", "", archived])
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
    check_html = "".join(f"<li>{html.escape(c)}</li>" for c in checklist)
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
<p>auto-archived events: {archived}; restores from archive: {restores}</p>
<h2>Provenance</h2>
<ul>{prov_html}</ul>
{"<h2>Checklist (missing data, not guessed)</h2><ul>" + check_html + "</ul>" if checklist else ""}
<footer><p><b>{FOOTER}</b> {MULTI}</p></footer>
</body></html>""", encoding="utf-8")

    return ReportResult(out_dir=out_dir, csv_path=csv_path, html_path=html_path,
                        checklist=checklist)

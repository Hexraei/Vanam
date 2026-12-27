"""Reports API: preview, generate, list and download what `vanam export` writes (D-100 to D-103).

The numbers come from vanam.export alone; these routes check the role, choose the folder and read
the result back. Everything is written to exports/reports/<id>/, and the id is made here, so no
request can name a path. Reports count person and vehicle events, which rangers are not told about
(D-066), so only the roles that may acknowledge an import may use them.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from vanam.batches import ACK_ROLES as REPORT_ROLES
from vanam.db.repo import audit, transaction
from vanam.export.camtrap_dp import export_camtrap_dp
from vanam.export.report import ExportError, export_report
from vanam.project import Project
from vanam.timeutil import now_utc
from vanam.web.api.deps import require_csrf, require_user, web_of

router = APIRouter()

Kind = Literal["range", "camtrap"]
FILES: dict[str, tuple[str, ...]] = {
    "range": ("range_report.html", "range_report.csv"),
    "camtrap": ("datapackage.json", "deployments.csv", "media.csv", "observations.csv"),
}
MEDIA_TYPES = {".csv": "text/csv; charset=utf-8", ".html": "text/html; charset=utf-8",
               ".json": "application/json"}
ABOUT = "about.json"  # written last: a folder without it is not a report
_ID = re.compile(r"(range|camtrap)-[0-9]{8}T[0-9]{6}-[0-9]{6}")
_ABOUT_KEYS = {"kind", "created_at", "by", "checklist", "valid"}


class ReportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind = "range"


def _check_role(user: sqlite3.Row) -> None:
    if user["role"] not in REPORT_ROLES:
        raise HTTPException(status_code=403, detail="your role cannot use reports")


def require_reporter(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    _check_role(user)
    return user


def require_reporter_token(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    """Also for downloads: the cookie alone does not hand out a whole report."""
    _check_role(user)
    return user


def _reports_root(project: Project) -> Path:
    root = project.root.resolve() / "exports" / "reports"
    if root.resolve() != root:
        raise HTTPException(status_code=409, detail="the reports folder is a link")
    return root


def _shown_label(label: str) -> str:
    """A stock SpeciesNet taxonomy string reads as its common name; the CSV keeps the raw text."""
    parts = label.split(";")
    return (parts[6].strip() or label) if len(parts) == 7 else label


def _range_summary(folder: Path) -> dict[str, Any]:
    """The report's own CSV, read back: counts up to the first empty line, then the rest."""
    with (folder / "range_report.csv").open(encoding="utf-8", newline="") as f:
        lines = list(csv.reader(f))
    end = lines.index([])
    rest = {line[0]: line for line in lines[end:] if len(line) == 5}
    return {
        "rows": [{"camera": cam, "section": section, "label": _shown_label(label), "source": source,
                  "count": int(n)} for cam, section, label, source, n in lines[1:end]],
        "archived": int(rest["detection events archived automatically"][4]),
        "restored": int(rest["restores from archive"][4]),
        "gap_seconds": int(rest["grouping_run_id"][2].removeprefix("gap_seconds=")),
        "models": [{"run": int(name.removeprefix("model_run ")), "models": line[2],
                    "mock": line[3] != "mock=0"}
                   for name, line in rest.items() if name.startswith("model_run ")],
    }


def _export(project: Project, kind: str, folder: Path) -> dict[str, Any]:
    """Run main's export into ``folder`` and describe the result."""
    try:
        if kind == "range":
            report = export_report(project, folder)
            return {"kind": kind, "checklist": report.checklist, "valid": True,
                    **_range_summary(folder)}
        package = export_camtrap_dp(project, folder)
    except ExportError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    tables = {}
    for name in FILES["camtrap"][1:]:
        with (folder / name).open(encoding="utf-8", newline="") as f:
            tables[name.removesuffix(".csv")] = sum(1 for _ in csv.DictReader(f))
    return {"kind": kind, "checklist": package.checklist, "tables": tables,
            "valid": not package.validation_errors,
            "validation_errors": package.validation_errors[:20]}


def _report_folder(root: Path, report_id: str) -> Path | None:
    folder = root / report_id
    if _ID.fullmatch(report_id) is None or folder.resolve() != folder or not folder.is_dir():
        return None
    return folder


def _describe(folder: Path) -> dict[str, Any] | None:
    """A finished report, or None when the folder is unfinished or damaged."""
    try:
        about = json.loads((folder / ABOUT).read_text(encoding="utf-8"))
        if not isinstance(about, dict) or not about.keys() >= _ABOUT_KEYS \
                or about["kind"] != folder.name.split("-")[0]:
            return None
        files = [{"name": n, "size": (folder / n).stat().st_size} for n in FILES[about["kind"]]]
    except (OSError, ValueError):
        return None
    return {**about, "id": folder.name, "files": files}


def _require_report(project: Project, report_id: str) -> tuple[Path, dict[str, Any]]:
    folder = _report_folder(_reports_root(project), report_id)
    report = _describe(folder) if folder is not None else None
    if folder is None or report is None:
        raise HTTPException(status_code=404, detail="no such report")
    return folder, report


@router.get("/reports")
def reports(request: Request,
            user: sqlite3.Row = Depends(require_reporter)) -> dict:  # noqa: B008
    root = _reports_root(web_of(request).project)
    found = []
    for entry in root.iterdir() if root.is_dir() else ():
        folder = _report_folder(root, entry.name)
        about = _describe(folder) if folder is not None else None
        if about is not None:
            found.append({**{k: about[k] for k in ("id", "kind", "created_at", "by", "valid",
                                                   "files")},
                          "checklist_count": len(about["checklist"])})
    found.sort(key=lambda r: r["id"].split("-", 1)[1], reverse=True)
    return {"reports": found}


@router.get("/reports/preview")
def preview(request: Request, kind: Kind = "range",
            user: sqlite3.Row = Depends(require_reporter)) -> dict:  # noqa: B008
    project = web_of(request).project
    root = _reports_root(project)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".preview-", dir=root) as tmp:
        return _export(project, kind, Path(tmp))


@router.post("/reports", status_code=201)
def generate(body: ReportBody, request: Request,
             user: sqlite3.Row = Depends(require_reporter_token)) -> dict:  # noqa: B008
    project = web_of(request).project
    root = _reports_root(project)
    report_id = f"{body.kind}-{datetime.now(UTC):%Y%m%dT%H%M%S-%f}"
    folder = root / report_id
    folder.mkdir(parents=True)
    try:
        about = {**_export(project, body.kind, folder), "created_at": now_utc(),
                 "by": user["name"]}
        with transaction(project.conn):
            audit(project.conn, f"web:{user['name']}", "report_generated", "report",
                  after={"id": report_id, "kind": body.kind})
            (folder / ABOUT).write_text(json.dumps(about, indent=2), encoding="utf-8")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return _require_report(project, report_id)[1]


@router.get("/reports/{report_id}")
def report(report_id: str, request: Request,
           user: sqlite3.Row = Depends(require_reporter)) -> dict:  # noqa: B008
    return _require_report(web_of(request).project, report_id)[1]


@router.get("/reports/{report_id}/files/{name}")
def report_file(report_id: str, name: str, request: Request,
                user: sqlite3.Row = Depends(require_reporter_token)) -> FileResponse:  # noqa: B008
    folder, about = _require_report(web_of(request).project, report_id)
    path = folder / name
    if name not in FILES[about["kind"]] or path.resolve() != path or not path.is_file():
        raise HTTPException(status_code=404, detail="no such file in this report")
    # Both parts of the file name come from fixed patterns, so it is safe in the header.
    return FileResponse(path, filename=f"{report_id}_{name}",
                        headers={"Cache-Control": "private, no-store",
                                 "Content-Type": MEDIA_TYPES[path.suffix]})

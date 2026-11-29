"""Import API: range officers and admins import a card and watch it prepare (D-055).

The import itself is a resumable background job (vanam.jobs): these routes only submit,
list, show and retry jobs. Card detection scans the common USB/SD mount roots for folders
containing a DCIM directory; the officer can also type a path by hand.
"""

from __future__ import annotations

import sqlite3
import string
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from vanam.jobs import JobError, job_view, list_jobs, retry_job, submit_import
from vanam.web.api.deps import require_csrf, require_user, web_of

router = APIRouter()

IMPORT_ROLES = ("range_officer", "admin")


class ImportBody(BaseModel):
    source: str
    camera: str | None = None
    label: str | None = None


def _check_role(user: sqlite3.Row) -> None:
    if user["role"] not in IMPORT_ROLES:
        raise HTTPException(status_code=403, detail="imports are managed by range officers")


def require_importer(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    _check_role(user)
    return user


def require_importer_csrf(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    _check_role(user)
    return user


def _card_roots() -> list[Path]:
    """Places a plugged-in card shows up: drive roots on Windows, the usual mount roots
    elsewhere. Split out so tests can substitute a fixture root."""
    if sys.platform.startswith("win"):
        return [Path(f"{letter}:/") for letter in string.ascii_uppercase
                if Path(f"{letter}:/").is_dir()]
    roots: list[Path] = []
    for base in (Path("/media"), Path("/run/media"), Path("/Volumes")):
        if base.is_dir():
            roots.extend(d for d in sorted(base.iterdir()) if d.is_dir())
    return roots


def detect_cards(roots: list[Path] | None = None) -> list[dict[str, str]]:
    """Folders (at or one level under each root) that contain a DCIM directory."""
    cards: list[dict[str, str]] = []
    seen: set[str] = set()
    for root in roots if roots is not None else _card_roots():
        candidates = [root] if (root / "DCIM").is_dir() else []
        if not candidates:
            try:
                candidates = [c for c in sorted(root.iterdir())
                              if c.is_dir() and (c / "DCIM").is_dir()]
            except OSError:
                continue
        for card in candidates:
            path = str(card)
            if path not in seen:
                seen.add(path)
                cards.append({"path": path, "label": card.name})
    return cards


@router.get("/imports/cards")
def detected_cards(user: sqlite3.Row = Depends(require_importer)) -> dict:  # noqa: B008
    return {"cards": detect_cards()}


@router.get("/imports")
def imports(request: Request, user: sqlite3.Row = Depends(require_importer)) -> dict:  # noqa: B008
    return {"jobs": list_jobs(web_of(request).project)}


@router.post("/imports", status_code=201)
def start_import(body: ImportBody, request: Request,
                 user: sqlite3.Row = Depends(require_importer_csrf)) -> dict:  # noqa: B008
    source = Path(body.source).expanduser()
    if not source.is_dir():
        raise HTTPException(status_code=400, detail="that folder does not exist")
    job_id, created = submit_import(web_of(request).project, source=str(source),
                                    camera=body.camera, label=body.label, user_id=user["id"])
    return {"job": job_view(web_of(request).project, job_id), "created": created}


@router.get("/imports/{job_id}")
def import_detail(job_id: int, request: Request,
                  user: sqlite3.Row = Depends(require_importer)) -> dict:  # noqa: B008
    try:
        return job_view(web_of(request).project, job_id)
    except JobError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/imports/{job_id}/retry")
def import_retry(job_id: int, request: Request,
                 user: sqlite3.Row = Depends(require_importer_csrf)) -> dict:  # noqa: B008
    web = web_of(request)
    try:
        retry_job(web.project, job_id, actor=f"user:{user['id']}")
    except JobError as e:
        status = 404 if "no such import" in str(e) else 400
        raise HTTPException(status_code=status, detail=str(e)) from e
    return job_view(web.project, job_id)

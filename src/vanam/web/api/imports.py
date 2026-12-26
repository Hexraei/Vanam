"""Import API: rangers, range officers and admins import a card and watch it prepare (D-055).

The import itself is a resumable background job (vanam.jobs): these routes only submit,
list, show and retry jobs. A folder import, detected or typed by hand, may only come from the
folders in [app] import_roots (D-066). Rangers are not told about protection events.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from vanam.backup import second_copy_status
from vanam.jobs import JobError, job_view, list_jobs, retry_job, submit_import
from vanam.review import may_view_restricted
from vanam.web.api.deps import require_csrf, require_user, require_user_passive, web_of
from vanam.web.api.schemas import MAX_LABEL, ImportList

router = APIRouter()

IMPORT_ROLES = ("ranger", "range_officer", "admin")

# Browser uploads are staged under the project and then imported like a card. The caps
# keep one request from filling the disk; ingest copies the files into the project store,
# so the staging folder is a second copy that a future cleanup pass can remove.
MAX_UPLOAD_FILES = 500
MAX_UPLOAD_FILE_BYTES = 64 * 1024 * 1024
MAX_UPLOAD_TOTAL_BYTES = 512 * 1024 * 1024
_UPLOAD_CHUNK = 1024 * 1024


class ImportBody(BaseModel):
    source: str
    camera: str | None = Field(default=None, max_length=MAX_LABEL)
    label: str | None = Field(default=None, max_length=MAX_LABEL)


def _check_role(user: sqlite3.Row) -> None:
    if user["role"] not in IMPORT_ROLES:
        raise HTTPException(status_code=403, detail="your role cannot import")


def require_importer(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    _check_role(user)
    return user


def require_importer_passive(
        user: sqlite3.Row = Depends(require_user_passive)) -> sqlite3.Row:  # noqa: B008
    """For the job views, which the page polls while an import runs."""
    _check_role(user)
    return user


def require_importer_csrf(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    _check_role(user)
    return user


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # different drives
        return False


def allowed_source(raw: str, roots: tuple[Path, ...]) -> Path | None:
    """The real folder ``raw`` names if it is in one of ``roots``, else None.

    The text is compared first, so a path elsewhere (a network share, for one) is refused
    without being opened. Then links are followed, so none can lead out of the root."""
    try:
        typed = os.path.normcase(os.path.abspath(Path(raw).expanduser()))
        for root in roots:
            real_root = os.path.normcase(root.resolve())
            if not (_inside(typed, os.path.normcase(os.path.abspath(root)))
                    or _inside(typed, real_root)):
                continue
            real = Path(raw).expanduser().resolve()
            if _inside(os.path.normcase(real), real_root):
                return real
    except (OSError, RuntimeError, ValueError):  # not a usable path
        pass
    return None


def _require_allowed(source: str, roots: tuple[Path, ...]) -> Path:
    if not roots:
        raise HTTPException(status_code=403, detail=(
            "importing a folder is turned off: no folders are listed under [app] import_roots "
            "in vanam.toml"))
    path = allowed_source(source, roots)
    if path is None:
        raise HTTPException(status_code=403, detail=(
            "that folder is not in an allowed import folder ([app] import_roots in vanam.toml)"))
    return path


def _job_for(request: Request, user: sqlite3.Row, job_id: int) -> dict:
    full = may_view_restricted(user["role"])
    return job_view(web_of(request).project, job_id, show_protection=full,
                    plain=True, show_paths=full)


def detect_cards(roots: Iterable[Path]) -> list[dict[str, str]]:
    """Folders (at or one level under each root) that contain a DCIM directory."""
    cards: list[dict[str, str]] = []
    seen: set[str] = set()
    for root in roots:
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
def detected_cards(request: Request,
                   user: sqlite3.Row = Depends(require_importer)) -> dict:  # noqa: B008
    roots = web_of(request).project.config.import_roots
    return {"import_enabled": bool(roots), "cards": detect_cards(roots)}


def _second_copy_summary(conn: sqlite3.Connection, batch_id: int | None) -> dict:
    status = second_copy_status(conn, batch_id) if batch_id is not None else None
    verified, total = (status.verified, status.total) if status else (0, 0)
    state = "none" if verified == 0 else "complete" if verified >= total else "partial"
    return {"state": state, "verified": verified, "total": total}


@router.get("/imports", response_model=ImportList)
def imports(request: Request,
            user: sqlite3.Row = Depends(require_importer_passive)) -> dict:  # noqa: B008
    project = web_of(request).project
    full = may_view_restricted(user["role"])
    jobs = list_jobs(project, show_protection=full, plain=True, show_paths=full)
    for job in jobs:
        job["second_copy"] = _second_copy_summary(project.conn, job["batch_id"])
    return {"jobs": jobs}


@router.post("/imports", status_code=201)
def start_import(body: ImportBody, request: Request,
                 user: sqlite3.Row = Depends(require_importer_csrf)) -> dict:  # noqa: B008
    source = _require_allowed(body.source, web_of(request).project.config.import_roots)
    if not source.is_dir():
        raise HTTPException(status_code=400, detail="that folder does not exist")
    job_id, created = submit_import(web_of(request).project, source=str(source),
                                    camera=body.camera, label=body.label, user_id=user["id"])
    return {"job": _job_for(request, user, job_id), "created": created}


def _staging_root(project_root: Path) -> Path:
    """Uploads are staged NEXT TO the project, never inside it: ingest refuses any source
    that overlaps the project folder. Falls back to the system temp dir if the project's
    parent is not writable."""
    root = project_root.resolve().parent / f"{project_root.name}-uploads"
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        import tempfile
        alt = Path(tempfile.gettempdir()) / f"{project_root.name}-uploads"
        alt.mkdir(parents=True, exist_ok=True)
        return alt


def _safe_upload_name(raw: str) -> str:
    """Keep only the final path component of a browser-supplied name. Some browsers send
    full paths; nothing here may ever escape the staging folder."""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1].strip().strip(".")
    return "".join(c for c in name if c.isprintable() and c not in "/\\")


_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(0, 10)} | {f"LPT{i}" for i in range(0, 10)}
    | {f"{d}{s}" for d in ("COM", "LPT") for s in "\u00b9\u00b2\u00b3"})  # superscripts
_WINDOWS_ILLEGAL = frozenset('<>:"|?*')


def _name_is_unsafe_on_windows(name: str) -> bool:
    """Device names (NUL.jpg writes to the device), ':' (an NTFS stream) and the characters
    Windows forbids in a file name (D-162). Such a name is refused, not renamed."""
    return (any(c in _WINDOWS_ILLEGAL for c in name)
            or name.split(".", 1)[0].rstrip(" ").upper() in _WINDOWS_RESERVED
            or name != name.rstrip(" ."))


@router.post("/imports/upload", status_code=201)
async def upload_import(request: Request,
                        user: sqlite3.Row = Depends(require_importer_csrf),  # noqa: B008
                        files: list[UploadFile] = File(...),  # noqa: B008
                        camera: str | None = Form(default=None, max_length=MAX_LABEL),  # noqa: B008
                        label: str | None = Form(default=None, max_length=MAX_LABEL)) -> dict:
    """Upload photos/videos from this device, stage them, and queue the same prepare job a
    card import runs. Files land in a fresh upload-<id> folder beside the project."""
    web = web_of(request)
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=400,
                            detail=f"too many files at once (limit {MAX_UPLOAD_FILES})")
    staging = _staging_root(web.project.root) / f"upload-{uuid4().hex[:12]}"
    staging.mkdir(parents=True)
    total = 0
    staged = 0
    seen: set[str] = set()
    rejected: list[str] = []
    try:
        for item in files:
            name = _safe_upload_name(item.filename or "")
            if (not name or _name_is_unsafe_on_windows(name)
                    or web.project.config.kind_for(name) is None):
                rejected.append(name or item.filename or "?")
                continue
            candidate, n = name, 2
            while candidate in seen:
                stem, dot, ext = name.rpartition(".")
                candidate = f"{stem} ({n}).{ext}" if dot else f"{name} ({n})"
                n += 1
            seen.add(candidate)
            dest = staging / candidate
            written = 0
            try:
                out = dest.open("wb")
            except OSError as e:  # a name this file system will not take
                raise HTTPException(status_code=400,
                                    detail=f"{name} cannot be stored: change the file name") from e
            with out:
                while chunk := await item.read(_UPLOAD_CHUNK):
                    written += len(chunk)
                    total += len(chunk)
                    if written > MAX_UPLOAD_FILE_BYTES:
                        limit_mb = MAX_UPLOAD_FILE_BYTES // (1024 * 1024)
                        raise HTTPException(
                            status_code=413,
                            detail=f"{candidate} is over the {limit_mb} MB per-file limit")
                    if total > MAX_UPLOAD_TOTAL_BYTES:
                        total_mb = MAX_UPLOAD_TOTAL_BYTES // (1024 * 1024)
                        raise HTTPException(
                            status_code=413,
                            detail=f"upload is over the {total_mb} MB total limit")
                    out.write(chunk)
            if written == 0:
                dest.unlink()
                rejected.append(name)
                continue
            staged += 1
    except BaseException:  # includes a cancelled request: no half-staged folder is left
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if rejected:
        shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail="these files are not photos or videos Vanam can read: "
                   + ", ".join(sorted(rejected)))
    if staged == 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(status_code=400, detail="no files were uploaded")
    try:
        job_id, created = submit_import(web.project, source=str(staging), camera=camera,
                                        label=label, user_id=user["id"])
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {"job": _job_for(request, user, job_id), "created": created,
            "staged_files": staged}


@router.get("/imports/{job_id}")
def import_detail(job_id: int, request: Request,
                  user: sqlite3.Row = Depends(require_importer_passive)) -> dict:  # noqa: B008
    try:
        return _job_for(request, user, job_id)
    except JobError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/imports/{job_id}/retry")
def import_retry(job_id: int, request: Request,
                 user: sqlite3.Row = Depends(require_importer_csrf)) -> dict:  # noqa: B008
    web = web_of(request)
    try:
        # The settings may have changed since this was queued. Uploads have their own folder.
        source = job_view(web.project, job_id)["source"]
        if allowed_source(source, (_staging_root(web.project.root),)) is None:
            _require_allowed(source, web.project.config.import_roots)
        retry_job(web.project, job_id, actor=f"user:{user['id']}")
    except JobError as e:
        status = 404 if "no such import" in str(e) else 400
        raise HTTPException(status_code=status, detail=str(e)) from e
    return _job_for(request, user, job_id)

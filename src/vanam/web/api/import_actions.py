"""Actions on an import: stop, second copy, re-check, acknowledge (D-120, D-121).

The work is done by the background job system (vanam.jobs). These routes only queue it, and show
how one import stands. Refusals are fixed sentences with a fixed code.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from vanam.backup_targets import TargetError, batch_origin, list_targets, resolve_target
from vanam.batches import ACK_ROLES, BatchError, acknowledge_batch
from vanam.jobs import ActionError, request_stop, submit_action
from vanam.web.api.deps import require_csrf, require_user_passive, web_of
from vanam.web.api.import_status import build_status
from vanam.web.api.imports import require_importer, require_importer_csrf
from vanam.web.api.schemas import (
    AckIn,
    BackupIn,
    ImportStatus,
    SourceOut,
    StartedOut,
    refusals,
    refuse,
)

router = APIRouter()

REFUSALS = {
    "nothing_running": (409, "nothing is being imported"),
    "not_stoppable": (409, "the photos are already copied; this step runs to its end"),
    "not_yours": (403, "only the person who started this import, or a range officer, "
                  "can stop it"),
    "import_running": (409, "this import is still being worked on; try again when it is done"),
    "not_found": (404, "no such import"),
    "unknown_source": (422, "that second-copy folder is not available"),
    "overlaps_project": (422, "the second copy must go outside the project folder"),
    "overlaps_source": (422, "the second copy must go outside the imported folder"),
    "not_acknowledgeable": (409, "this import does not need to be acknowledged"),
}
_MAX_ID = 2**63 - 1


def _refused(code: str) -> JSONResponse:
    status, detail = REFUSALS[code]
    return refuse(status, code, detail)


def _exists(conn: sqlite3.Connection, batch_id: int) -> bool:
    return 0 < batch_id <= _MAX_ID and conn.execute(
        "SELECT 1 FROM import_batch WHERE id=?", (batch_id,)).fetchone() is not None


def require_ack_csrf(user: sqlite3.Row = Depends(require_csrf)) -> sqlite3.Row:  # noqa: B008
    if user["role"] not in ACK_ROLES:
        raise HTTPException(status_code=403, detail="your role cannot acknowledge an import")
    return user


@router.get("/import/backup-targets")
def backup_targets(request: Request,
                   user: sqlite3.Row = Depends(require_importer)) -> list[SourceOut]:  # noqa: B008
    project = web_of(request).project
    return [SourceOut(id=t.id, label=t.label, display_path=str(t.path), kind="folder")
            for t in list_targets(project.config.backup_roots, project.root)]


@router.get("/import/batches/{batch_id}", response_model=ImportStatus, responses=refusals(404))
def batch_status(batch_id: int, request: Request,
                 user: sqlite3.Row = Depends(require_user_passive),  # noqa: B008
                 ) -> ImportStatus | JSONResponse:
    conn = web_of(request).conn
    status = build_status(conn, batch_id) if _exists(conn, batch_id) else None
    return status or _refused("not_found")


@router.post("/import/stop", status_code=202, response_model=StartedOut,
             responses=refusals(403, 409))
def stop(request: Request,
         user: sqlite3.Row = Depends(require_importer_csrf),  # noqa: B008
         ) -> StartedOut | JSONResponse:
    try:
        job_id, batch_id = request_stop(web_of(request).project, user_id=user["id"],
                                       role=user["role"])
    except ActionError as e:
        return _refused(e.code)
    return StartedOut(kind="import", batch_id=batch_id, job_id=job_id)


@router.post("/import/batches/{batch_id}/recheck", status_code=202, response_model=StartedOut,
             responses=refusals(404, 409))
def recheck(batch_id: int, request: Request,
            user: sqlite3.Row = Depends(require_importer_csrf),  # noqa: B008
            ) -> StartedOut | JSONResponse:
    web = web_of(request)
    if not _exists(web.conn, batch_id):
        return _refused("not_found")
    try:
        job_id = submit_action(web.project, "recheck", batch_id, user_id=user["id"])
    except ActionError as e:
        return _refused(e.code)
    return StartedOut(kind="recheck", batch_id=batch_id, job_id=job_id)


@router.post("/import/batches/{batch_id}/backup", status_code=202, response_model=StartedOut,
             responses=refusals(404, 409))
def second_copy(batch_id: int, body: BackupIn, request: Request,
                user: sqlite3.Row = Depends(require_importer_csrf),  # noqa: B008
                ) -> StartedOut | JSONResponse:
    web = web_of(request)
    project = web.project
    if not _exists(web.conn, batch_id):
        return _refused("not_found")
    try:
        resolve_target(project.config.backup_roots, project.root, body.backup_id,
                       batch_origin(web.conn, batch_id))
        job_id = submit_action(project, "backup", batch_id, user_id=user["id"],
                               target_id=body.backup_id)
    except (TargetError, ActionError) as e:
        return _refused(e.code)
    return StartedOut(kind="backup", batch_id=batch_id, job_id=job_id)


@router.post("/import/batches/{batch_id}/acknowledge", response_model=ImportStatus,
             responses=refusals(404, 409))
def acknowledge(batch_id: int, body: AckIn, request: Request,
                user: sqlite3.Row = Depends(require_ack_csrf),  # noqa: B008
                ) -> ImportStatus | JSONResponse:
    web = web_of(request)
    if not _exists(web.conn, batch_id):
        return _refused("not_found")
    try:
        acknowledge_batch(web.project, batch_id, user["id"], f"user:{user['id']}", body.reason)
    except BatchError:
        return _refused("not_acknowledgeable")
    return build_status(web.conn, batch_id) or _refused("not_found")

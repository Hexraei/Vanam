"""GET /api/notices: what needs attention. A notice is a kind and a count; the page words it.

One plain query per kind. The counts are about files and imports, never about events, so every
role gets the same answer.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request

from vanam.backup import VERIFIED_NOW
from vanam.batches import NEEDS_ACK
from vanam.models.registry import models_missing_message
from vanam.project import Project
from vanam.web.api.deps import require_user_passive, web_of
from vanam.web.api.schemas import Notice

router = APIRouter()


def partial_batch_notice(conn: sqlite3.Connection) -> Notice | None:
    """Imports whose photos are left out of every count until they are finished or acknowledged."""
    return _notice("partial_batch", conn.execute(
        "SELECT count(*) FROM import_batch "
        f"WHERE status IN ({','.join('?' * len(NEEDS_ACK))}) AND acknowledged_at IS NULL",
        NEEDS_ACK).fetchone()[0])


def mock_run_notice(conn: sqlite3.Connection) -> Notice | None:
    """Only while the newest analysis is a mock run; the count is of all mock runs."""
    latest = conn.execute("SELECT is_mock FROM model_run ORDER BY id DESC LIMIT 1").fetchone()
    if latest is None or not latest[0]:
        return None
    return _notice("mock_run", conn.execute(
        "SELECT count(*) FROM model_run WHERE is_mock=1").fetchone()[0])


def models_missing_notice(project: Project) -> Notice | None:
    """The real models are configured but their weights are not on this computer."""
    return _notice("models_missing", 1 if models_missing_message(project) else 0)


def cached_sample_notice(conn: sqlite3.Connection) -> Notice | None:
    """Some results are cached sample results of the stock models, not live analysis."""
    return _notice("cached_sample", conn.execute(
        "SELECT count(*) FROM model_run WHERE hardware_json LIKE '%cached_sample%'").fetchone()[0],
        severity="info")


def no_verified_copy_notice(conn: sqlite3.Connection) -> Notice | None:
    return _notice("no_verified_copy", conn.execute(
        "SELECT count(*) FROM media m WHERE NOT EXISTS (SELECT 1 FROM backup_copy b "
        f"WHERE b.media_id=m.id AND {VERIFIED_NOW})").fetchone()[0])


def verify_problems_notice(conn: sqlite3.Connection) -> Notice | None:
    """Scopes (the whole project, or one import) whose latest check found problems. A later
    clean check of the same scope clears it."""
    return _notice("verify_problems", conn.execute(
        "SELECT count(*) FROM verify_run v JOIN "
        "(SELECT max(id) AS mid FROM verify_run GROUP BY batch_id) m ON v.id=m.mid "
        "WHERE v.missing + v.changed + v.unreadable + v.orphans + v.temps > 0").fetchone()[0])


def _notice(kind: str, count: int, severity: str = "warning") -> Notice | None:
    if not count:
        return None
    return Notice(kind=kind, severity=severity, count=count)  # type: ignore[arg-type]


@router.get("/notices")
def notices(request: Request,
            user: sqlite3.Row = Depends(require_user_passive)) -> list[Notice]:  # noqa: B008
    conn = web_of(request).conn
    found = (models_missing_notice(web_of(request).project), partial_batch_notice(conn),
             mock_run_notice(conn), cached_sample_notice(conn), no_verified_copy_notice(conn),
             verify_problems_notice(conn))
    return [n for n in found if n is not None]

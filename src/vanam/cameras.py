"""Camera (deployment location) registry."""

from __future__ import annotations

import sqlite3

from vanam.db.repo import audit, transaction
from vanam.project import Project


class CameraError(Exception):
    pass


def add_camera(project: Project, code: str, name: str | None = None,
               lat: float | None = None, lon: float | None = None,
               actor: str = "cli") -> int:
    code = code.strip()
    if not code:
        raise CameraError("camera code must not be empty")
    with transaction(project.conn) as conn:
        try:
            cid = conn.execute("INSERT INTO camera(code, name, lat, lon) VALUES (?, ?, ?, ?)",
                               (code, name, lat, lon)).lastrowid
        except sqlite3.IntegrityError as e:
            raise CameraError(f"camera {code!r} already exists") from e
        audit(conn, actor, "camera_added", "camera", cid,
              after={"code": code, "name": name, "lat": lat, "lon": lon})
    assert cid is not None
    return cid


def camera_id_for(conn: sqlite3.Connection, code: str) -> int | None:
    row = conn.execute("SELECT id FROM camera WHERE code=?", (code,)).fetchone()
    return None if row is None else int(row[0])


def list_cameras(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM camera ORDER BY code").fetchall()


def flag_cross_camera(conn: sqlite3.Connection, capture_id: int, actor: str) -> list[str]:
    """If this capture's content also appears on another camera, audit a flag (possible
    mislabelled card) and return the other camera codes. Call inside a transaction."""
    row = conn.execute("SELECT c.media_id, c.camera_id, c.original_relpath, m.sha256 "
                       "FROM capture c JOIN media m ON m.id=c.media_id WHERE c.id=?",
                       (capture_id,)).fetchone()
    if row is None or row["camera_id"] is None:
        return []
    others = [r[0] for r in conn.execute(
        "SELECT DISTINCT cam.code FROM capture c JOIN camera cam ON cam.id=c.camera_id "
        "WHERE c.media_id=? AND c.camera_id IS NOT ? ORDER BY cam.code",
        (row["media_id"], row["camera_id"]))]
    if others:
        audit(conn, actor, "flag_cross_camera_duplicate", "capture", capture_id,
              after={"sha256": row["sha256"], "source_relpath": row["original_relpath"],
                     "other_cameras": others,
                     "note": "identical content seen on another camera; possible mislabelled "
                             "card. Both captures kept."})
    return others


def assign_batch_camera(project: Project, batch_id: int, code: str, actor: str = "cli") -> int:
    """Set the camera of a batch imported without one, and of its captures. Never reassigns a
    batch that already has a camera. Returns the number of captures updated."""
    conn = project.conn
    cid = camera_id_for(conn, code)
    if cid is None:
        raise CameraError(f"unknown camera {code!r}; add it first with 'vanam camera add'")
    batch = conn.execute("SELECT camera_id FROM import_batch WHERE id=?", (batch_id,)).fetchone()
    if batch is None:
        raise CameraError(f"no batch {batch_id}")
    if batch["camera_id"] is not None:
        raise CameraError(f"batch {batch_id} already has a camera; it is not reassigned")
    with transaction(conn):
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM capture WHERE batch_id=? AND camera_id IS NULL ORDER BY id",
            (batch_id,))]
        conn.execute("UPDATE import_batch SET camera_id=? WHERE id=?", (cid, batch_id))
        conn.execute("UPDATE capture SET camera_id=? WHERE batch_id=? AND camera_id IS NULL",
                     (cid, batch_id))
        audit(conn, actor, "batch_camera_assigned", "import_batch", batch_id,
              before={"camera_id": None}, after={"camera_id": cid, "code": code,
                                                 "captures": len(ids)})
        for capture_id in ids:
            flag_cross_camera(conn, capture_id, actor)
    return len(ids)

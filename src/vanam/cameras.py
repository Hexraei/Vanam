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

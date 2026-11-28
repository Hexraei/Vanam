"""Signed session cookies and CSRF tokens for the local web app (section 10 step 8).

Sessions are HMAC-signed HttpOnly SameSite=Strict cookies keyed by a per-project secret stored
in app_setting; CSRF tokens are derived from the session token with the same secret.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from dataclasses import replace

from vanam.db.repo import connect
from vanam.project import DB_FILE, Project

SESSION_COOKIE = "vanam_session"
SESSION_TTL_S = 12 * 3600


class WebApp:
    def __init__(self, project: Project):
        # Own connection usable from the ASGI thread pool; the lock below serializes all
        # request handling so SQLite never sees concurrent use (D-038). self.project carries
        # this connection so helpers (users, review) stay in the web thread's connection too.
        self.conn = connect(project.root / DB_FILE, any_thread=True)
        self.project = replace(project, conn=self.conn)
        self.lock = threading.RLock()
        secret = self.conn.execute(
            "SELECT value FROM app_setting WHERE key='web_secret'").fetchone()
        if secret is None:
            with self.conn:
                self.conn.execute("INSERT INTO app_setting(key, value) VALUES ('web_secret', ?)",
                                  (secrets.token_hex(32),))
            secret = self.conn.execute(
                "SELECT value FROM app_setting WHERE key='web_secret'").fetchone()
        self.secret = bytes.fromhex(secret[0])

    # --- sessions -----------------------------------------------------
    def _sign(self, payload: str) -> str:
        return hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()

    def make_session(self, user_id: int) -> str:
        payload = f"{user_id}:{int(time.time()) + SESSION_TTL_S}:{secrets.token_hex(8)}"
        return f"{payload}:{self._sign(payload)}"

    def read_session(self, token: str | None) -> sqlite3.Row | None:
        if not token:
            return None
        try:
            user_id, expiry, _nonce, sig = token.rsplit(":", 3)
            payload = f"{user_id}:{expiry}:{_nonce}"
            if not hmac.compare_digest(sig, self._sign(payload)):
                return None
            if int(expiry) < time.time():
                return None
            return self.conn.execute("SELECT * FROM app_user WHERE id=?",
                                     (int(user_id),)).fetchone()
        except (ValueError, AttributeError):
            return None

    def csrf_token(self, token: str) -> str:
        return self._sign("csrf:" + token)[:32]

    def check_csrf(self, session_token: str, supplied: str) -> bool:
        return hmac.compare_digest(self.csrf_token(session_token), supplied or "")

    # --- data ---------------------------------------------------------
    def event_detail(self, event_id: int) -> dict | None:
        e = self.conn.execute(
            """SELECT e.*, c.code AS camera_code FROM event e
               LEFT JOIN camera c ON c.id = e.camera_id WHERE e.id=?""",
            (event_id,)).fetchone()
        if e is None:
            return None
        suggestions = self.conn.execute(
            """SELECT es.*, mr.is_mock FROM event_suggestion es
               JOIN model_run mr ON mr.id = es.model_run_id
               WHERE es.event_id=? ORDER BY es.rank""", (event_id,)).fetchall()
        frames = self.conn.execute(
            """SELECT DISTINCT f.id, f.frame_relpath, f.t_offset_s, m.stored_relpath,
                      m.kind, c.restricted, c.captured_utc, c.captured_corrected_utc,
                      c.timestamp_quality
               FROM event_capture ec
               JOIN capture c ON c.id = ec.capture_id
               JOIN media m ON m.id = c.media_id
               LEFT JOIN frame f ON f.media_id = m.id
               WHERE ec.event_id=? ORDER BY f.id IS NULL, f.id""",
            (event_id,)).fetchall()
        detections = {}
        for f in frames:
            if f["id"] is None:
                continue
            dets = self.conn.execute(
                "SELECT id, category, conf, bbox_json FROM detection WHERE frame_id=? "
                "AND model_run_id=(SELECT max(model_run_id) FROM frame_analysis "
                "WHERE frame_id=? AND stage='detect' AND state='done')",
                (f["id"], f["id"])).fetchall()
            detections[f["id"]] = dets
        captures = self.conn.execute(
            """SELECT c.captured_utc, c.captured_corrected_utc, c.timestamp_quality
               FROM event_capture ec JOIN capture c ON c.id=ec.capture_id
               WHERE ec.event_id=? ORDER BY c.id""", (event_id,)).fetchall()
        return {"event": e, "suggestions": suggestions, "frames": frames,
                "detections": detections, "captures": captures}

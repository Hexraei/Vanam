"""Signed session cookies and CSRF tokens for the local web app (section 10 step 8).

Sessions are HMAC-signed HttpOnly SameSite=Strict cookies keyed by a per-project secret stored
in app_setting; CSRF tokens are derived from the session token with the same secret.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from dataclasses import replace

from vanam.db.repo import connect
from vanam.project import DB_FILE, Project

SESSION_COOKIE = "vanam_session"
SESSION_TTL_S = 12 * 3600


class WebApp:
    def __init__(self, project: Project):
        # Own connection usable from the ASGI thread pool; create_app's middleware serializes
        # request handling so SQLite never sees concurrent use (D-038). self.project carries
        # this connection so helpers (users, review) stay in the web thread's connection too.
        self.conn = connect(project.root / DB_FILE, any_thread=True)
        self.project = replace(project, conn=self.conn)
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

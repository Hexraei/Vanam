"""Server-side sessions for the local web app (section 10 step 8, D-064).

A session has two random secrets. The id travels in an HttpOnly SameSite=Strict cookie. The token
does not: cookies ignore ports, so another program on 127.0.0.1 can receive the cookie. The token
is returned once, by the login route, and every write must send it back in a header.

Sessions live in memory only: signing out ends one for good, and a restart signs everybody out.
"""

from __future__ import annotations

import hmac
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from vanam.config import ConfigError
from vanam.db.repo import connect
from vanam.project import DB_FILE, Project

SESSION_COOKIE = "vanam_session"


@dataclass
class _Session:
    user_id: int
    token: str = field(repr=False)
    ends: datetime  # activity never moves this one
    idle_ends: datetime


class SessionStore:
    """Not locked: create_app's middleware handles one request at a time (D-038)."""

    def __init__(self, idle_minutes: int, max_hours: int) -> None:
        self._idle = timedelta(minutes=idle_minutes)
        self._max = timedelta(hours=max_hours)
        self._items: dict[str, _Session] = {}
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def create(self, user_id: int) -> tuple[str, str]:
        """Start a session; returns (cookie value, token)."""
        now = self.clock()
        self._items = {k: s for k, s in self._items.items() if not self._expired(s, now)}
        session_id, token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._items[session_id] = _Session(user_id, token, now + self._max, now + self._idle)
        return session_id, token

    @staticmethod
    def _expired(session: _Session, now: datetime) -> bool:
        return now >= session.ends or now >= session.idle_ends

    def user_id(self, session_id: str | None, *, touch: bool = True) -> int | None:
        """The signed-in user, or None when unknown or expired. Extends the idle limit unless
        touch is False."""
        session = self._items.get(session_id or "")
        if session is None:
            return None
        now = self.clock()
        if self._expired(session, now):
            self.end(session_id)
            return None
        if touch:
            session.idle_ends = now + self._idle
        return session.user_id

    def token_ok(self, session_id: str | None, supplied: str) -> bool:
        session = self._items.get(session_id or "")
        return session is not None and hmac.compare_digest(session.token.encode(),
                                                           supplied.encode())

    def end(self, session_id: str | None) -> None:
        self._items.pop(session_id or "", None)


class WebApp:
    def __init__(self, project: Project):
        idle, longest = project.config.session_idle_minutes, project.config.session_max_hours
        if idle is None or longest is None:
            line = "session_idle_minutes = 30" if idle is None else "session_max_hours = 12"
            raise ConfigError(
                f"{line.split()[0]} is not set. Add the line below under [app] in vanam.toml. "
                f"The number is a placeholder: agree the value with the division.\n  {line}")
        self.sessions = SessionStore(idle, longest)
        # Own connection usable from the ASGI thread pool; create_app's middleware serializes
        # request handling so SQLite never sees concurrent use (D-038). self.project carries
        # this connection so helpers (users, review) stay in the web thread's connection too.
        self.conn = connect(project.root / DB_FILE, any_thread=True)
        self.project = replace(project, conn=self.conn)

    def read_session(self, session_id: str | None, *, touch: bool = True) -> sqlite3.Row | None:
        """The session's user as the database has it now, so a role change applies at once."""
        user_id = self.sessions.user_id(session_id, touch=touch)
        if user_id is None:
            return None
        row: sqlite3.Row | None = self.conn.execute(
            "SELECT * FROM app_user WHERE id=?", (user_id,)).fetchone()
        return row

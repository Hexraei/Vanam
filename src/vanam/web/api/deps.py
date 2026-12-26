"""Request dependencies shared by every /api route: the current user, and the token on writes.

The WebApp (sessions, DB connection) is stored on ``app.state.web`` by create_app. State-changing
routes depend on ``require_csrf``: the ``X-Vanam-Token`` header must hold the session's token
(D-064). The guard header and Origin are checked earlier, for every write, in web/guards.py.
"""

from __future__ import annotations

import sqlite3

from fastapi import Depends, HTTPException, Request

from vanam.web.session import SESSION_COOKIE, WebApp

TOKEN_HEADER = "X-Vanam-Token"


def web_of(request: Request) -> WebApp:
    web: WebApp = request.app.state.web
    return web


def _signed_in(request: Request, *, touch: bool) -> sqlite3.Row:
    user = web_of(request).read_session(request.cookies.get(SESSION_COOKIE), touch=touch)
    if user is None:
        raise HTTPException(status_code=401, detail="log in required")
    return user


def require_user(request: Request) -> sqlite3.Row:
    return _signed_in(request, touch=True)


def require_user_passive(request: Request) -> sqlite3.Row:
    """For routes the page polls by itself: these do not count as activity, or an unattended
    screen would never reach the idle limit."""
    return _signed_in(request, touch=False)


def require_csrf(request: Request, user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    supplied = request.headers.get(TOKEN_HEADER, "")
    if not web_of(request).sessions.token_ok(request.cookies.get(SESSION_COOKIE), supplied):
        raise HTTPException(status_code=403, detail="forbidden")
    return user


def user_json(user: sqlite3.Row) -> dict:
    return {"id": user["id"], "name": user["name"], "role": user["role"]}

"""Request dependencies shared by every /api route: current user, login and CSRF guards.

The WebApp (session secret, DB connection) is stored on ``app.state.web`` by create_app.
State-changing routes depend on ``require_csrf``: the ``X-CSRF-Token`` header must match the
token derived from the session cookie, and a browser Origin header must match Host.
"""

from __future__ import annotations

import sqlite3

from fastapi import Depends, HTTPException, Request

from vanam.web.session import SESSION_COOKIE, WebApp

CSRF_HEADER = "X-CSRF-Token"


def web_of(request: Request) -> WebApp:
    web: WebApp = request.app.state.web
    return web


def get_user(request: Request) -> sqlite3.Row | None:
    return web_of(request).read_session(request.cookies.get(SESSION_COOKIE))


def require_user(request: Request) -> sqlite3.Row:
    user = get_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="log in required")
    return user


def origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True  # non-browser client; the CSRF token is still required
    scheme, _, rest = origin.partition("://")
    return scheme in ("http", "https") and rest == request.headers.get("host", "")


def require_csrf(request: Request, user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:  # noqa: B008
    token = request.cookies.get(SESSION_COOKIE, "")
    supplied = request.headers.get(CSRF_HEADER, "")
    if not origin_ok(request) or not web_of(request).check_csrf(token, supplied):
        raise HTTPException(status_code=403, detail="forbidden")
    return user


def user_json(user: sqlite3.Row) -> dict:
    return {"id": user["id"], "name": user["name"], "role": user["role"]}

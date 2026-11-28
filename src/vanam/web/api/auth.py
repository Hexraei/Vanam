"""Session routes: log in, log out, and read the current session with its CSRF token."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from vanam.users import AuthError, authenticate
from vanam.web.api.deps import require_csrf, require_user, user_json, web_of
from vanam.web.session import SESSION_COOKIE

router = APIRouter()


class LoginBody(BaseModel):
    name: str
    password: str


@router.post("/login")
def login(body: LoginBody, request: Request) -> Response:
    web = web_of(request)
    try:
        user = authenticate(web.project, body.name.strip(), body.password)
    except AuthError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    token = web.make_session(user.id)
    row = web.conn.execute("SELECT * FROM app_user WHERE id=?", (user.id,)).fetchone()
    resp = JSONResponse({"user": user_json(row), "csrf": web.csrf_token(token)})
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict")
    return resp


@router.post("/logout", status_code=204)
def logout(_user: sqlite3.Row = Depends(require_csrf)) -> Response:  # noqa: B008
    resp = Response(status_code=204)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.get("/session")
def session(request: Request, user: sqlite3.Row = Depends(require_user)) -> dict:  # noqa: B008
    token = request.cookies.get(SESSION_COOKIE, "")
    return {"user": user_json(user), "csrf": web_of(request).csrf_token(token)}

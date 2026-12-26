"""Session routes: log in, log out, and read the current session."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from vanam.users import AccountLocked, AuthError, authenticate
from vanam.web.api.deps import require_csrf, require_user_passive, user_json, web_of
from vanam.web.session import SESSION_COOKIE

router = APIRouter()


BAD_LOGIN = "invalid user name or password"


class LoginBody(BaseModel):
    name: str
    password: str


@router.post("/login")
def login(body: LoginBody, request: Request) -> Response:
    web = web_of(request)
    try:
        user = authenticate(web.project, body.name.strip(), body.password)
    except AccountLocked:  # same words as a wrong password: no way to probe which names exist
        return JSONResponse({"error": BAD_LOGIN}, status_code=403)
    except AuthError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    web.sessions.end(request.cookies.get(SESSION_COOKIE))  # the one this sign-in replaces
    session_id, token = web.sessions.create(user.id)
    row = web.conn.execute("SELECT * FROM app_user WHERE id=?", (user.id,)).fetchone()
    resp = JSONResponse({"user": user_json(row), "token": token})
    resp.set_cookie(SESSION_COOKIE, session_id, httponly=True, samesite="strict")
    return resp


@router.post("/logout", status_code=204)
def logout(request: Request,
           _user: sqlite3.Row = Depends(require_csrf)) -> Response:  # noqa: B008
    web_of(request).sessions.end(request.cookies.get(SESSION_COOKIE))
    resp = Response(status_code=204)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.get("/session")
def session(user: sqlite3.Row = Depends(require_user_passive)) -> dict:  # noqa: B008
    return {"user": user_json(user)}

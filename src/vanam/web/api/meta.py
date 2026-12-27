"""Meta routes: status for the app shell, UI message catalogues, and the per-user UI language."""

from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from vanam.models.registry import models_missing_message
from vanam.review import queue_ids
from vanam.web.api.deps import require_csrf, require_user_passive, web_of
from vanam.web.i18n import catalog

router = APIRouter()

SUPPORTED_LANGS = ("en", "ta")


class LangBody(BaseModel):
    lang: Literal["en", "ta"]


def _is_mock(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM model_run WHERE is_mock=1 LIMIT 1").fetchone() is not None


@router.get("/mock")
def mock(request: Request) -> dict:
    """Public: lets the login page show the mock-output strip too."""
    return {"mock": _is_mock(web_of(request).conn)}


@router.get("/status")
def status(request: Request,
           user: sqlite3.Row = Depends(require_user_passive)) -> dict:  # noqa: B008
    web = web_of(request)
    return {
        "mock": _is_mock(web.conn),
        "models_missing": models_missing_message(web.project) is not None,
        "pending": len(queue_ids(web.project, role=user["role"])),
        "user": {"id": user["id"], "name": user["name"], "role": user["role"],
                 "ui_lang": user["ui_lang"]},
    }


@router.get("/i18n/{lang}")
def i18n(lang: str) -> dict:
    if lang not in SUPPORTED_LANGS:
        raise HTTPException(status_code=404, detail="unknown language")
    return {"messages": catalog(lang), "ta_reviewed": False}


@router.put("/me/lang", status_code=204)
def put_lang(body: LangBody, request: Request,
             user: sqlite3.Row = Depends(require_csrf)) -> Response:  # noqa: B008
    web = web_of(request)
    with web.conn:
        web.conn.execute("UPDATE app_user SET ui_lang=? WHERE id=?", (body.lang, user["id"]))
    return Response(status_code=204)

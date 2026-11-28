"""JSON API for the React app, mounted under /api (D-053)."""

from __future__ import annotations

from fastapi import APIRouter

from vanam.web.api import auth


def build_api() -> APIRouter:
    router = APIRouter(prefix="/api")
    router.include_router(auth.router)
    return router

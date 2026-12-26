"""JSON API for the React app, mounted under /api (D-053)."""

from __future__ import annotations

from fastapi import APIRouter

from vanam.web.api import auth, imports, media, meta, model_checks, review, species, triage


def build_api() -> APIRouter:
    router = APIRouter(prefix="/api")
    router.include_router(auth.router)
    router.include_router(meta.router)
    router.include_router(review.router)
    router.include_router(media.router)
    router.include_router(species.router)
    router.include_router(triage.router)
    router.include_router(imports.router)
    router.include_router(model_checks.router)
    return router

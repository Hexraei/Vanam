"""JSON API for the React app, mounted under /api (D-053)."""

from __future__ import annotations

from fastapi import APIRouter

from vanam.web.api import (
    archive,
    auth,
    home,
    import_actions,
    imports,
    media,
    meta,
    model_checks,
    notices,
    reports,
    review,
    species,
    triage,
    visits,
)


def build_api() -> APIRouter:
    router = APIRouter(prefix="/api")
    router.include_router(auth.router)
    router.include_router(meta.router)
    router.include_router(review.router)
    router.include_router(media.router)
    router.include_router(species.router)
    router.include_router(triage.router)
    router.include_router(imports.router)
    router.include_router(notices.router)
    router.include_router(home.router)
    router.include_router(import_actions.router)
    router.include_router(model_checks.router)
    router.include_router(visits.router)
    router.include_router(archive.router)
    router.include_router(reports.router)
    return router

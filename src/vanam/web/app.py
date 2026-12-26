"""FastAPI app: the JSON API under /api and the built React frontend (D-053).

Security (section 10 step 8): every /api route except login and the i18n catalogue requires
a session; sessions live on the server, named by an HttpOnly SameSite=Strict cookie;
state-changing requests need X-Vanam-Token, X-Vanam-Request and a matching Origin; passwords
are scrypt via vanam.users with lockout; frames and thumbnails are served only through role-
and restriction-checked routes.
Runs fully offline: the frontend is bundled, no external assets.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse

from vanam.jobs import recover_jobs, run_next
from vanam.project import Project, open_project
from vanam.web.api import build_api
from vanam.web.guards import install_guards
from vanam.web.session import WebApp


def _start_import_worker(root: Path, *, poll_s: float = 1.0) -> Callable[[], None]:
    """Background thread that runs queued imports. Opens its own project connection (WAL
    allows readers/writers on separate connections); every step is safe to repeat, so
    recover_jobs re-queues anything a stopped server left 'running'."""
    stop = threading.Event()

    def loop() -> None:
        project = open_project(root)
        try:
            recover_jobs(project, actor="worker")
            while not stop.is_set():
                try:
                    ran = run_next(project, actor="worker")
                except Exception:  # noqa: BLE001 - keep serving; the job stays queued
                    ran = None
                stop.wait(0.1 if ran else poll_s)
        finally:
            project.close()

    threading.Thread(target=loop, name="vanam-import-worker", daemon=True).start()
    return stop.set


def create_app(project: Project, static_dir: Path | None = None, *, port: int,
               with_import_worker: bool = True) -> FastAPI:
    """``port`` is the port the app is served on; only requests addressed to it are answered."""
    static = static_dir if static_dir is not None else Path(__file__).parent / "static"
    web = WebApp(project)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stop = _start_import_worker(project.root) if with_import_worker else None
        yield
        if stop is not None:
            stop()

    app = FastAPI(title="Vanam review", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.web = web
    app.include_router(build_api())

    # Serialize request handling so the shared SQLite connection is never used concurrently
    # (D-038). An asyncio lock, not a threading lock: the middleware runs on the single event-loop
    # thread, where a re-entrant threading lock would let every request straight through.
    gate = asyncio.Lock()

    @app.middleware("http")
    async def serialize(request, call_next):
        async with gate:
            return await call_next(request)

    install_guards(app, port)

    @app.get("/{full_path:path}", response_model=None)
    async def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        index = static / "index.html"
        if not index.is_file():
            return PlainTextResponse(
                'Frontend not built: run "npm --prefix frontend run build".', status_code=503)
        if full_path.startswith("assets/"):
            assets_root = (static / "assets").resolve()
            target = (static / full_path).resolve()
            if not target.is_relative_to(assets_root) or not target.is_file():
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            return FileResponse(target)
        return HTMLResponse(index.read_text(encoding="utf-8"),
                            headers={"Cache-Control": "no-cache"})

    return app

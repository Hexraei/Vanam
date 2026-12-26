"""Checks on every request, before any route runs, and headers on every response (D-062 to D-064).

The app is for this computer only. A web page elsewhere can still make the browser send requests
to 127.0.0.1, and a name such as evil.example can be pointed at 127.0.0.1 (DNS rebinding), so
only requests addressed to the app's own host and port are answered.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

log = logging.getLogger("vanam.web")

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
GUARD_HEADER = "X-Vanam-Request"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'self'; "
                               "frame-ancestors 'none'; object-src 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _refuse(status: int, detail: str) -> Response:
    return JSONResponse({"detail": detail}, status_code=status)


def _refuse_write(request: Request, host: str) -> Response | None:
    """The cross-site checks on a state-changing request; None when it may go on. The page's
    own code sends the guard header; a form or image on another site cannot."""
    headers = request.headers
    if headers.get(GUARD_HEADER) != "1":
        return _refuse(403, f"missing {GUARD_HEADER} header")
    origins, sites = headers.getlist("origin"), headers.getlist("sec-fetch-site")
    if origins and origins != [f"http://{host}"]:
        return _refuse(403, "request origin is not allowed")
    if sites and sites not in (["same-origin"], ["none"]):
        return _refuse(403, "cross-site requests are not allowed")
    if not origins and sites != ["same-origin"]:
        return _refuse(403, "the request does not state its origin")
    return None


def install_guards(app: FastAPI, port: int) -> None:
    """Call after every other middleware is added, so that this one runs first."""
    allowed_hosts = {f"{h}:{port}" for h in LOOPBACK_HOSTS}
    if port == 80:  # browsers leave the default port out
        allowed_hosts |= set(LOOPBACK_HOSTS)

    @app.middleware("http")
    async def guard(request: Request,
                    call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        hosts = request.headers.getlist("host")
        response: Response | None = None
        if len(hosts) != 1 or hosts[0] not in allowed_hosts:
            response = _refuse(400, "request host is not allowed")
        elif request.method not in SAFE_METHODS:
            response = _refuse_write(request, hosts[0])
        if response is None:
            try:
                response = await call_next(request)
            except Exception:
                log.exception("unhandled error on %s %s", request.method, request.url.path)
                response = _refuse(500, "something went wrong")
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api") \
                and "no-store" not in response.headers.get("cache-control", ""):
            response.headers["Cache-Control"] = "no-store"
        return response

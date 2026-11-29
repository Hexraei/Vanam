"""Requests must never use the shared SQLite connection at the same time (D-038).

The SPA fires several requests at once (status poll, event prefetch, thumbnails); the old
middleware's RLock was re-entrant on the event-loop thread and serialized nothing."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

import vanam.web.api.review as review_api
from vanam.web.app import create_app


def test_concurrent_requests_are_serialized(webenv, monkeypatch):
    project, _ = webenv
    # As a context manager the client keeps ONE event loop thread, like uvicorn.
    with TestClient(create_app(project)) as client:
        client.post("/api/login", json={"name": "rani", "password": "rani-password-1"})
        _run_concurrently(client, monkeypatch)


def _run_concurrently(client, monkeypatch):
    inside = 0
    peak = 0
    guard = threading.Lock()
    real = review_api.queue_events

    def slow_queue(*args, **kwargs):
        nonlocal inside, peak
        with guard:
            inside += 1
            peak = max(peak, inside)
        time.sleep(0.05)
        try:
            return real(*args, **kwargs)
        finally:
            with guard:
                inside -= 1

    monkeypatch.setattr(review_api, "queue_events", slow_queue)
    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda _: client.get("/api/queue").status_code, range(6)))
    assert codes == [200] * 6
    assert peak == 1

"""Crawl EVERY GET route under /api as a ranger and prove no restricted data comes back.

Routes are enumerated from the app itself, so a route added later is crawled automatically;
a new path parameter name fails the test until it is classified here. Restricted = an event
with a person or vehicle (or a restricted capture) and everything hanging off it.
"""
from __future__ import annotations

import itertools
import re

import pytest

from vanam.review import event_is_restricted, record_review
from vanam.second_review import draw_sample

# Path parameter name -> which restricted id set feeds it.
PARAM_KIND = {"event_id": "event", "frame_id": "frame", "lang": None, "full_path": None,
              "job_id": None, "batch_id": None, "report_id": None, "name": None}
# Query variants worth crawling per route (others get the bare route only).
QUERY_VARIANTS = {
    "/api/queue": ["", "?state=pending", "?state=skipped", "?state=second_review"],
    "/api/events/{event_id}": ["", "?mode=second_review"],
    "/api/species": ["?q=a", "?q=homo"],
    "/api/triage/events": ["?kind=empty", "?kind=species&label=deer",
                           "?kind=species&label=homo sapiens"],
    "/api/visits": ["?batch_id=1", "?batch_id=1&limit=1&offset=1"],
}
EVENT_KEYS = {"event_id", "next_event_id"}
FRAME_KEYS = {"thumb_frame_id", "frame_id"}


def restricted_ids(project):
    conn = project.conn
    events = {r[0] for r in conn.execute("SELECT id FROM event")
              if event_is_restricted(conn, r[0])}
    frames = {r[0] for r in conn.execute(
        "SELECT DISTINCT f.id FROM frame f JOIN capture c ON c.media_id=f.media_id "
        "JOIN event_capture ec ON ec.capture_id=c.id WHERE ec.event_id IN "
        f"({','.join('?' * len(events))})", tuple(events))}
    return events, frames


def leaks(node, events, frames, path="$"):
    """Every place in a JSON value where a restricted event or frame id appears."""
    found = []
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{path}.{k}"
            if k in EVENT_KEYS and v in events:
                found.append(here)
            if k in FRAME_KEYS and v in frames:
                found.append(here)
            if k == "frames" and isinstance(v, list):
                found += [f"{here}[{i}]" for i, f in enumerate(v)
                          if isinstance(f, dict) and f.get("id") in frames]
            found += leaks(v, events, frames, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found += leaks(v, events, frames, f"{path}[{i}]")
    return found


class Found:
    """A GET route: full path and its path-parameter names."""

    def __init__(self, path):
        self.path = path
        self.param_convertors = re.findall(r"{(\w+)", path)


def get_routes(app):
    """Every GET route under /api, from the app's own (public) OpenAPI description, so
    nesting and mounting details of the framework do not matter."""
    paths = app.openapi()["paths"]
    return [Found(path) for path, ops in paths.items()
            if "get" in ops and path.startswith("/api")]


MUST_CRAWL = {"/api/status", "/api/queue", "/api/events/{event_id}", "/api/frames/{frame_id}",
              "/api/frames/{frame_id}/thumb", "/api/species", "/api/triage",
              "/api/triage/events", "/api/queue/cameras",
              "/api/visits/batches", "/api/visits", "/api/visits/{event_id}"}


def crawl(client, app, events, frames):
    problems = []
    routes = get_routes(app)
    missing = MUST_CRAWL - {r.path for r in routes}
    assert not missing, f"crawler did not find {missing}: it would pass vacuously"
    for route in routes:
        names = [n for n in route.param_convertors]
        unknown = [n for n in names if n not in PARAM_KIND]
        assert not unknown, f"classify path params {unknown} of {route.path} in PARAM_KIND"
        pools = []
        for n in names:
            kind = PARAM_KIND[n]
            pools.append(sorted(events) if kind == "event" else sorted(frames)
                         if kind == "frame" else ["en"])
        for values in itertools.product(*pools):
            path = route.path
            for n, v in zip(names, values, strict=True):
                path = path.replace("{" + n + "}", str(v))
            for q in QUERY_VARIANTS.get(route.path, [""]):
                resp = client.get(path + q)
                if names and any(PARAM_KIND[n] for n in names):
                    # Addressing restricted data directly must be refused outright.
                    if resp.status_code not in (403, 404):
                        problems.append(f"{path}{q} -> {resp.status_code}")
                    continue
                if resp.headers.get("content-type", "").startswith("application/json"):
                    problems += [f"{path}{q}: {p}"
                                 for p in leaks(resp.json(), events, frames)]
    return problems


def uid(project, name):
    return project.conn.execute("SELECT id FROM app_user WHERE name=?", (name,)).fetchone()[0]


@pytest.fixture
def ranger(webenv):
    project, client = webenv
    client.post("/api/login", json={"name": "rani", "password": "rani-password-1"})
    events, frames = restricted_ids(project)
    assert events and frames, "fixture must contain restricted data to be meaningful"
    return project, client, events, frames


def test_ranger_crawl_with_restricted_pending(ranger):
    project, client, events, frames = ranger
    assert crawl(client, client.app, events, frames) == []
    pending = client.get("/api/status").json()["pending"]
    assert pending == len(client.get("/api/queue").json())


def test_ranger_crawl_with_restricted_skipped_and_sampled(ranger):
    project, client, events, frames = ranger
    perumal = uid(project, "perumal")
    restricted = sorted(events)[0]
    record_review(project, restricted, "skip", user_id=perumal)
    assert crawl(client, client.app, events, frames) == []
    record_review(project, restricted, "correct", user_id=perumal, labels=["homo sapiens"])
    draw_sample(project, size=10, seed=3, user_id=perumal)
    assert crawl(client, client.app, events, frames) == []


def test_crawl_detects_a_leak(ranger):
    """The crawler itself must catch a leak, or a green run means nothing."""
    project, client, events, frames = ranger
    fake = {"rows": [{"event_id": sorted(events)[0], "thumb_frame_id": sorted(frames)[0]}],
            "frames": [{"id": sorted(frames)[0]}]}
    assert len(leaks(fake, events, frames)) == 3

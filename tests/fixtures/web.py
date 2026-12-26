"""Test clients for the web app: the served address, and the headers every write needs."""
from __future__ import annotations

from fastapi.testclient import TestClient

from vanam.project import Project
from vanam.web.app import create_app

PORT = 8090
BASE_URL = f"http://127.0.0.1:{PORT}"


def make_client(project: Project, **options) -> TestClient:
    """A client that behaves like the app's own page: right Host, Origin and guard header."""
    return client_for(create_app(project, port=PORT, **options))


def client_for(app) -> TestClient:
    return TestClient(app, base_url=BASE_URL,
                      headers={"Origin": BASE_URL, "X-Vanam-Request": "1"})

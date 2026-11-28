from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fixtures.make_fixtures import Card, build_card

from vanam.project import Project, init_project, open_project


class SimulatedCrash(BaseException):  # noqa: N818 - mimics a killed process
    """Raised from a fault seam. BaseException so no per-file `except Exception` catches it."""


@pytest.fixture
def project(tmp_path) -> Project:
    root = init_project(tmp_path / "project", name="Test Division")
    proj = open_project(root)
    yield proj
    proj.close()


@pytest.fixture
def card(tmp_path) -> Card:
    return build_card(tmp_path / "card_a", seed=1)


@pytest.fixture
def make_card(tmp_path):
    def _make(name: str, seed: int, n_images: int = 30) -> Card:
        return build_card(tmp_path / name, seed=seed, n_images=n_images)
    return _make


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root: Path) -> dict[str, tuple[str, int, int]]:
    """Hash, size and mtime of every file under root (to prove the source is untouched)."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            st = p.stat()
            out[p.relative_to(root).as_posix()] = (sha256(p), st.st_size, st.st_mtime_ns)
    return out

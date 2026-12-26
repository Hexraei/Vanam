"""Throwaway demo project for Playwright: fixture card -> mock analysis -> events -> serve.

Development only. It uses the mock models and accepts the placeholder thresholds; nothing it
produces is a field result. Run: uv run python scripts/e2e_server.py [--port 8091]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

USERS = (("rani", "ranger"), ("perumal", "protection"), ("oviya", "range_officer"))


def build(workdir: Path):  # noqa: ANN202 - returns (Project, second card root)
    from fixtures.make_fixtures import build_card

    from vanam.analyze import analyze
    from vanam.cameras import add_camera
    from vanam.config import load_config
    from vanam.events.fusion import fuse_events
    from vanam.events.grouping import group_events
    from vanam.ingest.run import ingest
    from vanam.project import init_project, open_project
    from vanam.users import add_user

    root = init_project(workdir / "project", name="E2E Demo")
    toml = root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "# event_gap_seconds = 300", "event_gap_seconds = 30").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project = open_project(root)
    # Placeholder session limits; the second card is imported from inside workdir.
    project.config = replace(load_config(root), session_idle_minutes=30, session_max_hours=12,
                             import_roots=(workdir,))
    add_camera(project, "CAM-01", "Demo camera")
    card = build_card(workdir / "card", seed=1)
    ingest(project, card.root, camera="CAM-01", actor="e2e")
    analyze(project, actor="e2e")
    fuse_events(project, group_events(project, actor="e2e").run_id)
    for name, role in USERS:
        add_user(project, name, role, f"{name}-password-1", actor="e2e")
    # A second card, left on disk un-ingested, for the import spec to submit through the UI.
    card2 = build_card(workdir / "card2", seed=2, n_images=12)
    return project, card2.root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8091)
    args = parser.parse_args()

    import uvicorn

    from vanam.web.app import create_app

    with tempfile.TemporaryDirectory(prefix="vanam-e2e-") as tmp:
        project, card2 = build(Path(tmp))
        # The import spec reads the throwaway card's path from here (gitignored).
        (ROOT / "frontend" / "e2e" / ".card2-path").write_text(str(card2), encoding="utf-8")
        try:
            uvicorn.run(create_app(project, port=args.port), host="127.0.0.1", port=args.port,
                        log_level="warning")
        finally:
            project.close()


if __name__ == "__main__":
    main()

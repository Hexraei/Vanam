"""Build a TEST-ONLY Vanam project with detection events for the web app's review tests.

Usage: python tests/fixtures/make_review_project.py <dir>

*** TEST-ONLY SYNTHETIC DATA, like make_app_project.py: invented pictures and passwords, mock
*** models and placeholder thresholds. Nothing here is a field result.

One generated card is imported, analysed with the mock models and grouped into detection events.
Refuses an existing project. Prints the credentials on stdout, one per line, label first.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from fixtures.make_app_project import USERS as APP_USERS  # noqa: E402
from fixtures.make_app_project import _configure  # noqa: E402

USERS = {**APP_USERS, "officer_": ("officer", "range_officer", "e2e-only-officer-password-1")}


def build(root: Path) -> None:
    from fixtures.make_fixtures import build_card
    from vanam.analyze import analyze
    from vanam.cameras import add_camera
    from vanam.events.fusion import fuse_events
    from vanam.events.grouping import group_events
    from vanam.ingest.run import ingest
    from vanam.project import init_project, open_project
    from vanam.users import add_user

    init_project(root, name="E2E Review Division", mock=True)
    _configure(root, None)
    project = open_project(root)
    try:
        for name, role, password in USERS.values():
            add_user(project, name, role, password, actor="e2e")
        add_camera(project, "CAM-01", "Nullah crossing", actor="e2e")
        with tempfile.TemporaryDirectory(prefix="vanam-review-card-") as tmp:
            card = build_card(Path(tmp) / "card", seed=1)
            ingest(project, card.root, camera="CAM-01", actor="e2e")
        analyze(project, actor="e2e")
        fuse_events(project, group_events(project, actor="e2e").run_id)
    finally:
        project.close()


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: make_review_project.py <dir>", file=sys.stderr)
        return 2
    build(Path(argv[1]).resolve())
    for prefix, (name, _role, password) in USERS.items():
        print(f"{prefix}username: {name}")
        print(f"{prefix}password: {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

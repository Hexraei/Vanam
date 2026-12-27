"""Build a TEST-ONLY Vanam project for the web app's offline end-to-end tests.

Usage: python tests/fixtures/make_app_project.py <dir> [<cards_dir>]

*** TEST-ONLY SYNTHETIC DATA. The cameras, pictures and passwords below are invented for tests
*** and must never be used for, or mixed with, real project data. Analysis uses the mock models
*** and accepts the placeholder thresholds: nothing here is a field result.

Refuses an existing project. With <cards_dir> it also builds SD-card folders and lists that
folder in ``[app] import_roots``, and an empty throwaway folder ``backup-root`` (next to it, with
a folder ``second-disk`` inside) in ``[app] backup_roots``, for a second copy. Prints the
credentials on stdout, one per line, label first.
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

# TEST-ONLY constant credentials; never used anywhere else.
USERS = {
    "": ("admin", "admin", "e2e-only-test-password-1"),
    "ranger_": ("ranger", "ranger", "e2e-only-ranger-password-1"),
    "protection_": ("protector", "protection", "e2e-only-protection-password-1"),
    "officer_": ("officer", "range_officer", "e2e-only-officer-password-1"),
}
# TEST-ONLY cards of good pictures (name -> how many). One card per browser test, so that every
# test imports a card nobody has imported before.
CARDS = {"card-verify": 6, "card-locked": 8, "card-tabs": 1500, "card-expiry": 400,
         "card-stop": 1500, "card-recheck": 6, "card-backup": 6, "card-ack": 8,
         "card-archive": 12}
# Copied but not prepared: the photo times (seconds) of the card for the Visits page.
VISITS_LABEL = "visits-card"
VISITS_TIMES = (0, 4, 8, 300, 305, 900, 1500, 1503, 1506, 2400)
# A card with damaged files, copies and files that are no photos.
MIXED_CARD = "card-mixed"

SETTINGS = {
    "# event_gap_seconds = 300": "event_gap_seconds = 30",
    "placeholder_thresholds_accepted = false": "placeholder_thresholds_accepted = true",
    "# session_idle_minutes = 30": "session_idle_minutes = 30",
    "# session_max_hours = 12": "session_max_hours = 12",
    'classify_input = "frame"': 'classify_input = "crop"',  # the mock labels the fixtures expect
    "[archive]\n": "[archive]\naudit_sample_photos = 2\n",  # TEST-ONLY value
}


def _clean_card(root: Path, seed: int, n_images: int) -> None:
    from fixtures.make_fixtures import jpeg_bytes

    folder = root / "DCIM" / "100MEDIA"
    folder.mkdir(parents=True)
    start = datetime(2026, 3, 1, 18, 0, 0)
    for i in range(n_images):
        (folder / f"IMG_{i + 1:04d}.JPG").write_bytes(
            jpeg_bytes(seed * 1000 + i, when=start + timedelta(seconds=40 * i)))


def backup_root(cards: Path) -> Path:
    """The throwaway folder a second copy may go to: next to the cards, outside the project."""
    return cards.parent / "backup-root"


def _visits_card(root: Path) -> None:
    # Dated before the first card, so that "the most recent day with photos" (Home) stays that card.
    from fixtures.make_fixtures import jpeg_bytes

    folder = root / "DCIM" / "100MEDIA"
    folder.mkdir(parents=True)
    start = datetime(2026, 2, 28, 6, 0, 0)
    for i, seconds in enumerate(VISITS_TIMES):
        (folder / f"IMG_{i + 1:04d}.JPG").write_bytes(
            jpeg_bytes(70_000 + i, when=start + timedelta(seconds=seconds), size=(640, 480)))


def _configure(root: Path, cards: Path | None) -> None:
    toml = root / "vanam.toml"
    text = toml.read_text(encoding="utf-8")
    for old, new in SETTINGS.items():
        if old not in text:
            raise SystemExit(f"the project template no longer has {old!r}")
        text = text.replace(old, new, 1)
    if cards is not None:
        backup = backup_root(cards)
        text = text.replace(
            "[app]\n", f"[app]\nimport_roots = [{json.dumps(str(cards))}]\n"
            f"backup_roots = [{json.dumps(str(backup))}]\n", 1)
    toml.write_text(text, encoding="utf-8")


def build(root: Path, cards: Path | None = None) -> None:
    from fixtures.make_fixtures import build_card
    from vanam.analyze import analyze
    from vanam.cameras import add_camera
    from vanam.events.fusion import fuse_events
    from vanam.events.grouping import group_events
    from vanam.ingest.run import ingest
    from vanam.project import init_project, open_project
    from vanam.users import add_user

    init_project(root, name="E2E Test Division", mock=True)
    if cards is not None:
        cards.mkdir(parents=True, exist_ok=True)
        for seed, (name, count) in enumerate(CARDS.items(), start=1):
            _clean_card(cards / name, seed, count)
        build_card(cards / MIXED_CARD, seed=50, n_images=6)
        (backup_root(cards) / "second-disk").mkdir(parents=True)
    _configure(root, cards)
    project = open_project(root)
    try:
        for name, role, password in USERS.values():
            add_user(project, name, role, password, actor="e2e")
        add_camera(project, "CAM-01", "Nullah crossing", actor="e2e")
        # One mock analysis, so the app shows its MOCK banner from the start.
        with tempfile.TemporaryDirectory(prefix="vanam-first-card-") as tmp:
            _clean_card(Path(tmp) / "card", 60, 2)
            ingest(project, Path(tmp) / "card", camera="CAM-01", actor="e2e")
            analyze(project, actor="e2e")
            # Events, so that Home has something to count.
            fuse_events(project, group_events(project, actor="e2e").run_id)
            # The Visits card is copied last and stays unprepared: no analysis, no events.
            _visits_card(Path(tmp) / "visits")
            ingest(project, Path(tmp) / "visits", camera="CAM-01", label=VISITS_LABEL, actor="e2e")
    finally:
        project.close()


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print("usage: make_app_project.py <dir> [<cards_dir>]", file=sys.stderr)
        return 2
    build(Path(argv[1]).resolve(), *(Path(a).resolve() for a in argv[2:]))
    for prefix, (name, _role, password) in USERS.items():
        print(f"{prefix}username: {name}")
        print(f"{prefix}password: {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""TEST-ONLY: turn a project of tests/fixtures/make_app_project.py into one that can be reported on.

Usage: python web/e2e/real_results.py <project_dir> <cards_dir>

Main refuses to report mock results, and no real model runs in a test. So this imports a second
card, analyses it with the mock models, groups it, saves two decisions and then marks that import as
partial and the mock runs as real. The project is thrown away; its numbers mean nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

from vanam.analyze import analyze
from vanam.cameras import add_camera
from vanam.events.fusion import fuse_events
from vanam.events.grouping import group_events
from vanam.ingest.run import ingest
from vanam.project import open_project
from vanam.review import record_review


def main(root: Path, cards: Path) -> None:
    project = open_project(root)
    try:
        # The range officer comes from tests/fixtures/make_app_project.py.
        add_camera(project, "CAM-02", "Salt lick", actor="e2e")
        ingest(project, cards / "card-mixed", camera="CAM-02", actor="e2e")
        mixed = project.conn.execute("SELECT max(id) FROM import_batch").fetchone()[0]
        analyze(project, actor="e2e")
        fuse_events(project, group_events(project).run_id)
        first, second = [r[0] for r in project.conn.execute(
            "SELECT DISTINCT e.id FROM event e JOIN event_capture ec ON ec.event_id=e.id "
            "JOIN capture c ON c.id=ec.capture_id WHERE c.batch_id=1 AND e.grouping_run_id="
            "(SELECT id FROM grouping_run WHERE status='active') ORDER BY e.id LIMIT 2")]
        record_review(project, first, "correct", user_id=1, labels=["Sambar"])
        record_review(project, second, "mark_empty", user_id=1)
        project.conn.execute("UPDATE import_batch SET status='partial' WHERE id=?", (mixed,))
        project.conn.execute("UPDATE model_run SET is_mock=0")
    finally:
        project.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

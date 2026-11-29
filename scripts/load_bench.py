"""Time the review API on a large synthetic card (development only; mock data, not results).

Builds the e2e demo project, adds N synthetic events (default 20 000) straight into the
database, then times the requests a reviewer makes on every event: queue, status, open,
decide. Run: uv run python scripts/load_bench.py [--events 20000] [--repeat 5]
"""

from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))


def add_events(project, n: int) -> None:
    from vanam.timeutil import now_utc

    conn = project.conn
    run = conn.execute("SELECT id FROM grouping_run WHERE status='active'").fetchone()[0]
    model_run = conn.execute("SELECT id FROM model_run LIMIT 1").fetchone()[0]
    cam = conn.execute("SELECT id FROM camera LIMIT 1").fetchone()[0]
    batch = conn.execute("SELECT id FROM import_batch LIMIT 1").fetchone()[0]
    labels = ["axis axis", "sus scrofa", "rusa unicolor", "elephas maximus", "bos gaurus"]
    now = now_utc()
    with conn:
        for i in range(n):
            start = f"2026-04-{1 + i // 1440 % 28:02d}T{i // 60 % 24:02d}:{i % 60:02d}:00+00:00"
            media = conn.execute(
                "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
                "VALUES (lower(hex(randomblob(32))), 'image', 10, 'originals/x.jpg', ?)",
                (now,)).lastrowid
            conn.execute("INSERT INTO frame(media_id) VALUES (?)", (media,))
            cap = conn.execute(
                "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
                "captured_utc, timestamp_quality, was_duplicate_content, state, restricted, "
                "created_at) VALUES (?, ?, ?, 'X.JPG', ?, 'exif', 0, 'imported', ?, ?)",
                (media, batch, cam, start, int(i % 50 == 0), now)).lastrowid
            eid = conn.execute(
                "INSERT INTO event(grouping_run_id, camera_id, start_utc, priority_class, "
                "has_person) VALUES (?, ?, ?, ?, ?)",
                (run, cam, start, ("protection", "uncertain", "normal", "low")[i % 4],
                 int(i % 25 == 0))).lastrowid
            conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES (?, ?)",
                         (eid, cap))
            for rank in (1, 2):
                conn.execute(
                    "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
                    "fused_score, rank, fusion_rule) VALUES (?, ?, ?, 'bench', ?, ?, 'bench')",
                    (eid, model_run, labels[(i + rank) % len(labels)], 0.9 / rank, rank))


def timed(fn, repeat: int) -> float:
    runs = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        runs.append((time.perf_counter() - t) * 1000)
    return statistics.median(runs)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=20_000)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()

    from e2e_server import build
    from fastapi.testclient import TestClient

    from vanam.web.app import create_app

    with tempfile.TemporaryDirectory(prefix="vanam-bench-", ignore_cleanup_errors=True) as tmp:
        project = build(Path(tmp))
        t = time.perf_counter()
        add_events(project, args.events)
        total = project.conn.execute("SELECT count(*) FROM event").fetchone()[0]
        print(f"{total} events ({time.perf_counter() - t:.1f}s to insert)")
        with TestClient(create_app(project)) as client:
            csrf = client.post("/api/login", json={"name": "rani",
                                                   "password": "rani-password-1"}).json()["csrf"]
            h = {"X-CSRF-Token": csrf}
            queue = client.get("/api/queue").json()
            print(f"ranger queue rows: {len(queue)}")
            ids = iter(r["event_id"] for r in queue)
            rows = {
                "GET /api/queue": lambda: client.get("/api/queue"),
                "GET /api/status": lambda: client.get("/api/status"),
                "GET /api/events/{id}": lambda: client.get(f"/api/events/{queue[0]['event_id']}"),
                "POST decision (skip)": lambda: client.post(
                    f"/api/events/{next(ids)}/decision", headers=h, json={"kind": "skip"}),
                "GET /api/queue?state=skipped": lambda: client.get("/api/queue?state=skipped"),
            }
            for name, fn in rows.items():
                print(f"{name:32s} {timed(fn, args.repeat):8.1f} ms (median of {args.repeat})")
            client.app.state.web.conn.close()
        project.close()


if __name__ == "__main__":
    main()

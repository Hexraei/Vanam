"""Re-download the evaluation images listed in eval/MANIFEST.csv.

Images are stored under <root>/<species_slug>/<name>.jpg (default D:/vanam-eval-data/images).
Files that already exist (and match the manifest sha256) are left alone, so with a complete
local copy this script performs no network access at all.

Usage:  python scripts/fetch_eval_data.py [--root DIR] [--only slug,slug] [--verify]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_data as ed  # noqa: E402


def fetch_one(session: requests.Session, row: dict[str, str], dest: Path) -> str:
    """Download and normalise one image; returns 'ok', 'sha-mismatch' or 'failed'."""
    data = None
    for attempt in range(3):
        try:
            r = session.get(row["image_url"], timeout=60)
            if r.status_code == 200:
                data = r.content
                break
            if r.status_code in (403, 404, 410):
                break
        except requests.RequestException:
            pass
        time.sleep(1.5 * (attempt + 1))
    if data is None:
        return "failed"
    try:
        jpg, _w, _h = ed.process_image(data)
    except Exception:  # noqa: BLE001 - corrupt download
        return "failed"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(jpg)
    # Resizing depends on the Pillow build, so a different hash is a warning, not an error.
    return "ok" if ed.sha256_bytes(jpg) == row["sha256"] else "sha-mismatch"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ed.DEFAULT_IMAGE_ROOT)
    ap.add_argument("--manifest", type=Path, default=ed.MANIFEST)
    ap.add_argument("--only", default="", help="comma separated species slugs")
    ap.add_argument("--verify", action="store_true", help="hash existing files too")
    args = ap.parse_args()

    rows = ed.read_manifest(args.manifest)
    problems = ed.validate_rows(rows)
    if problems:
        print("manifest is invalid:", *problems[:10], sep="\n  ")
        return 2
    only = {s for s in args.only.split(",") if s}
    todo = []
    bad_existing = 0
    for row in rows:
        if only and row["species_slug"] not in only:
            continue
        dest = args.root / row["file"]
        if dest.exists():
            if args.verify and ed.sha256_bytes(dest.read_bytes()) != row["sha256"]:
                bad_existing += 1
                print("hash differs:", row["file"])
            continue
        todo.append((row, dest))
    if not todo:
        print(f"nothing to do: all images present under {args.root}")
        return 1 if bad_existing else 0

    session = requests.Session()
    session.headers["User-Agent"] = ed.USER_AGENT
    counts = {"ok": 0, "sha-mismatch": 0, "failed": 0}
    for i, (row, dest) in enumerate(todo, start=1):
        status = fetch_one(session, row, dest)
        counts[status] += 1
        if status != "ok":
            print(f"{status}: {row['file']} <- {row['image_url']}")
        if i % 50 == 0:
            print(f"{i}/{len(todo)}", flush=True)
        time.sleep(0.1)
    print(counts)
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())

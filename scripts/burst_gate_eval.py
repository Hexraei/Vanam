"""Check the burst reuse gate (burst_gate_v1, D-056) before turning it on. Read-only.

Two modes:

(a) Manifest mode, on labelled LILA-style data:
    uv run python -I scripts/burst_gate_eval.py --manifest data/manifest.csv --root data
    The CSV needs columns dataset, image_path, seq_id, frame_num, bbox_count (image_path is
    relative to --root; bbox_count may be empty when unknown). Each seq_id is one burst,
    ordered by frame_num. Reports how many frames the gate would keep away from the detector
    at each --z / --max-change, and how often a reused frame's ground-truth box count differs
    from its source frame's (a small proxy for "the copy would be wrong").

(b) Run comparison, on a Vanam project analysed twice over the same frames, once with the
    gate off and once with it on:
    uv run python -I scripts/burst_gate_eval.py --compare-runs --project PROJ \\
        --run-a 1 --run-b 2 [--conf 0.2]
    Reports per-frame agreement of animal/person/vehicle presence at --conf, and per-event
    agreement of a read-only recomputation of the fuse_v1 suggestions (same rule as
    events/fusion.py: detection conf x classification score per label, labels at or above
    fusion.suggest_min_score, person/vehicle at or above fusion.protection_conf).

Figures are for this data only. They are not validation of the gate on other footage, and
mode (a) does not involve any detector. Data files are treated as untrusted input: run with
python -I, and image paths that leave --root are refused.
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from vanam.burst_gate import change, load_fingerprint, plan_burst


def _inside(root: Path, rel: str) -> Path | None:
    p = (root / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        return None
    return p


def manifest_mode(manifest: Path, root: Path, zs: list[float], maxes: list[float],
                  show_pairs: int) -> int:
    root = root.resolve()
    seqs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    refused = 0
    with manifest.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            path = _inside(root, row["image_path"])
            if path is None:
                refused += 1
                continue
            raw = (row.get("bbox_count") or "").strip()
            seqs[row["seq_id"]].append({
                "path": str(path), "frame_num": int(row["frame_num"]),
                "dataset": row.get("dataset", ""),
                "boxes": int(float(raw)) if raw else None})
    total = sum(len(v) for v in seqs.values())
    followups = sum(len(v) - 1 for v in seqs.values())
    print(f"manifest: {manifest.name}  frames {total}  sequences {len(seqs)}  "
          f"follow-up frames {followups}" + (f"  refused paths {refused}" if refused else ""))
    load_s: list[float] = []
    change_s: list[float] = []
    unreadable = 0
    for z in zs:
        for mx in maxes:
            reused = 0
            by_ds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            pairs_known = 0
            disagree: list[tuple[str, str, int, int, float]] = []
            for frames in seqs.values():
                frames.sort(key=lambda r: r["frame_num"])
                cache: dict[int, Any] = {}

                def fp(i: int, frames: list[dict[str, Any]] = frames,
                       cache: dict[int, Any] = cache) -> Any:
                    if i not in cache:
                        t = time.perf_counter()
                        cache[i] = load_fingerprint(frames[i]["path"])
                        load_s.append(time.perf_counter() - t)
                    return cache[i]

                def timed_change(a: Any, b: Any, zz: float) -> float:
                    t = time.perf_counter()
                    v = change(a, b, zz)
                    change_s.append(time.perf_counter() - t)
                    return v

                _, reuse = plan_burst(list(range(len(frames))), fp, z=z, max_change=mx)
                if z == zs[0] and mx == maxes[0]:
                    unreadable += sum(1 for v in cache.values() if v is None)
                    # time a sample of change() calls on this sequence's pairs
                    for i in range(1, len(frames)):
                        a, b = fp(i), fp(i - 1)
                        if a is not None and b is not None:
                            timed_change(a, b, z)
                for f in frames:
                    by_ds[f["dataset"]][1] += 1
                for r in reuse:
                    reused += 1
                    by_ds[frames[r.frame_id]["dataset"]][0] += 1
                    a, b = frames[r.frame_id]["boxes"], frames[r.source_frame_id]["boxes"]
                    if a is not None and b is not None:
                        pairs_known += 1
                        if a != b:
                            disagree.append((frames[r.source_frame_id]["path"],
                                             frames[r.frame_id]["path"], b, a, r.change_score))
            pct = 100.0 * reused / total if total else 0.0
            pct_f = 100.0 * reused / followups if followups else 0.0
            print(f"\nz={z} max_change={mx}: reused {reused}/{total} frames = {pct:.1f}% of all "
                  f"frames skip the detector ({pct_f:.1f}% of follow-up frames)")
            for ds, (n_r, n) in sorted(by_ds.items()):
                print(f"  {ds or '(no dataset)'}: {n_r}/{n} = {100.0 * n_r / n:.1f}%")
            print(f"  reused pairs with box counts on both frames: {pairs_known}; "
                  f"box-count disagreements: {len(disagree)}")
            for src, dst, nb, na, sc in disagree[:show_pairs]:
                print(f"    {Path(src).name} ({nb} boxes) -> {Path(dst).name} ({na} boxes), "
                      f"change {sc}")
    if load_s:
        print(f"\nunreadable images: {unreadable}")
        print(f"cost on this machine: load+fingerprint {1000 * sum(load_s) / len(load_s):.1f} "
              f"ms/frame (n={len(load_s)}), change() "
              + (f"{1000 * sum(change_s) / len(change_s):.1f} ms/pair (n={len(change_s)})"
                 if change_s else "n/a"))
    print("\nNo detector was run. These figures are for this manifest only.")
    return 0


def _presence(conn: sqlite3.Connection, run: int, conf: float) -> dict[int, set[str]]:
    frames = {r[0]: set() for r in conn.execute(
        "SELECT frame_id FROM frame_analysis WHERE model_run_id=? AND stage='detect' AND "
        "state='done'", (run,))}
    for r in conn.execute("SELECT frame_id, category FROM detection WHERE model_run_id=? AND "
                          "conf>=?", (run, conf)):
        if r[0] in frames:
            frames[r[0]].add(r[1])
    return frames


def _fused(conn: sqlite3.Connection, run: int, event_id: int, protection: float,
           suggest_min: float) -> tuple[tuple[str, ...], bool]:
    dets = conn.execute(
        """SELECT DISTINCT d.id, d.category, d.conf FROM detection d
           JOIN frame f ON f.id = d.frame_id JOIN capture c ON c.media_id = f.media_id
           JOIN event_capture ec ON ec.capture_id = c.id
           WHERE ec.event_id = ? AND d.model_run_id = ?""", (event_id, run)).fetchall()
    protect = any(d[1] in ("person", "vehicle") and d[2] >= protection for d in dets)
    scores: dict[tuple[str, str], float] = {}
    for d in dets:
        if d[1] != "animal":
            continue
        for label, score, label_set in conn.execute(
                "SELECT label, score, label_set_id FROM classification WHERE detection_id=? "
                "ORDER BY rank", (d[0],)):
            scores[(label, label_set)] = scores.get((label, label_set), 0.0) + d[2] * score
    passing = sorted(((k, v) for k, v in scores.items() if v >= suggest_min),
                     key=lambda kv: (-kv[1], kv[0]))
    return tuple(k[0] for k, _ in passing), protect


def compare_mode(project: Path, run_a: int, run_b: int, conf: float, show: int) -> int:
    from vanam.config import load_config
    db = project / "vanam.sqlite"
    if not db.exists():
        print(f"no Vanam database at {db}")
        return 2
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    cfg = load_config(project)
    for run in (run_a, run_b):
        row = conn.execute("SELECT params_json, is_mock FROM model_run WHERE id=?",
                           (run,)).fetchone()
        if row is None:
            print(f"model_run {run} not found")
            return 2
        print(f"run {run}: params {row[0]}" + ("  (MOCK: outputs are fake)" if row[1] else ""))
    pa, pb = _presence(conn, run_a, conf), _presence(conn, run_b, conf)
    common = sorted(set(pa) & set(pb))
    print(f"\nframes with a finished detect pass in both runs: {len(common)} "
          f"(only in {run_a}: {len(set(pa) - set(pb))}, only in {run_b}: "
          f"{len(set(pb) - set(pa))})")
    reused = {r[0] for r in conn.execute(
        "SELECT frame_id FROM frame_reuse WHERE model_run_id IN (?, ?)", (run_a, run_b))}
    print(f"frames reused (frame_reuse rows) in these runs: {len(reused)}")
    bad: list[int] = []
    for cat in ("animal", "person", "vehicle"):
        agree = sum(1 for f in common if (cat in pa[f]) == (cat in pb[f]))
        print(f"  {cat:8s} presence at conf>={conf}: {agree}/{len(common)} frames agree")
        bad.extend(f for f in common if (cat in pa[f]) != (cat in pb[f]))
    bad = sorted(set(bad))
    if bad:
        print(f"  disagreeing frames ({len(bad)}; reused ones marked *): " + ", ".join(
            f"{f}{'*' if f in reused else ''}" for f in bad[:show]))
    if cfg.protection_conf is None or cfg.suggest_min_score is None:
        print("\nfusion thresholds not set in vanam.toml; skipping event comparison")
        return 0
    events = [r[0] for r in conn.execute(
        "SELECT e.id FROM event e JOIN grouping_run g ON g.id=e.grouping_run_id "
        "WHERE g.status='active' ORDER BY e.id")]
    same_top = same_set = same_protect = 0
    diff: list[int] = []
    for eid in events:
        la, xa = _fused(conn, run_a, eid, cfg.protection_conf, cfg.suggest_min_score)
        lb, xb = _fused(conn, run_b, eid, cfg.protection_conf, cfg.suggest_min_score)
        same_top += (la[:1] == lb[:1])
        same_set += (set(la) == set(lb))
        same_protect += (xa == xb)
        if la != lb or xa != xb:
            diff.append(eid)
    n = len(events)
    print(f"\nevents in the active grouping run: {n} (fuse_v1 recomputed read-only per run)")
    if n:
        print(f"  same top suggestion: {same_top}/{n}; same suggestion set: {same_set}/{n}; "
              f"same protection flag: {same_protect}/{n}")
        if diff:
            print(f"  differing events: {', '.join(map(str, diff[:show]))}")
    conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--root", type=Path)
    ap.add_argument("--z", type=float, nargs="+", default=[1.0])
    ap.add_argument("--max-change", type=float, nargs="+", default=[0.02, 0.0])
    ap.add_argument("--show", type=int, default=10, help="examples to list")
    ap.add_argument("--compare-runs", action="store_true")
    ap.add_argument("--project", type=Path)
    ap.add_argument("--run-a", type=int)
    ap.add_argument("--run-b", type=int)
    ap.add_argument("--conf", type=float, default=0.2)
    args = ap.parse_args(argv)
    if args.compare_runs:
        if args.project is None or args.run_a is None or args.run_b is None:
            ap.error("--compare-runs needs --project, --run-a and --run-b")
        return compare_mode(args.project, args.run_a, args.run_b, args.conf, args.show)
    if args.manifest is None:
        ap.error("give --manifest (with --root) or --compare-runs")
    root = args.root if args.root is not None else args.manifest.parent
    return manifest_mode(args.manifest, root, args.z, args.max_change, args.show)


if __name__ == "__main__":
    sys.exit(main())

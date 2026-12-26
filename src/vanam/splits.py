"""Split assignment for the learning loop (docs/CONTEXT.md 7A.5, M10).

Events are grouped into connected components: same camera within split_buffer_hours of
each other (chaining across month boundaries), plus events sharing a content hash
(media.sha256) merge. Each component gets ONE group_key and ONE split, assigned once by a
deterministic seeded hash of the group key and stored in split_assignment. Later runs
reuse the stored assignment and never re-hash; only new groups get new assignments. A
merge of two existing groups keeps the smaller group_key; if their splits differ, the
move is written to audit_log (the spec's logged exception).

All knobs are config [UNKNOWN]s (7A.5): split.buffer_hours (set generously for bursts),
split.seed, and the four split fractions. Nothing is silently defaulted.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field

from vanam.db.repo import transaction
from vanam.project import Project
from vanam.timeutil import now_utc

SPLITS = ("train", "val", "calibration", "test_frozen")


class SplitError(Exception):
    pass


@dataclass
class SplitResult:
    groups_total: int
    groups_new: int
    events_assigned: int
    merges_logged: list[str] = field(default_factory=list)


class _UF:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _require_config(project: Project) -> tuple[float, str, dict[str, float]]:
    cfg = project.config
    problems = []
    if cfg.split_buffer_hours is None:
        problems.append("split.buffer_hours")
    if not cfg.split_seed:
        problems.append("split.seed")
    fractions = {}
    for name in SPLITS:
        val = getattr(cfg, f"split_{name}")
        if val is None:
            problems.append(f"split.{name}")
        else:
            fractions[name] = val
    if problems:
        raise SplitError(
            "split config missing: " + ", ".join(problems) +
            ". These are [UNKNOWN]s (7A.5); set them with the division in vanam.toml.")
    total = sum(fractions.values())
    if abs(total - 1.0) > 1e-6:
        raise SplitError(f"split fractions must sum to 1.0, got {total}")
    return cfg.split_buffer_hours, cfg.split_seed, fractions  # type: ignore[return-value]


def _pick_split(seed: str, group_key: str, fractions: dict[str, float]) -> str:
    roll = int.from_bytes(
        hashlib.sha256(f"{seed}|{group_key}".encode()).digest()[:8], "big") / 2**64
    acc = 0.0
    for name in SPLITS:
        acc += fractions[name]
        if roll < acc:
            return name
    return SPLITS[-1]


def assign_splits(project: Project, *, actor: str = "cli") -> SplitResult:
    buffer_h, seed, fractions = _require_config(project)
    conn = project.conn
    run = conn.execute(
        "SELECT id FROM grouping_run WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    if run is None:
        raise SplitError("no grouping run; run 'vanam group' first")
    events = conn.execute(
        "SELECT id, camera_id, start_utc FROM event WHERE grouping_run_id=?",
        (run["id"],)).fetchall()

    uf = _UF()
    for e in events:
        uf.find(e["id"])
    # (a) same content hash -> same component (7A.5 rule 2)
    rows = conn.execute(
        "SELECT ec.event_id, m.sha256 FROM event_capture ec "
        "JOIN capture c ON c.id=ec.capture_id JOIN media m ON m.id=c.media_id "
        "WHERE ec.event_id IN (SELECT id FROM event WHERE grouping_run_id=?)",
        (run["id"],)).fetchall()
    by_hash: dict[str, int] = {}
    for r in rows:
        if r["sha256"] in by_hash:
            uf.union(by_hash[r["sha256"]], r["event_id"])
        else:
            by_hash[r["sha256"]] = r["event_id"]
    # (b) same camera within buffer, chaining across month boundaries (rule 3)
    by_cam: dict[int | None, list[sqlite3.Row]] = {}
    for e in events:
        if e["camera_id"] is not None:
            by_cam.setdefault(e["camera_id"], []).append(e)
    buffer_s = buffer_h * 3600
    for cam_events in by_cam.values():
        timed = sorted((e for e in cam_events if e["start_utc"]),
                       key=lambda e: e["start_utc"])
        prev = None
        for e in timed:
            if prev is not None:
                from datetime import datetime
                t0 = datetime.fromisoformat(prev["start_utc"])
                t1 = datetime.fromisoformat(e["start_utc"])
                if (t1 - t0).total_seconds() <= buffer_s:
                    uf.union(prev["id"], e["id"])
            prev = e

    components: dict[int, list[int]] = {}
    for e in events:
        components.setdefault(uf.find(e["id"]), []).append(e["id"])

    result = SplitResult(groups_total=len(components), groups_new=0, events_assigned=0)
    with transaction(conn):
        for members in components.values():
            members.sort()
            # Existing group keys of any member. Events get new ids when a grouping run
            # is retired, so follow the captures' media back to events in ANY run and
            # from there to their groups; otherwise regrouping would orphan assignments.
            existing = conn.execute(
                "SELECT sa.group_key AS gk, sa.split AS sp FROM split_assignment sa "
                "WHERE sa.group_key IN ("
                "  SELECT m2.group_key FROM split_group_member m2 "
                "  JOIN event_capture ec2 ON ec2.event_id=m2.event_id "
                "  JOIN capture c2 ON c2.id=ec2.capture_id "
                "  WHERE c2.media_id IN ("
                "    SELECT c.media_id FROM event_capture ec "
                "    JOIN capture c ON c.id=ec.capture_id "
                f"    WHERE ec.event_id IN ({','.join('?' * len(members))}))) "
                "ORDER BY sa.group_key", members).fetchall()
            if existing:
                keep = existing[0]["gk"]
                keep_split = existing[0]["sp"]
                for other in existing[1:]:
                    result.merges_logged.append(
                        f"group {other['gk']} merged into {keep}")
                    if other["sp"] != keep_split:
                        conn.execute(
                            "INSERT INTO audit_log(at, actor, action, entity, "
                            "entity_id, after_json) VALUES (?, ?, 'split_group_moved', "
                            "'split_assignment', NULL, ?)",
                            (now_utc(), actor, json.dumps({
                                "group": other["gk"], "from_split": other["sp"],
                                "to_split": keep_split, "merged_into": keep,
                                "note": "earlier evaluations using the old split are "
                                        "affected (7A.5 logged exception)"})))
                        conn.execute(
                            "INSERT INTO evaluation_invalidation(evaluation_id, reason, at) "
                            "SELECT id, ?, ? FROM evaluation_result",
                            (f"split group {other['gk']} moved to {keep_split}", now_utc()))
                        conn.execute("UPDATE split_assignment SET split=? WHERE "
                                     "group_key=?", (keep_split, other["gk"]))
                    conn.execute("UPDATE split_group_member SET group_key=? WHERE "
                                 "group_key=?", (keep, other["gk"]))
                group_key, split = keep, keep_split
            else:
                group_key = f"ev-{members[0]}"
                split = _pick_split(seed, group_key, fractions)
                cam = conn.execute("SELECT camera_id FROM event WHERE id=?",
                                   (members[0],)).fetchone()["camera_id"]
                times = conn.execute(
                    "SELECT min(start_utc) AS lo, max(start_utc) AS hi FROM event "
                    f"WHERE id IN ({','.join('?' * len(members))})", members).fetchone()
                conn.execute(
                    "INSERT INTO split_assignment(group_key, split, seed, created_at, "
                    "camera_id, start_utc, end_utc) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (group_key, split, seed, now_utc(), cam, times["lo"], times["hi"]))
                result.groups_new += 1
            for eid in members:
                conn.execute(
                    "INSERT OR IGNORE INTO split_group_member(event_id, group_key) "
                    "VALUES (?, ?)", (eid, group_key))
                result.events_assigned += 1
    return result


def event_split(conn: sqlite3.Connection, event_id: int) -> str | None:
    row = conn.execute(
        "SELECT sa.split FROM split_assignment sa JOIN split_group_member m ON "
        "m.group_key=sa.group_key WHERE m.event_id=?", (event_id,)).fetchone()
    return row["split"] if row else None

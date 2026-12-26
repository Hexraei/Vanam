"""Audit sampling of archived frames (docs/CONTEXT.md section 10 step 6).

A random sample of archived frames is drawn for a human check; the reviewer records what each
sampled frame actually contains. The report states the count and the result WITH uncertainty
(Wilson interval). This estimates misses WITHIN THE ARCHIVED SET ONLY: it does not measure the
overall miss rate across all animals, and it does not measure grouping errors.
"""

from __future__ import annotations

import math
import random
import sqlite3
from dataclasses import dataclass, field

from vanam.db.repo import audit, transaction
from vanam.project import Project

AUDIT_RESULTS = ("empty_confirmed", "animal_found", "person_found", "vehicle_found")


class AuditError(Exception):
    pass


@dataclass
class AuditSample:
    decision_ids: list[int] = field(default_factory=list)


def draw_sample(proj: Project, *, size: int | None = None, seed: int | None = None,
                actor: str = "cli") -> AuditSample:
    """Draw a random sample of archived frames not yet audit-sampled and mark them."""
    size = size or proj.config.audit_sample_size
    rows = proj.conn.execute(
        "SELECT id FROM archive_decision WHERE restored_at IS NULL AND audit_sampled = 0"
    ).fetchall()
    ids = [r[0] for r in rows]
    rng = random.Random(seed)
    rng.shuffle(ids)
    picked = ids[:size]
    with transaction(proj.conn):
        for did in picked:
            proj.conn.execute("UPDATE archive_decision SET audit_sampled=1 WHERE id=?", (did,))
        audit(proj.conn, actor, "audit_sample_drawn", "archive_decision", None,
              after={"size": len(picked), "of_archived": len(ids)})
    return AuditSample(decision_ids=picked)


def record_result(proj: Project, decision_id: int, result: str, *, user_id: int,
                  actor: str = "cli") -> None:
    if result not in AUDIT_RESULTS:
        raise AuditError(f"audit result must be one of {', '.join(AUDIT_RESULTS)}")
    row = proj.conn.execute(
        "SELECT id FROM archive_decision WHERE id=? AND audit_sampled=1",
        (decision_id,)).fetchone()
    if row is None:
        raise AuditError(f"archive_decision {decision_id} not found or not in the sample")
    with transaction(proj.conn):
        proj.conn.execute(
            "UPDATE archive_decision SET audit_result=?, audited_by=? WHERE id=?",
            (result, user_id, decision_id))
        audit(proj.conn, actor, "audit_sample_result", "archive_decision", decision_id,
              after={"result": result})


def wilson_interval(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = hits / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def audit_report(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT audit_result, count(*) FROM archive_decision WHERE audit_result IS NOT NULL "
        "GROUP BY audit_result").fetchall()
    counts = {r[0]: r[1] for r in rows}
    n = sum(counts.values())
    misses = sum(counts.get(k, 0) for k in ("animal_found", "person_found", "vehicle_found"))
    lo, hi = wilson_interval(misses, n)
    return {"sampled": n, "counts": counts, "misses": misses,
            "miss_rate_estimate": (misses / n) if n else None,
            "miss_rate_ci95": (lo, hi) if n else None}

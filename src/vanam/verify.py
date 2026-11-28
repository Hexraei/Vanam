"""`vanam verify`: re-hash originals against the database. Reports loudly, never repairs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from vanam.ingest.copy import parse_temp_name
from vanam.ingest.hash import sha256_file
from vanam.project import Project


@dataclass
class VerifyReport:
    checked: int = 0
    missing: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)   # files in originals/ with no media row
    temps: list[str] = field(default_factory=list)     # leftover temp files

    @property
    def ok(self) -> bool:
        return not (self.missing or self.changed or self.unreadable or self.orphans or self.temps)


def verify(project: Project, batch_ids: Sequence[int] | None = None) -> VerifyReport:
    """Check every original (or only those captured in the given batches)."""
    conn = project.conn
    if batch_ids is None:
        media = conn.execute("SELECT sha256, stored_relpath FROM media ORDER BY stored_relpath")
    else:
        marks = ",".join("?" * len(batch_ids))
        media = conn.execute(
            f"SELECT DISTINCT m.sha256, m.stored_relpath FROM media m JOIN ingest_file f "
            f"ON f.media_id=m.id WHERE f.batch_id IN ({marks}) ORDER BY m.stored_relpath",
            tuple(batch_ids))
    report = VerifyReport()
    known: set[str] = set()
    for sha, rel in media.fetchall():
        known.add(rel)
        report.checked += 1
        path = project.root / rel
        if not path.is_file():
            report.missing.append(rel)
            continue
        try:
            if sha256_file(path) != sha:
                report.changed.append(rel)
        except OSError:
            report.unreadable.append(rel)

    if batch_ids is None:
        for path in sorted(project.originals.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project.root).as_posix()
            if parse_temp_name(path.name) is not None:
                report.temps.append(rel)
            elif rel not in known:
                report.orphans.append(rel)
    return report

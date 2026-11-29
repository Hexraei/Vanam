"""Species reference: seeds the bundled name list, maps model labels to display names, searches.

Tamil common names are shown only when verified (ta_verified=1); until then English is shown.
Labels that map to no species are shown raw (spec 2.2)."""

from __future__ import annotations

import csv
import io
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources


@dataclass
class LabelView:
    key: str
    common: str | None
    scientific: str | None
    raw: str


def ensure_seeded(conn: sqlite3.Connection) -> int:
    """Insert the bundled species names. Returns the number of rows added (0 once seeded)."""
    text = resources.files("vanam.data").joinpath("species_names.csv").read_text("utf-8")
    added = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        for row in csv.DictReader(io.StringIO(text)):
            scientific = (row["scientific"] or "").strip().lower() or None
            english = (row["english"] or "").strip() or None
            if scientific is not None:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO species"
                    "(scientific_name, common_en, common_ta, ta_verified) "
                    "VALUES (?, ?, NULL, 0)",
                    (scientific, english),
                )
            else:
                # NULLs never collide under UNIQUE, so check for an existing family/order row.
                cur = conn.execute(
                    "INSERT INTO species(scientific_name, common_en, common_ta, ta_verified) "
                    "SELECT NULL, ?, NULL, 0 WHERE NOT EXISTS "
                    "(SELECT 1 FROM species WHERE scientific_name IS NULL AND common_en IS ?)",
                    (english, english),
                )
            added += cur.rowcount
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return added


def canonical_key(label: str) -> str:
    """Map a model or picker label to its comparison key.

    A 7-part SpeciesNet string (uuid;class;order;family;genus;species;common) becomes
    "genus species", or the common name when genus and species are empty. Anything else is
    returned lowercased and stripped."""
    parts = label.split(";")
    if len(parts) == 7:
        genus, species, common = (p.strip().lower() for p in parts[4:7])
        if genus or species:
            return f"{genus} {species}".strip()
        return common
    return label.strip().lower()


def canonical_label(conn: sqlite3.Connection, label: str) -> str:
    """Compatibility wrapper around canonical_key (the mapping needs no database today)."""
    return canonical_key(label)


def label_view(conn: sqlite3.Connection, label: str, lang: str) -> LabelView:
    key = canonical_label(conn, label)
    row = conn.execute(
        "SELECT scientific_name, common_en, common_ta, ta_verified FROM species "
        "WHERE scientific_name = ? OR (scientific_name IS NULL AND common_en = ?) "
        "ORDER BY (scientific_name = ?) DESC LIMIT 1",
        (key, key, key),
    ).fetchone()
    if row is None:
        return LabelView(key=key, common=None, scientific=None, raw=label)
    scientific, common_en, common_ta, ta_verified = row
    if lang == "ta" and ta_verified and common_ta:
        common = common_ta
    else:
        common = common_en
    return LabelView(key=key, common=common, scientific=scientific, raw=label)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_species(
    conn: sqlite3.Connection,
    q: str,
    *,
    limit: int = 20,
    local_first: Sequence[str] = (),
) -> list[LabelView]:
    """Case-insensitive substring search over scientific, English and verified Tamil names.

    Keys listed in local_first sort first; the rest sort by name length."""
    pattern = f"%{_escape_like(q.strip().lower())}%"
    rows = conn.execute(
        "SELECT scientific_name, common_en, common_ta FROM species "
        "WHERE lower(scientific_name) LIKE ? ESCAPE '\\' "
        "OR lower(common_en) LIKE ? ESCAPE '\\' "
        "OR (ta_verified = 1 AND lower(common_ta) LIKE ? ESCAPE '\\')",
        (pattern, pattern, pattern),
    ).fetchall()
    preferred = set(local_first)
    views = []
    for scientific, common_en, _common_ta in rows:
        key = scientific or (common_en or "").lower()
        views.append(LabelView(key=key, common=common_en, scientific=scientific, raw=key))
    views.sort(key=lambda v: (v.key not in preferred, len(v.key), v.key))
    return views[:limit]

"""M4 species module: seeding, canonical labels, display names and search."""

from __future__ import annotations

from vanam.db.repo import connect, migrate
from vanam.species import canonical_label, ensure_seeded, label_view, search_species

# 2498 CSV data rows. 149 have no scientific name (family/order rows) and are stored with NULL;
# 2 scientific names and 1 family/order name ('artiodactyla order') repeat and are skipped.
SEED_COUNT = 2495

SPECIESNET_AXIS = (
    "5c7ce479-0000-4000-8000-000000000000;mammalia;cetartiodactyla;cervidae;axis;axis;chital"
)


def _raw_conn(tmp_path):
    conn = connect(tmp_path / "species.sqlite")
    migrate(conn)
    return conn


def test_seed_is_idempotent(tmp_path):
    conn = _raw_conn(tmp_path)
    try:
        assert ensure_seeded(conn) == SEED_COUNT
        assert ensure_seeded(conn) == 0
    finally:
        conn.close()


def test_open_project_seeds_species(project):
    count = project.conn.execute("SELECT COUNT(*) FROM species").fetchone()[0]
    assert count == SEED_COUNT


def test_canonical_speciesnet_string():
    assert canonical_label(None, SPECIESNET_AXIS) == "axis axis"


def test_canonical_mock_label_unchanged():
    assert canonical_label(None, "axis axis") == "axis axis"


def test_unmapped_label_shows_raw(tmp_path):
    conn = _raw_conn(tmp_path)
    try:
        ensure_seeded(conn)
        view = label_view(conn, "Mystery Beast", "en")
        assert view.common is None
        assert view.raw == "Mystery Beast"
    finally:
        conn.close()


def test_tamil_hidden_until_verified(tmp_path):
    conn = _raw_conn(tmp_path)
    try:
        ensure_seeded(conn)
        conn.execute(
            "UPDATE species SET common_ta='x', ta_verified=0 WHERE scientific_name='axis axis'"
        )
        assert label_view(conn, "axis axis", "ta").common == "chital"
    finally:
        conn.close()


def test_tamil_shown_when_verified(tmp_path):
    conn = _raw_conn(tmp_path)
    try:
        ensure_seeded(conn)
        conn.execute(
            "UPDATE species SET common_ta='சிதல்', ta_verified=1 WHERE scientific_name='axis axis'"
        )
        assert label_view(conn, "axis axis", "ta").common == "சிதல்"
        assert label_view(conn, "axis axis", "en").common == "chital"
    finally:
        conn.close()


def test_search_local_first(tmp_path):
    conn = _raw_conn(tmp_path)
    try:
        ensure_seeded(conn)
        # "axis axis" (chital) does not contain "deer", so the brief's example cannot match;
        # use a deer species that is longer than the shortest match ("dama dama") instead.
        results = search_species(conn, "deer", local_first=["moschus chrysogaster"])
        assert len(results) > 1
        assert results[0].key == "moschus chrysogaster"
    finally:
        conn.close()

"""M8: species names table (spec 2.2) - verified scientific/English, Tamil pending."""

from vanam.data import species_names


def test_table_loads_with_expected_columns():
    rows = species_names()
    assert len(rows) > 2000
    assert all(set(r) == {"label_uuid", "scientific", "english", "tamil"} for r in rows)


def test_scientific_and_english_come_from_the_verified_source():
    rows = species_names()
    by_name = {r["english"]: r for r in rows}
    tiger = by_name.get("tiger")
    assert tiger is not None and tiger["scientific"] == "panthera tigris"


def test_tamil_column_is_empty_pending_verified_source():
    # D-044: no invented Tamil names; filled only from a verified source after review.
    assert all(r["tamil"] == "" for r in species_names())

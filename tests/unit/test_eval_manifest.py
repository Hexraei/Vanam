"""Manifest validator for the labelled species evaluation set (scripts/eval_data.py)."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_data.py"
spec = importlib.util.spec_from_file_location("eval_data", SCRIPT)
ed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ed)


def row(n: int = 0, **over: str) -> dict[str, str]:
    base = {
        "file": f"tiger/{n}.jpg", "species_label": "Tiger", "species_slug": "tiger",
        "scientific_name": "Panthera tigris", "source": "GBIF", "source_url": "https://x/1",
        "author": "A. Person", "licence": "CC-BY-4.0", "source_type": "field_photo",
        "country": "IN", "split": "tune", "sha256": f"{n:064x}", "width": "800",
        "height": "600", "image_url": "https://x/1.jpg",
    }  # fmt: skip
    base.update(over)
    return base


def test_valid_rows_pass():
    assert ed.validate_rows([row(1), row(2, split="test")]) == []


@pytest.mark.parametrize("lic", ["CC-BY-NC-4.0", "CC-BY-ND-4.0", "", "All rights reserved"])
def test_licence_whitelist(lic):
    assert any("licence" in p for p in ed.validate_rows([row(1, licence=lic)]))


def test_bad_split_and_source_type():
    problems = ed.validate_rows([row(1, split="val", source_type="web")])
    assert any("split" in p for p in problems) and any("source_type" in p for p in problems)


def test_duplicate_sha256_rejected():
    problems = ed.validate_rows([row(1), row(2, sha256=f"{1:064x}")])
    assert any("duplicate sha256" in p for p in problems)


def test_missing_column_and_bad_hash():
    short = row(1)
    del short["author"]
    assert any("missing columns" in p for p in ed.validate_rows([short]))
    assert any("sha256" in p for p in ed.validate_rows([row(1, sha256="abc")]))


def test_manifest_round_trip_with_header_comment(tmp_path):
    path = tmp_path / "m.csv"
    ed.write_manifest([row(1), row(2, split="test")], path)
    assert path.read_text(encoding="utf-8").startswith("# ")
    assert ed.read_manifest(path) == [row(1), row(2, split="test")]


def test_committed_manifest_is_valid_and_leak_free():
    if not ed.MANIFEST.exists():
        pytest.skip("manifest not generated yet")
    rows = ed.read_manifest()
    assert ed.validate_rows(rows) == []
    assert {r["split"] for r in rows} <= {"tune", "test"}

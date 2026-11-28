"""Build src/vanam/data/species_names.csv from a SpeciesNet labels file (M8, spec 2.2).

Source: the speciesnet model folder's *.labels.*.txt (google/cameratrapai, Apache-2.0).
Columns: label_uuid, scientific, english, tamil. The tamil column is intentionally EMPTY:
Tamil names need a verified source and native human review before use (D-044).

Usage: uv run python scripts/build_species_names.py path/to/speciesnet
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "vanam" / "data" / "species_names.csv"


def main(model_dir: Path) -> None:
    labels = sorted(model_dir.glob("*.labels.*.txt"))
    if not labels:
        raise SystemExit(f"no *.labels.*.txt in {model_dir}")
    rows = []
    for line in labels[0].read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(";")
        if len(parts) != 7 or not parts[0]:
            continue
        uuid, _cls, _order, _fam, genus, species, common = parts
        scientific = f"{genus} {species}".strip()
        rows.append((uuid, scientific, common, ""))
    rows.sort(key=lambda r: (r[2] or r[1]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["label_uuid", "scientific", "english", "tamil"])
        w.writerows(rows)
    print(f"wrote {OUT} ({len(rows)} rows) from {labels[0].name}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "weights/speciesnet"))

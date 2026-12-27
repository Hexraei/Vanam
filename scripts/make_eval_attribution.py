"""Generate eval/ATTRIBUTION.md and eval/SUMMARY.md from eval/MANIFEST.csv."""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_data as ed  # noqa: E402

LICENCE_URL = {
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC-BY-SA-4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
    "CDLA-Permissive-1.0": "https://cdla.dev/permissive-1-0/",
}


def md(s: str) -> str:
    return s.replace("|", "/").replace("\n", " ").strip()


def main() -> None:
    rows = ed.read_manifest()
    by_species: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_species[r["species_slug"]].append(r)

    out = [
        "# Attribution\n",
        "Generated from `eval/MANIFEST.csv` by `scripts/make_eval_attribution.py`. Every image is "
        "used under the licence shown; images were resized (max 1280 px) and re-encoded as JPEG. "
        "Camera-trap frames are from the LILA BC collection *WCS Camera Traps* (Wildlife "
        "Conservation Society, CDLA-Permissive-1.0, https://lila.science/datasets/wcscameratraps). "
        "Field photos come from GBIF occurrence records (mostly iNaturalist research-grade "
        "observations) whose image licence is CC0 or CC BY 4.0.\n",
        "Licences: " + ", ".join(f"[{k}]({v})" for k, v in LICENCE_URL.items()) + "\n",
    ]
    for slug, items in by_species.items():
        out.append(f"\n## {items[0]['species_label']} (`{slug}`, {len(items)} images)\n")
        out.append("| file | author | licence | source |")
        out.append("|---|---|---|---|")
        for r in items:
            out.append(
                f"| {r['file']} | {md(r['author'])} | {r['licence']} | "
                f"[link]({r['source_url']}) |"
            )
    (ed.REPO / "eval" / "ATTRIBUTION.md").write_text("\n".join(out) + "\n", encoding="utf-8")

    lic = Counter(r["licence"] for r in rows)
    src = Counter(r["source"] for r in rows)
    lines = [f"images={len(rows)}", f"licences={dict(lic)}", f"sources={dict(src)}"]
    lines.append("slug,total,tune,test,camera_trap,field_photo")
    for slug, items in by_species.items():
        c = Counter((r["split"], r["source_type"]) for r in items)
        lines.append(
            f"{slug},{len(items)},{sum(v for (s, _), v in c.items() if s == 'tune')},"
            f"{sum(v for (s, _), v in c.items() if s == 'test')},"
            f"{sum(v for (_, t), v in c.items() if t == 'camera_trap')},"
            f"{sum(v for (_, t), v in c.items() if t == 'field_photo')}"
        )
    print("\n".join(lines))


if __name__ == "__main__":
    main()

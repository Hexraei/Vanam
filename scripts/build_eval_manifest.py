"""Build the labelled species evaluation set: pick openly licensed images, download them
(resized, outside the repo) and write eval/MANIFEST.csv.

Sources
  * LILA BC "WCS Camera Traps" (CDLA-Permissive-1.0): real camera-trap frames (Indonesia, Laos,
    Kenya, Madagascar ...) for species shared with India, plus empty frames and domestic classes.
  * GBIF occurrences in India (iNaturalist research-grade etc.), media licence CC0 / CC-BY only.
    These are human field photos, not camera traps.

Usage:  python scripts/build_eval_manifest.py [--only slug,slug] [--per-species 50]
Rows per species are cached in <root>/rows/<slug>.json so runs can be resumed or merged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_data as ed  # noqa: E402

WCS_META = "https://storage.googleapis.com/public-datasets-lila/wcs/wcs_camera_traps.json.zip"
WCS_IMG = "https://storage.googleapis.com/public-datasets-lila/wcs-unzipped/"
WCS_PAGE = "https://lila.science/datasets/wcscameratraps"
GBIF = "https://api.gbif.org/v1"
COUNTRY = {"idn": "ID", "lao": "LA", "ken": "KE", "mdg": "MG", "bol": "BO", "gtm": "GT"}

# slug, common name, scientific name, GBIF taxon name (None = no GBIF query),
# WCS [(category name, [country codes])]
SPECIES = [
    ("chital", "Chital", "Axis axis", "Axis axis", []),
    ("wild_boar", "Wild boar", "Sus scrofa", "Sus scrofa",
     [("sus scrofa", ["idn", "lao"])]),
    ("sambar", "Sambar", "Rusa unicolor", "Rusa unicolor",
     [("rusa unicolor", ["idn", "lao"])]),
    ("indian_peafowl", "Indian peafowl", "Pavo cristatus", "Pavo cristatus", []),
    ("grey_langur", "Grey langur", "Semnopithecus entellus", "Semnopithecus", []),
    ("rhesus_macaque", "Rhesus macaque", "Macaca mulatta", "Macaca mulatta", []),
    ("golden_jackal", "Golden jackal", "Canis aureus", "Canis aureus", []),
    ("jungle_cat", "Jungle cat", "Felis chaus", "Felis chaus", []),
    ("indian_hare", "Indian hare", "Lepus nigricollis", "Lepus nigricollis", []),
    ("nilgai", "Nilgai", "Boselaphus tragocamelus", "Boselaphus tragocamelus", []),
    ("muntjac", "Muntjac (barking deer)", "Muntiacus muntjak", "Muntiacus",
     [("muntiacus muntjak", ["idn", "lao"])]),
    ("blackbuck", "Blackbuck", "Antilope cervicapra", "Antilope cervicapra", []),
    ("indian_porcupine", "Indian crested porcupine", "Hystrix indica", "Hystrix indica", []),
    ("indian_grey_mongoose", "Indian grey mongoose", "Urva edwardsii", "Urva edwardsii", []),
    ("sloth_bear", "Sloth bear", "Melursus ursinus", "Melursus ursinus", []),
    ("tiger", "Tiger", "Panthera tigris", "Panthera tigris",
     [("panthera tigris", ["idn", "lao"])]),
    ("leopard", "Leopard", "Panthera pardus", "Panthera pardus",
     [("panthera pardus", ["lao"])]),
    ("asian_elephant", "Asian elephant", "Elephas maximus", "Elephas maximus",
     [("elephas maximus", ["idn"])]),
    ("gaur", "Gaur", "Bos gaurus", "Bos gaurus", []),
    ("dhole", "Dhole", "Cuon alpinus", "Cuon alpinus", [("cuon alpinus", ["lao", "idn"])]),
    ("striped_hyena", "Striped hyena", "Hyaena hyaena", "Hyaena hyaena",
     [("hyaena hyaena", ["ken"])]),
    ("indian_fox", "Indian fox", "Vulpes bengalensis", "Vulpes bengalensis", []),
    ("common_palm_civet", "Common palm civet", "Paradoxurus hermaphroditus",
     "Paradoxurus hermaphroditus", []),
    ("small_indian_civet", "Small Indian civet", "Viverricula indica", "Viverricula indica", []),
    ("honey_badger", "Honey badger", "Mellivora capensis", "Mellivora capensis", []),
    ("indian_pangolin", "Indian pangolin", "Manis crassicaudata", "Manis crassicaudata", []),
    ("chinkara", "Chinkara", "Gazella bennettii", "Gazella bennettii", []),
    ("bonnet_macaque", "Bonnet macaque", "Macaca radiata", "Macaca radiata", []),
    ("red_junglefowl", "Red junglefowl", "Gallus gallus", "Gallus gallus", []),
    ("grey_junglefowl", "Grey junglefowl", "Gallus sonneratii", "Gallus sonneratii", []),
    ("wild_water_buffalo", "Wild water buffalo", "Bubalus arnee", "Bubalus arnee", []),
    ("smooth_coated_otter", "Smooth-coated otter", "Lutrogale perspicillata",
     "Lutrogale perspicillata", []),
    ("four_horned_antelope", "Four-horned antelope", "Tetracerus quadricornis",
     "Tetracerus quadricornis", []),
    ("rusty_spotted_cat", "Rusty-spotted cat", "Prionailurus rubiginosus",
     "Prionailurus rubiginosus", []),
    ("asiatic_black_bear", "Asiatic black bear", "Ursus thibetanus", "Ursus thibetanus", []),
    ("clouded_leopard", "Clouded leopard", "Neofelis nebulosa", "Neofelis nebulosa",
     [("neofelis nebulosa", ["idn", "lao"])]),
    ("domestic_cattle", "Domestic cattle", "Bos taurus", None, [("bos taurus", ["mdg", "ken"])]),
    ("domestic_dog", "Domestic dog", "Canis lupus familiaris", None,
     [("canis familiaris", ["idn", "mdg", "bol"])]),
    ("domestic_goat", "Domestic goat", "Capra hircus", None, [("capra aegagrus", ["ken"])]),
    ("domestic_sheep", "Domestic sheep", "Ovis aries", None, [("ovis aries", ["ken"])]),
]  # fmt: skip
# Note: WCS "capra aegagrus" frames in Kenya are domestic goats herded near the cameras.

GBIF_LICENCES = {
    "CC0_1_0": "CC0-1.0",
    "CC_BY_4_0": "CC-BY-4.0",
}
LICENCE_URLS = [
    ("/publicdomain/zero/", "CC0-1.0"),
    ("/licenses/by/4.0", "CC-BY-4.0"),
    ("/licenses/by/3.0", "CC-BY-3.0"),
    ("/licenses/by-sa/4.0", "CC-BY-SA-4.0"),
    ("/licenses/by-sa/3.0", "CC-BY-SA-3.0"),
]

SESSION = requests.Session()
SESSION.headers["User-Agent"] = ed.USER_AGENT


def hkey(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


def get_json(url: str, params: dict | None = None, tries: int = 4) -> dict:
    for i in range(tries):
        try:
            r = SESSION.get(url, params=params, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(3 * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"giving up on {url}")


def download(url: str, tries: int = 3) -> bytes | None:
    for i in range(tries):
        try:
            r = SESSION.get(url, timeout=60)
            if r.status_code == 200 and len(r.content) > 2000:
                return r.content
            if r.status_code in (403, 404, 410):
                return None
        except requests.RequestException:
            pass
        time.sleep(1.5 * (i + 1))
    return None


# ---------------------------------------------------------------- GBIF candidates

def gbif_candidates(taxon_name: str, limit: int = 2400) -> list[dict]:
    m = get_json(f"{GBIF}/species/match", {"name": taxon_name})
    key = m.get("usageKey")
    if not key:
        return []
    out: list[dict] = []
    offset = 0
    while offset < limit:
        page = get_json(
            f"{GBIF}/occurrence/search",
            {"taxonKey": key, "country": "IN", "mediaType": "StillImage",
             "license": list(GBIF_LICENCES), "basisOfRecord": "HUMAN_OBSERVATION",
             "limit": 300, "offset": offset},
        )  # fmt: skip
        for occ in page.get("results", []):
            for med in occ.get("media", []):
                if med.get("type") != "StillImage" or not med.get("identifier"):
                    continue
                url_lic = med.get("license") or occ.get("license") or ""
                lic = next((v for k, v in LICENCE_URLS if k in url_lic), None)
                if lic not in ("CC0-1.0", "CC-BY-4.0"):
                    continue
                author = (med.get("creator") or med.get("rightsHolder")
                          or occ.get("recordedBy") or "").strip()
                if not author:
                    continue
                out.append({
                    "occ": occ["key"], "url": med["identifier"], "author": author, "lic": lic,
                    "sci": occ.get("species") or occ.get("scientificName") or taxon_name,
                    "date": (occ.get("eventDate") or "")[:10],
                    "state": occ.get("stateProvince") or "",
                })  # fmt: skip
                break
        offset += 300
        if page.get("endOfRecords"):
            break
        time.sleep(0.3)
    return out


def gbif_rows(slug: str, label: str, sci: str, taxon: str, want: int, root: Path) -> list[dict]:
    cands = gbif_candidates(taxon)
    cands.sort(key=lambda c: hkey(slug, str(c["occ"])))
    per_group: dict[str, int] = defaultdict(int)
    picked: list[dict] = []
    for c in cands:
        g = f"{c['author']}|{c['date']}"
        if per_group[g] >= 2:
            continue
        per_group[g] += 1
        c["group"] = g
        picked.append(c)
    picked = picked[: int(want * 1.5)]

    def fetch(c: dict) -> dict | None:
        url = c["url"]
        if "inaturalist-open-data" in url:
            url = url.replace("/original.", "/large.").replace("/medium.", "/large.")
        data = download(url)
        if not data and url != c["url"]:
            url, data = c["url"], download(c["url"])
        if not data:
            return None
        try:
            jpg, w, h = ed.process_image(data)
        except Exception:  # noqa: BLE001 - undecodable image, skip it
            return None
        return {"c": c, "image_url": url, "jpg": jpg, "w": w, "h": h}

    rows: list[dict] = []
    seen: set[str] = set()
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(fetch, picked):
            if not res or len(rows) >= want:
                continue
            sha = ed.sha256_bytes(res["jpg"])
            if sha in seen:
                continue
            seen.add(sha)
            c = res["c"]
            rows.append(save(root, slug, res["jpg"], {
                "species_label": label, "species_slug": slug,
                "scientific_name": c["sci"] or sci, "source": "GBIF/iNaturalist",
                "source_url": f"https://www.gbif.org/occurrence/{c['occ']}",
                "image_url": res["image_url"], "author": c["author"], "licence": c["lic"],
                "source_type": "field_photo", "country": "IN", "sha256": sha,
                "width": str(res["w"]), "height": str(res["h"]), "_group": c["group"],
            }))  # fmt: skip
    return rows


def save(root: Path, slug: str, jpg: bytes, row: dict) -> dict:
    rel = f"{slug}/{row['sha256'][:16]}.jpg"
    path = root / "images" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpg)
    row["file"] = rel
    return row


# ---------------------------------------------------------------- WCS candidates

_WCS: dict | None = None


def wcs_index(root: Path) -> dict:
    """category name -> list of (country, location, seq_id, file_name) for single-label frames."""
    global _WCS
    if _WCS is not None:
        return _WCS
    import zipfile

    zpath = root / "cache" / "wcs_camera_traps.json.zip"
    if not zpath.exists():
        zpath.parent.mkdir(parents=True, exist_ok=True)
        data = download(WCS_META)
        if not data:
            raise RuntimeError("cannot download WCS metadata")
        zpath.write_bytes(data)
    with zipfile.ZipFile(zpath) as z:
        d = json.loads(z.read("wcs_camera_traps.json"))
    cats = {c["id"]: c["name"] for c in d["categories"]}
    imgs = {i["id"]: i for i in d["images"]}
    per_img: dict[str, list[str]] = defaultdict(list)
    for a in d["annotations"]:
        per_img[a["image_id"]].append(cats[a["category_id"]])
    idx: dict[str, list[tuple]] = defaultdict(list)
    for iid, names in per_img.items():
        if len(set(names)) != 1:
            continue  # several species in one frame: skip
        im = imgs[iid]
        if im.get("corrupt"):
            continue
        idx[names[0]].append((im["country_code"], im["location"], im["seq_id"], im["file_name"]))
    _WCS = idx
    return idx


def wcs_pick(root: Path, cat: str, countries: list[str], want: int, slug: str) -> list[tuple]:
    idx = wcs_index(root)
    by_seq: dict[str, tuple] = {}
    for cc, loc, seq, fn in sorted(idx.get(cat, [])):
        if cc in countries:
            by_seq.setdefault(seq, (cc, loc, seq, fn))  # one frame per sequence
    by_loc: dict[tuple, list[tuple]] = defaultdict(list)
    for t in by_seq.values():
        by_loc[(t[0], t[1])].append(t)
    for v in by_loc.values():
        v.sort(key=lambda t: hkey(slug, t[2]))
    # round-robin over sites, countries listed first get priority share
    locs = sorted(by_loc, key=lambda k: (countries.index(k[0]), hkey(slug, *k)))
    out: list[tuple] = []
    depth = 0
    while len(out) < want and any(len(by_loc[k]) > depth for k in locs):
        for k in locs:
            if len(by_loc[k]) > depth and len(out) < want:
                out.append(by_loc[k][depth])
        depth += 1
    return out


def wcs_rows(root: Path, slug: str, label: str, sci: str, spec: list, want: int) -> list[dict]:
    chosen: list[tuple] = []
    share = max(1, want // len(spec))
    for cat, countries in spec:
        chosen += wcs_pick(root, cat, countries, share if len(spec) > 1 else want, slug)
    return wcs_download(root, slug, label, sci, chosen, want)


def wcs_download(root: Path, slug: str, label: str, sci: str, chosen: list[tuple], want: int,
                 licence_note: str = "CDLA-Permissive-1.0") -> list[dict]:
    def fetch(t: tuple) -> dict | None:
        data = download(WCS_IMG + t[3])
        if not data:
            return None
        try:
            jpg, w, h = ed.process_image(data)
        except Exception:  # noqa: BLE001
            return None
        return {"t": t, "jpg": jpg, "w": w, "h": h}

    rows: list[dict] = []
    seen: set[str] = set()
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(fetch, chosen):
            if not res or len(rows) >= want:
                continue
            sha = ed.sha256_bytes(res["jpg"])
            if sha in seen:
                continue
            seen.add(sha)
            cc, loc, _seq, fn = res["t"]
            rows.append(save(root, slug, res["jpg"], {
                "species_label": label, "species_slug": slug, "scientific_name": sci,
                "source": "LILA/WCS Camera Traps", "source_url": WCS_PAGE,
                "image_url": WCS_IMG + fn, "author": "Wildlife Conservation Society",
                "licence": licence_note, "source_type": "camera_trap",
                "country": COUNTRY.get(cc, cc.upper()), "sha256": sha,
                "width": str(res["w"]), "height": str(res["h"]), "_group": f"wcs|{cc}|{loc}",
            }))  # fmt: skip
    return rows


def empty_rows(root: Path, want: int) -> list[dict]:
    """Empty camera-trap frames, mostly Indonesian forest sites, plus Laos."""
    n_lao = want // 3
    chosen = wcs_pick(root, "empty", ["lao"], n_lao, "empty")
    chosen += wcs_pick(root, "empty", ["idn"], want - n_lao + 40, "empty")
    return wcs_download(root, "empty", "Empty (no animal)", "", chosen, want)


# ---------------------------------------------------------------- split + main

def assign_splits(rows: list[dict]) -> None:
    """Deterministic ~50/50 split by whole groups, separately per species and source type."""
    buckets: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        buckets[(r["species_slug"], r["source_type"])][r["_group"]].append(r)
    for (slug, _st), groups in buckets.items():
        total = sum(len(v) for v in groups.values())
        tune = 0
        for g in sorted(groups, key=lambda g: hkey("split", slug, g)):
            part = "tune" if tune < total / 2 else "test"
            if part == "tune" and tune + len(groups[g]) / 2 > total / 2 and tune > 0:
                part = "test"
            for r in groups[g]:
                r["split"] = part
            tune += len(groups[g]) if part == "tune" else 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ed.DEFAULT_IMAGE_ROOT.parent)
    ap.add_argument("--only", default="")
    ap.add_argument("--per-species", type=int, default=50)
    ap.add_argument("--empty", type=int, default=300)
    args = ap.parse_args()
    root: Path = args.root
    (root / "rows").mkdir(parents=True, exist_ok=True)
    only = {s for s in args.only.split(",") if s}
    for slug, label, sci, taxon, wcs in SPECIES:
        if only and slug not in only:
            continue
        rows: list[dict] = []
        if wcs:
            want_ct = args.per_species if taxon is None else args.per_species // 2
            rows += wcs_rows(root, slug, label, sci, wcs, want_ct)
        if taxon:
            rows += gbif_rows(slug, label, sci, taxon, args.per_species - len(rows), root)
        (root / "rows" / f"{slug}.json").write_text(json.dumps(rows))
        print(slug, len(rows), flush=True)
    if not only or "empty" in only:
        rows = empty_rows(root, args.empty)
        (root / "rows" / "empty.json").write_text(json.dumps(rows))
        print("empty", len(rows), flush=True)
    # merge every cached species file in priority order
    order = [s[0] for s in SPECIES] + ["empty"]
    allrows: list[dict] = []
    seen_sha: set[str] = set()
    for slug in order:
        p = root / "rows" / f"{slug}.json"
        if p.exists():
            for r in json.loads(p.read_text()):
                if r["sha256"] not in seen_sha:  # same frame under two classes: keep the first
                    seen_sha.add(r["sha256"])
                    allrows.append(r)
    assign_splits(allrows)
    for r in allrows:
        r.pop("_group", None)
    ed.write_manifest(allrows)
    problems = ed.validate_rows(ed.read_manifest())
    print(f"manifest rows={len(allrows)} problems={len(problems)}")
    for p in problems[:20]:
        print(" ", p)


if __name__ == "__main__":
    main()

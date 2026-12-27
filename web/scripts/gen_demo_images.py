"""Builds the pictures and the credits list of the hosted demo from the licensed photos in demo-data/.

Run from web/:  uv run --python 3.11 --with pillow python scripts/gen_demo_images.py

Reads ../demo-data/MANIFEST.csv, keeps cards A-D whose licence allows redistribution, writes
  public-demo/frames/<id>.jpg   (long edge <= 1100 px, JPEG q78)
  public-demo/frames/<id>-t.jpg (long edge <= 360 px)
  src/hostdemo/photos.json      (one row per picture: card, file, author, licence, source URL)
Frame ids count up in manifest order (A, B, C, D). Card E (staged bad files) and card F (video) are skipped.
"""
import csv
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

WEB = Path(__file__).resolve().parent.parent
DATA = WEB.parent / "demo-data"
FRAMES = WEB / "public-demo" / "frames"
FULL_EDGE, THUMB_EDGE = 1100, 360
CARDS = "ABCD"
# Licences that allow redistribution with credit. CDLA-Permissive-1.0 (Caltech Camera Traps, card C) allows it too.
OK = re.compile(r"^(cc0|cc by(-sa)? \d\.\d|public domain|cdla-permissive-1\.0)$", re.I)
# The manifest keeps only the first 80 characters of an author link, so a few names come from the source pages.
AUTHOR_FIX = {
    "Hystrix_brachyura.JPG": "Prashanthns (Wikimedia Commons user)",
    "This_majestic_tusker_appears_in_the_photos_of_many_travelers_(49694712232).jpg": "shankar s.",
}


def author_of(row):
    for key, name in AUTHOR_FIX.items():
        if key in row["source_url"]:
            return name
    raw = row["author"].strip()
    m = re.search(r"User:([A-Za-z0-9_]+)", raw)
    if m:
        return m.group(1).replace("_", " ") + " (Wikimedia Commons user)"
    return raw


def save(img, edge, path, quality):
    out = img.copy()
    out.thumbnail((edge, edge), Image.LANCZOS)
    out.save(path, "JPEG", quality=quality, optimize=True, progressive=True)


def main():
    FRAMES.mkdir(parents=True, exist_ok=True)
    for old in FRAMES.glob("*"):
        old.unlink()
    rows = [r for r in csv.DictReader(open(DATA / "MANIFEST.csv", encoding="utf-8")) if r["card"][5] in CARDS]
    rows.sort(key=lambda r: (r["card"], r["file"]))
    photos, skipped = [], []
    for r in rows:
        if not OK.match(r["licence"].strip()):
            skipped.append((r["card"], r["file"], r["licence"]))
            continue
        src = DATA / r["card"] / "DCIM" / "100MEDIA" / r["file"]
        img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        fid = len(photos) + 1
        save(img, FULL_EDGE, FRAMES / f"{fid}.jpg", 78)
        save(img, THUMB_EDGE, FRAMES / f"{fid}-t.jpg", 72)
        photos.append({
            "id": fid, "card": r["card"][5], "file": r["file"], "author": author_of(r),
            "licence": r["licence"].strip(), "url": re.sub(r"\s*\(file .*\)$", "", r["source_url"]),
            "note": r["note"],
        })
    (WEB / "src" / "hostdemo" / "photos.json").write_text(json.dumps(photos, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in FRAMES.glob("*.jpg"))
    print(f"wrote {len(photos)} pictures, {size / 1e6:.1f} MB; skipped {skipped}")


if __name__ == "__main__":
    sys.exit(main())

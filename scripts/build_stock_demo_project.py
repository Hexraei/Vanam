"""Build a throwaway project from the REAL licensed photos in demo-data/, STOCK models.

Run from the repo root:
  uv run --python 3.11 python scripts/build_stock_demo_project.py \
      <new_out_dir> <detector.pth> <speciesnet_dir>
Writes <out_dir>/project, cards, backup-root, LOGINS.txt (random passwords, outside the repo)
and timings.json. Cards A-C are imported and analysed with
`detector = "stock"` and `classifier = "stock"`; card D is imported only when VANAM_DEMO_CARD_D=1.
Weights must already be downloaded (docs/RUNBOOK.md, "Use the real models"). Demo data only.
"""
import json
import os
import secrets
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from fixtures.make_app_project import _configure  # noqa: E402

from vanam.analyze import analyze  # noqa: E402
from vanam.cameras import add_camera  # noqa: E402
from vanam.events.fusion import fuse_events  # noqa: E402
from vanam.events.grouping import group_events  # noqa: E402
from vanam.ingest.run import ingest  # noqa: E402
from vanam.project import init_project, open_project  # noqa: E402
from vanam.users import add_user  # noqa: E402

out, det, cls = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
ROOT, CARDS, BACKUP = out / "project", out / "cards", out / "backup-root"
SRC = REPO / "demo-data"
MAP = {"card-A-waterhole": "CARD_A_CAM-01_Waterhole", "card-B-trail": "CARD_B_CAM-02_NightTrail",
       "card-C-road": "CARD_C_CAM-03_RoadCrossing",
       "card-D-fieldphotos": "CARD_D_CAM-01_Waterhole_card2_fieldphotos"}
CARDS.mkdir(parents=True)
for dst, src in MAP.items():
    shutil.copytree(SRC / src, CARDS / dst)
(BACKUP / "second-disk").mkdir(parents=True)
ROLES = ("ranger", "range_officer", "protection", "admin")
pw = {n: "Stock-" + secrets.token_urlsafe(9) for n in ROLES}
init_project(ROOT, name="Vanam Stock-Model Demo")
_configure(ROOT, CARDS)
toml = ROOT / "vanam.toml"
text = toml.read_text(encoding="utf-8")
text = text.replace('detector = "mock"', 'detector = "stock"', 1)
text = text.replace('classifier = "mock"', 'classifier = "stock"', 1)
text = text.replace("[model]\n", "[model]\n"
                    f"stock_detector_weights = {json.dumps(det.as_posix())}\n"
                    f"stock_classifier_dir = {json.dumps(cls.as_posix())}\n", 1)
toml.write_text(text, encoding="utf-8")
p = open_project(ROOT)
timings = {}
try:
    for n in pw:
        add_user(p, n, n, pw[n], actor="demo")
    for c, n in (("CAM-01", "Waterhole"), ("CAM-02", "Night trail"), ("CAM-03", "Road crossing")):
        add_camera(p, c, n, actor="demo")
    cards = [("card-A-waterhole", "CAM-01"), ("card-B-trail", "CAM-02"), ("card-C-road", "CAM-03")]
    if os.environ.get("VANAM_DEMO_CARD_D") == "1":
        cards.append(("card-D-fieldphotos", "CAM-01"))
    for i, (card, cam) in enumerate(cards, 1):
        ingest(p, CARDS / card, camera=cam, label=f"Stock demo card {i}", actor="demo")
    t0 = time.perf_counter()
    analyze(p, actor="demo")
    timings["analyze_seconds"] = round(time.perf_counter() - t0, 1)
    fuse_events(p, group_events(p, actor="demo").run_id)
finally:
    p.close()
logins = "\n".join(f"{n:14s} {w}" for n, w in pw.items()) + "\n"
(out / "LOGINS.txt").write_text(logins, encoding="utf-8")
(out / "timings.json").write_text(json.dumps(timings), encoding="utf-8")
print("built", timings)

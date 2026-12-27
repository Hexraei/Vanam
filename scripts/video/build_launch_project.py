"""Build a throwaway launch-video project from the REAL licensed photos in demo-data/ (mock models).

Run from the repo root:  uv run --python 3.11 python scripts/video/build_launch_project.py <new_out_dir>
Writes <out_dir>/project, <out_dir>/cards, <out_dir>/backup-root and <out_dir>/LOGINS.txt (new random passwords,
outside the repo). Cards A-C are imported and analysed; card D is left for the live import beat.
Mock models only: labels are placeholders. Not for real project data.
"""
import secrets
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))
from fixtures.make_app_project import _configure  # noqa: E402

from vanam.analyze import analyze  # noqa: E402
from vanam.cameras import add_camera  # noqa: E402
from vanam.events.fusion import fuse_events  # noqa: E402
from vanam.events.grouping import group_events  # noqa: E402
from vanam.ingest.run import ingest  # noqa: E402
from vanam.project import init_project, open_project  # noqa: E402
from vanam.users import add_user  # noqa: E402

out = Path(sys.argv[1])
ROOT, CARDS, BACKUP = out / "project", out / "cards", out / "backup-root"
SRC = REPO / "demo-data"
MAP = {"card-A-waterhole": "CARD_A_CAM-01_Waterhole", "card-B-trail": "CARD_B_CAM-02_NightTrail",
       "card-C-road": "CARD_C_CAM-03_RoadCrossing", "card-D-LIVE-IMPORT": "CARD_D_CAM-01_Waterhole_card2_fieldphotos"}
CARDS.mkdir(parents=True)
for dst, src in MAP.items():
    shutil.copytree(SRC / src, CARDS / dst)
(BACKUP / "second-disk").mkdir(parents=True)
pw = {n: "Launch-" + secrets.token_urlsafe(9) for n in ("ranger", "range_officer", "protection", "admin")}
init_project(ROOT, name="Vanam Demo Division", mock=True)
_configure(ROOT, CARDS)
p = open_project(ROOT)
try:
    for n in pw:
        add_user(p, n, n, pw[n], actor="demo")
    for c, n in (("CAM-01", "Waterhole"), ("CAM-02", "Night trail"), ("CAM-03", "Road crossing")):
        add_camera(p, c, n, actor="demo")
    ingest(p, CARDS / "card-A-waterhole", camera="CAM-01", label="Season 1 card 1", actor="demo")
    ingest(p, CARDS / "card-B-trail", camera="CAM-02", label="Season 1 card 2", actor="demo")
    ingest(p, CARDS / "card-C-road", camera="CAM-03", label="Season 1 card 3", actor="demo")
    analyze(p, actor="demo")
    fuse_events(p, group_events(p, actor="demo").run_id)
finally:
    p.close()
(out / "LOGINS.txt").write_text("\n".join(f"{n:14s} {w}" for n, w in pw.items()) + "\n", encoding="utf-8")
print("built")

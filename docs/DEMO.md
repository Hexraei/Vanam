# Demo runbook: laptop (Windows) boot, import, reset

Exact commands for running the demo locally on a Windows laptop with the real stock
models. PowerShell throughout. Tested flow; the same steps work on Linux/macOS with
path syntax adjusted.

## One-time setup (needs network)

```powershell
git clone https://github.com/Hexraei/vanam.git
cd vanam
git checkout ui-ux-design
uv sync --extra stock                                     # Python 3.11+
npm --prefix frontend ci; npm --prefix frontend run build # Node 24, build step only

mkdir weights
curl.exe -L -o weights\MDV6-apa-rtdetr-e.pth "https://zenodo.org/records/15398270/files/MDV6-apa-rtdetr-e.pth?download=1"
python -c "import kagglehub; kagglehub.model_download('google/speciesnet/pyTorch/v4.0.3b/1')"
# copy the downloaded SpeciesNet folder to weights\speciesnet
```

Verify both downloads before first use (must match exactly):

```powershell
Get-FileHash weights\MDV6-apa-rtdetr-e.pth -Algorithm SHA256
# 8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117
Get-FileHash weights\speciesnet\full_image_88545560_22x8_v12_epoch_00153.pt -Algorithm SHA256
# da4a3010e5d47cecd7db4936ddccd7f444ca6024df8e5bbe9cdd624c92277f7f
```

The SpeciesNet download through kagglehub may ask for Kaggle credentials. A verified
copy of the model folder (same sha256) can be copied from another prepared machine
instead; either way, verify the hash.

ffmpeg/ffprobe on PATH is needed only for video cards (CARD_F). Winget:
`winget install ffmpeg`. Everything else runs offline after setup.

## Boot (every demo run)

```powershell
uv run vanam init D:\vanam-projects\demo --name "Demo Division"
```

Edit `D:\vanam-projects\demo\vanam.toml`: set the stock model block, the demo event
gap, and accept the dev thresholds:

```toml
[model]
detector = "stock"
classifier = "stock"
stock_detector_weights = "C:\\path\\to\\vanam\\weights\\MDV6-apa-rtdetr-e.pth"
stock_classifier_dir = "C:\\path\\to\\vanam\\weights\\speciesnet"

[events]
event_gap_seconds = 30

[acceptance]
placeholder_thresholds_accepted = true

[app]
session_idle_minutes = 30
session_max_hours = 12
import_roots = ["E:\\", "C:\\path\\to\\vanam\\demo-data"]   # folders cards may come from
```

(Paths may also be copied into the project as `weights\...` relative entries.)

```powershell
uv run vanam --project D:\vanam-projects\demo camera add CAM-01 --name "Waterhole"
uv run vanam --project D:\vanam-projects\demo camera add CAM-02 --name "Night trail"
uv run vanam --project D:\vanam-projects\demo camera add CAM-03 --name "Road crossing"
uv run vanam --project D:\vanam-projects\demo camera add CAM-04 --name "Video cam"
uv run vanam --project D:\vanam-projects\demo user add oviya --role range_officer
uv run vanam --project D:\vanam-projects\demo user add rani --role ranger
uv run vanam --project D:\vanam-projects\demo user add kannan --role protection
uv run vanam --project D:\vanam-projects\demo serve
```

Open http://127.0.0.1:8090 and log in as **oviya** (range officer). Everyone
sees the review queue, but restricted (person/vehicle) events are hidden from rangers and
visible only to the range officer, protection and admin roles. Rangers also cannot open a
photo until a real model has checked it, so with the mock models they see no photos. CPU inference is roughly 5-25 seconds per photo.

## Import during the demo

Two honest ways, both on the Cards screen:

1. **Upload from this device:** Choose files, pick the photos/videos, set the camera,
   "Upload and prepare". Use this when the files are only on the laptop.
2. **Card path:** insert the SD card, pick it under Detected cards (or type its path,
   e.g. `E:\`; it must be inside one of the `import_roots`), "Import and prepare". Use this to show the real ranger flow.

Then watch the step rail, open the summary, and work the review queue. Importing the
same card twice is safe: files already in the project are reported as duplicates.

## Demo data pack (demo-data/)

The repository's `demo-data/` folder holds the six-card pack used for the demo:
real Indian camera-trap photos (CARD_A, CARD_B), a real US camera-trap sequence
set (CARD_C, Caltech Camera Traps via LILA), clean Indian field photos as a
second card for one camera (CARD_D), staged edge cases (CARD_E), and one real
camera-trap video (CARD_F). Licences and per-file credits are in
`demo-data/ATTRIBUTION.md` and `demo-data/MANIFEST.csv`; keep both with any copy.
The pack is demo material, not accuracy ground truth.

Full-pack rehearsal on this branch (2026-11-29): all 62 files ingested; the 2
byte-identical copies folded onto one stored media each (62 captures over 60
media); 90 analysis frames in total (59 stills + 31 frames extracted from the
CARD_F video); grouping produced 38 events, 37 with species suggestions. Total
model runtime on a 1-CPU / 2 GB box was about 25 minutes.

Frame accounting: 89 of the 90 frames ran through the detector (the text file
named .JPG decodes to nothing, so its frame has no detections), and 88 of those
89 produced classifications. The second gap is eligibility, not an error: the
classifier only runs on animal detections at or above `classify_min_conf` (0.1
in the demo config), and one CARD_C car frame's strong detection was the vehicle
while every animal proposal on it scored below the floor, so nothing on it was
classified. Person and vehicle detections are never classified by design.

## Known behaviors to expect (verified on the pack)

- **Suggestion scores are ranking signals, not probabilities.** The score next to
  a suggestion is the sum of (detection confidence x classifier score) over every
  animal detection in the event, so multi-frame events can score well above 1.0
  (the video event fuses 31 frames). Compare scores within an event, never as
  absolute confidence.
- **The stock classifier path applies no geographic filter.** Vanam classifies
  detection crops with SpeciesNet's classifier step; the geofencing ensemble
  step is not part of that path, and Vanam deliberately does not post-filter by
  the `country` setting. So on some frames the top suggestion is a lookalike
  non-Indian species: on the pack, a chital herd came back with white-tailed
  deer on top, and a clean Kanha leopard field photo came back jaguar at normal
  priority. Most wrong-top events land in Unsure or behind a
  blank top score, where a human corrects them, but a confident miss can pass as
  Normal. Present suggestions as suggestions; never quote them as accuracy.
- **Protection gating works, including on false positives.** All three vehicle
  sequences were correctly restricted to protection/admin. The detector also
  false-positived "person" on a no-animal frame (a camera mounted on a tree) and
  on one empty US sequence, which restricted those events too. Hiding is the
  safe direction, but it means a legitimate empty event leaves the officer queue
  until protection or admin clears it - expect questions about this and answer
  it as a conservative tradeoff, not a feature success.
- **CARD_E staged faults:** identical bytes are reported as duplicates (they
  still appear as extra frames inside the same event); a truncated JPEG can
  partially decode and be analyzed without being flagged; a text file named
  .JPG is ingested but never analyzed and appears in the import summary's
  "left out" listing.
- The pack contains no photo of a person (no suitably licensed one was found),
  so the person-handling path is exercised only through false positives above.

## Reset between runs

```powershell
# stop the server (Ctrl+C), then:
Remove-Item -Recurse -Force D:\vanam-projects\demo
```

and redo Boot. There is no in-app wipe; the project folder IS the data, so deleting it
is the complete reset.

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

Open http://127.0.0.1:8090 and log in as **oviya** (range officer). Only officers and
admins see the **Cards** screen; rangers see the review queue; protection members see
restricted events. CPU inference is roughly 5-25 seconds per photo.

## Import during the demo

Two honest ways, both on the Cards screen:

1. **Upload from this device:** Choose files, pick the photos/videos, set the camera,
   "Upload and prepare". Use this when the files are only on the laptop.
2. **Card path:** insert the SD card, pick it under Detected cards (or type its path,
   e.g. `E:\`), "Import and prepare". Use this to show the real ranger flow.

Then watch the step rail, open the summary, and work the review queue. Importing the
same card twice is safe: files already in the project are reported as duplicates.

## Reset between runs

```powershell
# stop the server (Ctrl+C), then:
Remove-Item -Recurse -Force D:\vanam-projects\demo
```

and redo Boot. There is no in-app wipe; the project folder IS the data, so deleting it
is the complete reset.

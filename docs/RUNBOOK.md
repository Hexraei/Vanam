# Runbook

Status: **proposal-stage software.** Passing a gate below means the automated tests pass. It does
not mean the product is validated on real data, hardware or users (gate G8).

## Setup (one-time, needs network)

```
uv sync            # Python 3.11+, installs pinned dependencies from uv.lock
uv run vanam --help
npm --prefix web ci && npm --prefix web run build   # Node 24; builder only
```
The web build writes `src/vanam/web/static/`, which `vanam serve` serves. It is done
once by whoever prepares the laptop or package; field users never need Node. Without it,
`vanam serve` answers 503 "Frontend not built". After setup, everything runs offline.

## Everyday use

```
uv run vanam init D:\vanam-projects\demo --name "Demo Division"
cd D:\vanam-projects\demo           # or pass --project PATH / set VANAM_PROJECT
uv run vanam camera add CAM-01 --name "Nullah crossing"
uv run vanam ingest --source E:\ --camera CAM-01 --label "Season 1 card 3" --backup-to F:\vanam-copy
uv run vanam batches
uv run vanam verify
uv run vanam backup --to F:\vanam-copy
```

- **An ingest was interrupted** (power cut, closed window, card pulled): rerun exactly the same
  `vanam ingest` command. It resumes the batch and cleans up its own temp files. If files already
  copied are no longer on the source (another card is in the slot), it starts a new batch instead.
  It also starts a new batch if no photo had been copied yet; acknowledge the old, empty one.
- **Ingest ends PARTIAL** (exit code 2): the listed files were not safely imported. Fix the card
  or reader and rerun the same command. If the files cannot be recovered, a range officer or admin
  acknowledges the batch with `vanam batch ack <id> --user <name>`. Until then the batch is
  excluded from reports. An unreadable folder is listed with a `/` at the end; the files inside it
  are unknown, so do not wipe the card.
- **`original_missing` or `original_changed` in that list:** the photo was imported before, but its
  stored copy is gone, cut short or changed. Do not wipe the card. `vanam verify` names the stored file;
  restore it from a verified second copy, then rerun the import.
- **"link(s) on the source were not followed":** the card or folder holds a link to another place.
  Nothing behind it was imported. Import that place itself if its photos are needed.
- **`vanam verify` reports CHANGED or MISSING:** Vanam does not repair anything. Restore the named
  file from a verified second copy (`<backup>/originals/...` has the same relative path).
- **`ORPHAN` or files in `quarantine/`:** leftovers from a crash, or files whose content did not
  match their name. They were moved, never deleted. Inspect them before doing anything.
- **`vanam serve` says a session limit is not set:** add both lines under `[app]` in `vanam.toml`
  (D-064). The numbers here are placeholders; agree the values with the division.
  ```
  [app]
  session_idle_minutes = 30
  session_max_hours = 12
  ```
  Restarting `vanam serve` signs everybody out.
- **The web app says importing a folder is turned off, or that a folder is not allowed:** list the
  folders cards may come from under `[app]` in `vanam.toml`, then restart `vanam serve` (D-066).
  Use the card reader's drive letter to import straight from cards:
  ```
  import_roots = ["E:\\", "D:\\CameraCards"]
  ```
  Do not list a whole system drive: anyone who can import could then copy any folder on it into
  the project. `vanam ingest` on the command line is not limited by this setting.
- **Second copies from the web app** go only to folders listed under `[app]` in `vanam.toml`, or to
  their direct child folders. Use another disk than the project's; Vanam does not check that.
  Restart `vanam serve` after a change (D-120):
  ```toml
  backup_roots = ["F:\\VanamBackup"]
  ```
- **Stopping an import** works until the last file is copied. Press Retry, or import the same card
  again, to carry on. Until then its photos are left out of every count, unless a range officer or
  admin acknowledges the import (D-121).
- **A ranger sees an event but its photo will not load:** a real model has not finished checking
  that photo for people (analysis is still running or failed, or the project uses the mock
  models). Range officers, protection and admins can open it (D-065).
- **The browser shows "request host is not allowed":** open the exact address `vanam serve` prints
  (`127.0.0.1` or `localhost`, with its port), on the same computer. Other names, other computers
  and `--host` with a network address are refused on purpose (D-062, D-063).
- Make test cards with `uv run python tests/fixtures/make_fixtures.py <folder>`.

Security caveat: anyone with operating-system access to the project folder can read the files
directly. OS permissions and disk encryption are the department's responsibility; Vanam's role
checks do not replace them.

## Gates

### G0 Skeleton (M0)
- [x] Package installs with `uv sync`; `vanam --help` works
- [x] Migration 001 applies; it is idempotent; WAL mode and foreign keys are on
- [x] Append-only and no-delete triggers fire (tests in `tests/unit/test_migrations.py`)
- [x] `vanam init` creates config, database and folders and refuses to overwrite
- [x] CI workflow runs ruff, mypy and pytest (`.github/workflows/ci.yml`)
- [x] Fixture generator (synthetic, licence-free)

### G1 Ingest (M1)
- [x] Interrupted resume: simulated crash, a real process kill, and Ctrl-C
- [x] Duplicate content: same card twice adds nothing; same bytes under two names; same bytes on
      two cameras (two captures, one media, flagged)
- [x] Same name, different content: both kept
- [x] Corrupt and truncated source files are preserved byte-for-byte
- [x] Unreadable source file is flagged; the rest continue; the batch is partial
- [x] Source changing mid-copy: retried once, then flagged `source_changed`
- [x] Hash mismatch on copy: flagged, temp removed, no media row
- [x] Crash after rename but before the DB write: adopted on resume
- [x] Stray temp files and wrong-content orphans handled (adopt, delete temp, or quarantine)
- [x] Originals are read-only
- [x] Source card is never modified
- [x] Partial-batch banner, and acknowledgement (role-checked, audited)
- [x] Second copy: hash-verified, recorded per file, never overwrites, "no verified second copy"
      shown until done
- [x] `vanam verify` clean after ingest; reports changed, missing, orphan and temp files and repairs
      nothing

#### MANUAL REAL-CARD CHECKLIST
The automated tests use folders, not hardware. With a real card reader and real camera cards:
- [ ] Swap in a second card at the same drive letter after a stopped import: start an import with
      `--camera`, stop it part-way (Ctrl-C), put in another card and import it without `--camera`.
      A new batch starts, without the first card's camera, and every photo of the second card is
      stored. Put the first card back and import again: its own batch resumes and completes.
- [ ] The same swap in the web app: close the server during an import, swap the card, start the
      server. The import stops and says the card is not the one it started with.
- [ ] The same swap with two cards that hold the same file names, sizes and times (a cloned card
      with another volume serial number): a new batch starts.
- [ ] An unreadable folder on a card (a damaged one, or a test folder with read access denied): the
      import ends PARTIAL and the folder is listed.

#### Synthetic card run (2026-12-26)
**This is not the real-card checklist.** No SD card was available, so the checklist above was
dry-run against folders that imitate cards (`scripts/make_synthetic_card.py`), through the real
web API of a real `vanam serve` (`scripts/run_card_checks.py`, Windows 11, ffmpeg installed, shell
not elevated). The boxes above stay unticked: they need a real card and reader. A `subst` drive
letter held card A, then card B, so the same letter carried different cards. Run it again with
`uv run --python 3.11 python scripts/run_card_checks.py` (about 2 minutes; it uses only a temp folder, the
`subst` letter and the folder ACL it creates, and removes them).

| Item | Result | Evidence (shortened) |
|---|---|---|
| Card at a drive letter is detected via `[app] import_roots` | PASS | `/api/imports/cards` lists `Z:\` |
| Swap a second card at the same drive letter after a stopped import | PASS | stop at 24/629; card B (same names, other content) got a new batch, no camera, 625/625 stored; card A back resumed batch 1 and completed 625/625 |
| Same swap with the server closed during an import | PASS | job failed with "the card ... is not the one this import started with"; card A back + Retry completed the same batch |
| Cards with the same names, sizes and times (clone, other volume serial) | SKIPPED | a `subst` drive has no volume serial (`volume_identity` is None); a byte-different clone with equal names/sizes/times resumed the first batch. Needs a real clone |
| Unreadable folder (read access denied by ACL) | PASS | batch PARTIAL, `DCIM/103RECNX/` listed; after access restored, Retry completed; card unchanged |
| Directory junction pointing outside the card | PASS | listed as "link not followed", nothing outside imported or changed |
| Odd names, reserved names (`CON.JPG`), very long path, zero-byte file, lone-surrogate name | PASS | every file got a state; names with a trailing dot or space cannot be opened and end `source_unreadable` (batch PARTIAL) |
| EXIF cases (missing, year 0001, garbage, wrong year, 2099) | PASS | missing / year 0001 / garbage -> `fs_fallback` with a reason; 2001 and 2099 are kept as `exif` with no note |
| ffmpeg videos with `creation_time` | PASS | both clips `container` time, frames extracted |
| Kill the server mid-import, restart, then Retry | PASS | the job resumed by itself and completed; a stopped import + kill + restart + Retry completed |
| Card pulled mid-copy | PASS (emulated) | folder moved away: batch PARTIAL (604 files `source_unreadable`, job `done`, no `card_removed` code); put back + Retry completed |
| Disk full on a real small volume | SKIPPED | shell not elevated, no VHDX; only the simulated ENOSPC tests passed |
| Removable-drive detection (`GetDriveType` on a real device) | SKIPPED | no removable device |
| Real read errors, eject mid-copy, USB/SD controller behaviour | SKIPPED | hardware only |

**Not covered by software, still to do with a real card:** real USB/SD controller behaviour;
removable-drive detection on a real removable device; real card read errors; ejecting a card
mid-copy (the "pulled" row only moves a folder); a clone with another volume serial; disk full on
a real disk; FAT32/exFAT name rules (a `subst` drive is NTFS); card reader power and speed.
Observations for the owner: a `subst` letter reports no volume serial, so on it only the file
list tells cards apart; a card removed mid-copy ends PARTIAL, and the `card_removed` message is
only given when the card is missing at the start of the copy (`src/vanam/jobs.py` line 362).

### G2 Timestamps (M2)
- [x] EXIF present → `exif` quality, raw string kept, interpreted in the project timezone, stored
      as UTC (DST-aware zones tested)
- [x] EXIF missing, odd or unreadable → `fs_fallback` from the card file time, with the reason (and
      any odd raw value) in `time_note`; no file time either → `unknown`
- [x] Video container time via ffprobe (`utc`/`local` interpretation); falls back when absent
      (the real-ffprobe test runs where ffmpeg is installed, such as CI on Linux)
- [x] Offset preview changes nothing; confirmation needs "y" plus a password; raw values are never
      overwritten
- [x] Offsets are limited by camera, batch and range; unknown-time captures are never offset;
      no stacking; replacement supersedes; stale previews are refused; later imports are not
      auto-corrected
- [x] Drift suggestions report only; camera assignment never reassigns
- [x] Databases created at M1 upgrade to schema 2 (`vanam timestamps` fills their times)

## Timestamps and clock offsets

```
uv run vanam timestamps                    # fill times for old captures; show quality summary
uv run vanam batch set-camera 3 CAM-01     # batch imported without --camera
uv run vanam offset suggest                # cameras with impossible dates (report only)
uv run vanam offset set --camera CAM-01 --camera-shows "2026-03-05 09:00:00" \
    --actual "2026-03-05 09:30:00" --reason "photographed phone clock at pickup" --user ravi
uv run vanam offset list
uv run vanam offset replace 1 --seconds 1700 --reason "re-checked" --user ravi
```
Tip for field staff: at card pickup, photograph a phone clock with the camera trap. That gives an
exact "camera shows / actual" pair.

### G4 Models (M3: mock part)
- [x] Contract tests for `Detector` and `Classifier` (`tests/contract/`) pass for the mock adapters:
      order, one result per input, per-item errors (corrupt, truncated, missing, bad box), output
      ranges, sorted top-k, same-machine repeatability (1e-4), no network calls. Stock adapters are
      skipped until M7.
- [x] `analyze` records `model_run` (components, params, hardware, `is_mock`). Results are shared
      per content. Resume works after a crash in detect or classify with no duplicates. Contract
      violations stop the run. Per-file errors are counted, never fatal.
- [x] Manifest validation and weight-hash/path checks; stock-compatible package runtimes only.
      Actual Sutharshan package absent, its contract smoke remains pending.
- [x] Stock adapters, MDV6-apa-rtdetr-e + SpeciesNet (M7). Same contract suite, skipped
      unless weights are present (VANAM_STOCK_DETECTOR_WEIGHTS / VANAM_STOCK_CLASSIFIER_DIR
      or the vanam.toml keys). See the stock-models section below for setup.

### G6 Review app (React + JSON API, D-053; English only until native Tamil review)
- [x] Every /api route except login and the i18n catalogue requires a session; wrong
      passwords refuse and lock out after repeated failures (scrypt hashes).
- [x] Queue groups protection, uncertain, normal, low, with a Skipped tab and camera filter;
      the mock strip shows on every page while any mock run exists; partial coverage is a chip.
- [x] Review screen: nothing pre-ticked, scores shown as "model score, not a probability";
      Confirm / Wrong ("What is it?", Can't tell) / Empty / Skip / Undo by single keys;
      auto-advance with an Undo toast; all decisions append-only (D-038).
- [x] Writes need the X-Vanam-Token and X-Vanam-Request headers and a matching Origin; signing out
      ends the session on the server; idle and maximum session limits are required settings (D-064).
- [x] Only requests addressed to the app's own loopback host and port are answered; security
      headers on every response (D-062, D-063).
- [x] Restricted (person/vehicle) events never reach roles without permission: queue, event,
      frame and thumbnail routes all check server-side (404).
      Photos no real model has checked yet are refused to rangers too (D-065).
- [x] Blind second review from a persisted, append-only sample.
- [x] Fully offline bundle; Playwright at 1366x768 with axe checks (no violations).
- [ ] Usability session with rangers and a range officer (time per event, errors). Pack
      prepared in `docs/usability/` (not yet run; real-camera checks pending authorised data).
- [ ] Native-reviewed Tamil rendering. TA values deliberately remain English placeholders.

### G3 Video and events (M4)
- [x] Frame extraction from real ffmpeg-generated clips: interval grid plus first and last
      frame, rule recorded in `frame.extract_rule`, probe columns filled once (D-005), resumable,
      missing files regenerated in place (frame rows are append-only; D-034). Skipped where
      ffmpeg/ffprobe are absent (e.g. Windows without ffmpeg installed).
- [x] Gap grouping is deterministic on fixtures: same inputs produce the same event boundaries;
      a gap of exactly `event_gap_seconds` stays in the same event; corrected time wins over
      raw time; cameras group separately.
- [x] Captures from one video stay in one event; a video's duration extends its event's end.
- [x] Unknown-time captures become singleton events with `time_unknown=1`, never grouped.
- [x] A grouping run with review actions is frozen: regrouping starts a new run and leaves the
      reviewed run's events untouched. Retired runs keep their events as history; nothing is
      deleted (D-036). Unknown-camera captures never merge across media or batches (D-037).
- [x] fuse_v1: person/vehicle above `protection_conf` flags the event (priority `protection`);
      animal labels accumulate confidence x score across frames, all labels above
      `suggest_min_score` are written ranked with evidence rows; multi-species events are marked
      `uncertain`. Each event is fused from its own newest covering model run, recorded per
      suggestion. Detection coverage is marked per event (complete/partial/none) so partial
      analysis is never presented as complete. Thresholds are labelled development
      placeholders, refused unless `acceptance.placeholder_thresholds_accepted` is explicitly
      set (default false), and are not validated values.

## Events

```
uv run vanam extract-frames     # needs ffmpeg/ffprobe on PATH; resumes across reruns
uv run vanam group              # needs events.event_gap_seconds; prints the gap used
```

### Visits page: settings it needs

"Prepare visits" starts only when each of these has a value in `vanam.toml`. The page names the
missing ones. Restart `vanam serve` after changing the file.

| Setting | Used for |
|---|---|
| `events.event_gap_seconds` | the gap that starts a new visit; commented out in the template |
| `acceptance.placeholder_thresholds_accepted` | must be `true` while the limits are placeholders |
| `model.classify_min_conf` | the lowest detection score that counts |
| `fusion.protection_conf` | the score at which a person or vehicle restricts a visit |
| `fusion.suggest_min_score` | the lowest combined score that becomes a suggestion |

Videos also need `video.frame_interval_seconds`, and ffmpeg and ffprobe on PATH. Without them,
photos are still prepared and the page says how many videos were not checked.

Limits:

- A changed gap applies to new files only. Run `vanam group` to regroup earlier visits.
- One run reads at most 50 videos. Press "Prepare visits" again for the rest.
- A visit with photos and a video that already has a suggestion, a person or vehicle flag, or a
  review is not combined again when the video is read later.
- Visits prepared with the mock models are not redone when a real model is installed.

## Triage and audit

```
uv run vanam archive                     # preview only
uv run vanam archive --apply             # refuses unless archive.enabled=true AND a
                                         # calibration file exists under calibration/
uv run vanam archive-restore 42 demo-ranger   # one logged action back to pending
uv run vanam audit-sample --size 30      # draws archived frames not sampled before
uv run vanam audit-record 12 empty_confirmed demo-ranger
uv run vanam audit-report                # estimate WITH uncertainty; archived set only
```

## Analysis

```
uv run vanam analyze            # resumes automatically if interrupted
uv run vanam analyze --retry-errors
uv run vanam runs
```
While `[model]` uses `mock`, every output is FAKE and is labelled that way.

Empty-frame rule (D-190, D-220; off by default; proxy-set evidence only, not validated on your
cameras). With `[model] empty_rule = "on"` (needs `classify_input = "frame"` and the stock models;
mock runs are never marked), `analyze` marks photos the model says are empty: weak animal boxes
that the whole-frame classifier calls blank. Events whose photos are all marked, and that nobody
has looked at, leave the "To review" queue and the detection-event counts and appear under the
"Model says empty" tab of Ranger review, on Home as "Model says empty (N)", and as their own line in
the range report. Person and vehicle photos are never marked. Open such an event and press "Put
back in queue" (or answer it as usual) to return it; U undoes the put-back. Nothing is deleted.
Switching the rule on later needs no new model run: `vanam analyze` marks the photos it already
analysed. Setting it back to "off" returns everything to the queue.

Burst reuse gate (D-056, off by default; placeholder settings, not validated). With
`[analysis] reuse_gate = true`, `analyze` sends one frame per static burst to the detector and
records copies for the rest; the summary prints `detector frames` and `frames reused`. Turning
it on starts a new model run. Check it before use:
```
# frames the gate would skip on a labelled LILA-style manifest (no detector involved)
uv run python -I scripts/burst_gate_eval.py --manifest DATA/manifest.csv --root DATA
# same frames analysed twice (gate off = run A, gate on = run B): frame and event agreement
uv run python -I scripts/burst_gate_eval.py --compare-runs --project PROJ --run-a A --run-b B
```
Both modes only read. Run data you did not create with `python -I`.

## Real models are the default (D-170)

```
uv sync --python 3.11 --extra stock
uv run --python 3.11 vanam models fetch     # once, needs internet; resumable, sha256-checked
uv run --python 3.11 vanam models status    # what is present and verified
uv run --python 3.11 vanam init D:\vanam-project --name "My Range"   # real models; --mock for fake
uv run --python 3.11 vanam -p D:\vanam-project sample-data load --accept-placeholders   # optional
uv run --python 3.11 vanam -p D:\vanam-project serve
```

- Weights live in `%LOCALAPPDATA%\vanam\weights` (Windows) or `~/.local/share/vanam/weights`;
  set `VANAM_WEIGHTS_DIR` to move them, or `stock_detector_weights` / `stock_classifier_dir` in
  `vanam.toml` to point at files elsewhere. Never commit them.
- Missing weights: `vanam serve` and `vanam analyze` exit 1 naming the file and `vanam models
  fetch`. The web app shows a banner if the weights vanish while it runs.
- `vanam init ... --mock` (or `detector = "mock"` in `vanam.toml`) is the only way to get the fake
  models. Their runs are labelled MOCK and Reports refuse them. Tests and CI use it.
- `vanam sample-data load` needs no weights: it replays `demo-data/cache/stock-analysis-v1.json`,
  recorded once with the real models on demo cards A-C (`scripts/build_sample_cache.py`). The runs
  are stored as stock-model runs marked `cached_sample`, and the app says so. Card D is left for a
  live import, which then runs the real models.
- If a download stops, rerun `vanam models fetch`; it resumes. If a hash does not match, the file is
  deleted and nothing is loaded.

## Use the real models: manual commands that were run on Windows

Before `vanam models fetch` existed, the stock models were set up by hand:

```
uv sync --python 3.11 --extra stock
# weights go OUTSIDE the repo, e.g. D:\vanam-weights (the Zenodo file is 1.2 GB; check sha256)
curl -L -o D:/vanam-weights/MDV6-apa-rtdetr-e.pth "https://zenodo.org/records/15398270/files/MDV6-apa-rtdetr-e.pth?download=1"
KAGGLEHUB_CACHE=D:/vanam-weights/kagglehub uv run --python 3.11 python -c "import kagglehub; print(kagglehub.model_download('google/speciesnet/pyTorch/v4.0.3b/1'))"
# then: vanam init, vanam sample-data load, vanam serve (see the top of this section)
```

The Kaggle download needed no login here. Expect about 11 s per photo on a laptop CPU. Results
of that run: `docs/STOCK_MODEL_RUN.md`.

## Stock models (M7)

Install the pinned extras and download the weights ONCE (online step); everything after is
offline:

```
uv sync --extra stock
mkdir -p weights
curl -L -o weights/MDV6-apa-rtdetr-e.pth \
  "https://zenodo.org/records/15398270/files/MDV6-apa-rtdetr-e.pth?download=1"
python -c "import kagglehub; kagglehub.model_download('google/speciesnet/pyTorch/v4.0.3b/1')"
# copy the downloaded folder into the project, e.g. weights/speciesnet
```

vanam.toml:

```
[model]
detector = "stock"
classifier = "stock"
stock_detector_weights = "weights/MDV6-apa-rtdetr-e.pth"
stock_classifier_dir = "weights/speciesnet"
```

Verify the downloads before first use (sha256):

```
MDV6-apa-rtdetr-e.pth                              8017129225455be75998195453282f1984aa1c46ebb77b05dd7db97f1bf79117
speciesnet/full_image_88545560_22x8_v12_epoch_00153.pt  da4a3010e5d47cecd7db4936ddccd7f444ca6024df8e5bbe9cdd624c92277f7f
```

Model versions and sources: MegaDetector MDV6-apa-rtdetr-e (Zenodo record 15398270,
Apache-2.0) and SpeciesNet v4.0.3b model folder via the speciesnet 5.0.6 package
(google/cameratrapai, Apache-2.0; kaggle.com/models/google/speciesnet).

Then `uv run vanam analyze` runs the stock models. The contract tests exercise the stock
adapters when the weights exist (set VANAM_STOCK_DETECTOR_WEIGHTS and
VANAM_STOCK_CLASSIFIER_DIR), and skip cleanly when they do not. Licences and the AGPL
dependency caveat are recorded in docs/DECISIONS.md (D-040).

Faster runs (D-057). On a laptop with an NVIDIA GPU, install a CUDA build of torch into the
project environment, then add to `[model]`:

```
device = "auto"            # cuda when a GPU is usable, else cpu ("cuda" refuses without one)
# max_crops_per_frame = 2  # optional, off by default; not validated for accuracy yet
# max_crops_per_burst = 2  # optional, off by default: species model sees only the best 2
                           # boxes of each burst (crop_burst_window_seconds, default 10)
```

Measured on an RTX 3050 6 GB laptop: about 0.2 s per frame for the detector on the GPU,
against about 24.6 s per frame on the same laptop's CPU. Best 2 boxes per burst cut a
150-burst Caltech run from 950 s to 107 s with no species accuracy lost (US data; check on
your own cameras before relying on it). `scripts/measure_vanam.py`
(docs/MEASURE.md) re-measures on any machine.

### NVIDIA RTX 50xx (Blackwell, sm_120): CUDA 12.8 build of torch

The locked torch (PyPI) is a CPU build on Windows and has no kernels for RTX 50xx cards. Use a
separate virtual environment with the cu128 wheels and run it WITHOUT letting uv re-sync (a sync
puts the locked CPU torch back). CI stays on CPU and has no GPU extra. Commands (PowerShell, from
the project checkout; checked on an RTX 5050 laptop, torch 2.11.0+cu128):

```
uv venv --python 3.11 C:\vanam-gpu-venv
uv pip install --python C:\vanam-gpu-venv\Scripts\python.exe --index-url https://download.pytorch.org/whl/cu128 torch torchvision
uv pip install --python C:\vanam-gpu-venv\Scripts\python.exe -e ".[stock]"
C:\vanam-gpu-venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

Then set `device = "auto"` (or `"cuda"`, which refuses to start without a GPU) under `[model]` and
run vanam from that environment, never with a plain `uv run`:

```
$env:VIRTUAL_ENV = "C:\vanam-gpu-venv"
uv run --active --no-sync vanam analyze ...
# or directly: C:\vanam-gpu-venv\Scripts\vanam.exe analyze ...
```

One laptop, one run, 20 photos: detector about 0.13 s/photo on the GPU against 6.8 s on CPU. The
classifier now decodes each photo once and takes whole photos in batches, so it gains more from the
GPU than the per-box version did. Not a benchmark.


## Evaluate on a labelled set

`vanam eval` runs the stock detector and classifier over the labelled public photos in
`eval/MANIFEST.csv` (fetch them first with `scripts/fetch_eval_data.py`; see `eval/README.md`) and
scores each photo against its label. It needs no project folder. Point it at the weights the same
way the contract tests do:

```
set VANAM_STOCK_DETECTOR_WEIGHTS=D:\vanam-weights\MDV6-apa-rtdetr-e.pth
set VANAM_STOCK_CLASSIFIER_DIR=D:\vanam-weights\speciesnet
vanam eval --labels eval/MANIFEST.csv --images-root D:\vanam-eval-data\images --split tune --variant fixed --device cuda --out runs\fixed
```

- `--variant fixed` classifies the whole frame with the country filter (the app's default);
  `baseline` classifies a crop of each box with no filter (the earlier behaviour).
- `--split tune|test|all`. The `test` split is locked: report it, never use it to choose settings.
- `--limit-per-species N` is for a quick check. `--device cuda` stops with an error if there is no
  GPU, so a run never claims GPU speed it did not have.
- The run appends to `results.csv` as it goes. If it stops, run the same command again: finished
  photos are skipped. A folder holds one variant; use a new `--out` for the other.
- It writes `results.csv` (one row per photo), `run_meta.json` and `report.md`. The report gives
  per-species exact and rolled-up recall with counts, camera-trap and field photos separately,
  top confusions, empty-frame false alarms, and a calibration table. It has no single accuracy
  number on purpose, and it is not validation for any other site.
- `--exclude eval/EXCLUDED.csv` drops the listed bad rows (not the right animal, dead, tiny, wrong label,
  duplicate; see `eval/README.md`). It is never applied by default, and the report header says
  whether exclusions were applied and how many rows they removed.
- `--rescore runs\fixed\results.csv --out runs\fixed_clean [--exclude eval/EXCLUDED.csv]` rebuilds
  the report from an existing `results.csv` without running any model (no GPU, no weights).
- Exit codes: 0 done, 2 bad input (missing file, unknown option value), 1 the models could not run.

## Learning-loop commands (M10)

See `docs/PHASE0.md` for order, required labels, authority, commands and limitations.
All split proportions/buffer/seed are required config, with no silent production defaults.
`vanam splits assign`; `vanam export dataset NEW_FOLDER`; `vanam dataset-invalidations`;
`vanam calibrate`; `vanam model register PACKAGE`; `vanam model predict CANDIDATE OFFICER`
(trusted, append-only prediction sets on frozen test frames); `vanam compare-models --set-a A
--set-b B` (raw JSON accepted for exploration only); `vanam model
licence-approve|activate|rollback`. Activation refuses evaluations not built from trusted
prediction_set rows: user-authored prediction JSON alone can never gate activation.
Use each command's `--help` for exact arguments. Dataset exports are reference/label manifests,
not cropped images. Frozen labels remain local; calibration labels are never training input.
The model comparison currently supports event classifiers only, not detector box evaluation.
Activation does not retrain and never happens automatically. Registry activation is read by
subsequent analysis. Package loaders never execute arbitrary package-supplied Python.

### G7A automated coverage, not real-data validation

- [x] Consent gate, restricted exclusion, reject-only crop exclusion, explicit crop labels only.
- [x] Undo invalidation ledger and immutable snapshots; permission/privacy reconciliation.
- [x] Persisted whole-event/hash groups, temporal buffer chains, unknown-camera isolation.
- [x] Calibration refuses frozen frames and mock/unanalyzed runs; officer approval required.
- [x] Frozen classifier comparison: exact coverage, class/camera metrics, event miss regression.
- [x] Activation role/licence/evidence gates; audit, baseline check and one-action rollback.
- [x] Explicit box-specific correction, seeded independent second-review CLI and disagreement ledger.
- [x] Actual delivered-package contract run (SpeciesNet 4.0.3b and always-crop 4.0.3a).
- [x] Trusted prediction loop with real packages: register -> predict -> compare ->
      licence gate -> activate -> registry override -> rollback, plus tampered-hash refusal.
- [x] Blind second-review mode in the review screen, from a persisted sample (independence
      and restricted-event refusals enforced server-side).
- [ ] Detector frame/box recall and probability calibration diagnostics on local held-out data.

### G8 Phase 0

Procedure pack: `docs/PHASE0.md`. **NOT PASSED**: needs real department-authorized data,
independent sampling/calibration, office hardware records and real ranger usability checks.
Stock adapter contract success and synthetic tests are not substitutes.


## Verified build checks, 2026-11-29

Default environment (no stock weight variables): `uv run pytest -q` passes 300 tests,
with 13 stock contract tests skipped because weights are not configured. Ruff and mypy
are separate checks. Explicit downloaded-weight checks are separate, not contradictory:

```
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
VANAM_STOCK_DETECTOR_WEIGHTS=/path/MDV6-apa-rtdetr-e.pth \
uv run pytest tests/contract/test_model_contract.py -q -k 'stock and detector'
# 7 passed, 19 deselected

OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
VANAM_STOCK_CLASSIFIER_DIR=/path/speciesnet \
uv run pytest tests/contract/test_model_contract.py -q -k 'stock and classifier'
# 6 passed, 20 deselected

OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
VANAM_SPECIESNET_A_DIR=/path/speciesnet-4.0.3a VANAM_SPECIESNET_B_DIR=/path/speciesnet \
uv run pytest tests/integration/test_candidate_loop.py -q
# 2 passed (real packages, trusted end-to-end loop)
```

Measured test environment: Linux CPU, Python 3.11.18, torch 2.15.0, torchvision 0.29.2,
PytorchWildlife 1.3.1, speciesnet 5.0.6. Model folders v4.0.3b (adapter version
4.0.3b+vanam-crop-v1, D-051) and v4.0.3a always_crop (plain version, publisher crop
path; classifier sha256 d099632044e92a0446869e06e5eb282e24706d5266b4acf5b42f5f23e2b50ade).
D-052 prefers the 4.0.3a publisher crop path as the evaluation baseline candidate;
no existing results are reattributed. Adapter contract success is not accuracy validation.
The downloaded full-image classifier is explicitly cropped for Vanam's detection-box
contract. This differs from upstream full-image preprocessing expectations; evaluate
on local data before treating it as an appropriate operational baseline.

Weight sources: https://zenodo.org/records/15398270 and
https://www.kaggle.com/models/google/speciesnet . Upstream recipe:
https://github.com/google/cameratrapai . Zenodo's collection licence says CC BY 4.0,
so weight-level licence interpretation remains open, alongside D-043's AGPL dependency
closure. The stack is not distribution-cleared.

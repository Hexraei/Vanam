# Vanam

Proposed pipeline: AI reviews camera-trap photos and videos first, so forest staff review only
what matters. Insert an SD card, get a review-ready worklist.

> **Status: proposal and early code.** Nothing here is field-tested or validated. Vanam makes no
> claim about accuracy, speed, time saved or adoption by any forest department.

## What works today (milestones M0 to M3)

- `vanam init`: creates a project folder with config, a SQLite database and storage folders.
- `vanam ingest`: copies a card into the project with SHA-256 checksums.
  - Every file seen is logged, including files that could not be read.
  - Files are stored under content-derived names, so duplicate filenames never overwrite anything.
  - Content already in the project is not stored twice. Re-importing the same card adds nothing.
  - Ingest resumes after a crash or interruption. A partial import is flagged and is never
    silently merged.
  - Originals are kept read-only. The source card is never modified.
- `vanam verify`: re-hashes originals and reports problems loudly. It never repairs anything.
- `vanam backup` and `ingest --backup-to`: write hash-verified second copies.
- `vanam batches` and `vanam batch ack`: show batch status and the partial-import banner.
- Capture times are read at ingest (EXIF, or the video container time) with their quality
  recorded. Fallbacks are labelled and never shown as true capture times.
- `vanam offset`: per-camera clock-drift offsets with a preview and an explicit confirmation.
  Raw times are never overwritten.

- `vanam analyze` and `vanam runs`: run a detector and classifier through the model interfaces
  (`src/vanam/models/api.py`). Only **mock** models exist so far. Their outputs are fake, and
  every run says so.
- `vanam extract-frames`: still frames from videos with ffmpeg (first and last frame always
  included; the rule is recorded). Needs ffmpeg/ffprobe installed.
- `vanam group`: groups captures into events per camera using `events.event_gap_seconds`
  (required; 300 s is a development placeholder, not a validated value), then fuses detections
  into ranked event suggestions (fuse_v1). Thresholds in `[fusion]` are placeholders.
- `vanam serve`: the local review app. Log in with a `vanam user add` account, then work the
  queue: protection events first, Accept / Correct / Skip / Mark empty / Undo, all append-only.
  English only for now (Tamil in M8).
- `vanam archive` / `archive-restore` / `audit-sample` / `audit-record` / `audit-report`:
  auto-archive preview and apply, per-event restore, and audit sampling of archived frames.
  Auto-archive REFUSES unless a calibration file exists under `calibration/` AND
  `archive.enabled = true` in vanam.toml (a range officer's switch, default false). Archive is
  a database state only - files are never moved or deleted - and only pending events with
  complete analysis coverage and no detection above the calibrated threshold qualify. The
  audit report states its estimate with uncertainty and covers the archived set only.

Stock models (M7): MegaDetector MDV6-apa-rtdetr-e and the SpeciesNet classifier plug in
behind the same Detector/Classifier contract (`uv sync --extra stock`, local weights only;
see docs/RUNBOOK.md). Nothing is ever auto-deleted. Not built yet: privacy roles and Tamil
UI (M8), exports (M9), calibration and feedback loop (M10).

## Quick start

```
uv sync
uv run python tests/fixtures/make_fixtures.py demo/card     # synthetic test card
uv run vanam init demo/project --name "Demo"
uv run vanam --project demo/project ingest --source demo/card --label "demo card"
uv run vanam --project demo/project verify
uv run pytest
```

See `docs/RUNBOOK.md` for operations and gates, `docs/DECISIONS.md` for design decisions, and
`docs/CONTEXT.md` for the full build context.

## Licence

Vanam's own code is Apache-2.0 (see `LICENSE`). Model components planned for later milestones
have their own licences. One optional component (IND-ADS-v1, CC BY-NC 4.0) is non-commercial and
evaluation-only. So the whole stack must not be described as "open source" without that caveat.

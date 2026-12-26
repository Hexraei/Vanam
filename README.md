# Vanam

Proposed pipeline: AI reviews camera-trap photos and videos first, so forest staff review only
what matters. Insert an SD card, get a review-ready worklist.

> **Status: proposal and early code.** Nothing here is field-tested or validated. Vanam makes no
> claim about accuracy, speed, time saved or adoption by any forest department.

## One product line

Vanam is one product line: the Python backend in `src/vanam` plus the Figma-designed web app in `web/` as the only UI (the older `frontend/` is being retired). Run it with `uv run --python 3.11 vanam serve`, which serves the review app on `127.0.0.1`. The web app must be built once first (`npm --prefix web ci && npm --prefix web run build`, Node 24, builder only).

## Implemented on the M4 feature branch (not field validated)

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
  (`src/vanam/models/api.py`). Mock outputs are fake and labelled. Stock MDV6 RT-DETR
  and SpeciesNet adapters run with separately downloaded weights, offline after setup.
- `vanam extract-frames`: still frames from videos with ffmpeg (first and last frame always
  included; the rule is recorded). Needs ffmpeg/ffprobe installed.
- `vanam group`: groups captures into events per camera using `events.event_gap_seconds`
  (required; 300 s is a development placeholder, not a validated value), then fuses detections
  into ranked event suggestions (fuse_v1). Thresholds in `[fusion]` are placeholders.
- `vanam serve`: the local review app (React frontend + JSON API). Needs the frontend built
  once (`npm --prefix frontend ci && npm --prefix frontend run build`, Node 24, builder only).
  Log in with a `vanam user add` account and work the queue by keyboard: protection events
  first, Confirm / Wrong / Empty / Skip with Undo, all append-only. English UI, EN/TA catalog
  scaffolding and reviewed-source English species names.
  Tamil values remain English placeholders until native review; no Tamil translation claimed.
- `vanam archive` / `archive-restore` / `audit-sample` / `audit-record` / `audit-report`:
  auto-archive preview and apply, per-event restore, and audit sampling of archived frames.
  Auto-archive REFUSES unless a calibration file exists under `calibration/` AND
  `archive.enabled = true` in vanam.toml (a range officer's switch, default false). Archive is
  a database state only - files are never moved or deleted - and only pending events with
  complete analysis coverage and no detection above the calibrated threshold qualify. The
  audit report states its estimate with uncertainty and covers the archived set only.

Stock models (M7): MegaDetector MDV6-apa-rtdetr-e and the SpeciesNet classifier plug in
behind the same Detector/Classifier contract (`uv sync --extra stock`, local weights only;
see docs/RUNBOOK.md). Nothing is ever auto-deleted.

- Privacy roles hide restricted imagery, including direct image URLs. Automatic person/vehicle
  detection flags captures restricted. The exact protection/admin role policy is provisional.
- Range CSV/HTML and Camtrap DP 1.0.2 table-schema exports, with mock refusal and missing-field
  checklists. Passing local schema fixtures does not prove interoperability with another system.
- Persisted leakage-aware splits, consent-gated immutable label manifests and undo invalidations.
  Frozen test labels stay local. Event labels never become crop training labels by inference.
- Frame-labelled calibration, event-classifier candidate comparison, authenticated manual
  activation/rollback and a manifest/hash-checked stock-compatible package loader.
- `vanam benchmark` records same-machine timings; `docs/PHASE0.md` is the real-data trial plan.

Box-specific corrections are explicit optional annotations. Independent second-review
sampling/recording is available through authenticated CLI commands.

Still not complete: native-reviewed Tamil, a dedicated second-review UI,
detector ground-truth evaluation, probability calibration diagnostics, and integration of
Sutharshan's actual package (not yet received). G8 is NOT passed. Archive is disabled by
default. Operating thresholds and department authority remain local decisions.

## Burst reuse gate (off by default, not validated)

`[analysis] reuse_gate = true` in vanam.toml makes `vanam analyze` detect once per static burst:
a follow-up frame of the same burst (stills of one camera a few seconds apart, or frames of one
video) that looks nearly identical to the last frame sent to the detector reuses that frame's
detections and classifications instead of running the models again. Every copy is recorded
(`frame_reuse`, `detection_copy`; D-056), copied person/vehicle detections still restrict the
capture, and copied boxes are never exported as training crops. It is **off by default**.

Measured so far, outside Vanam on 2,377 labelled LILA images (Snapshot Serengeti S4 and Caltech
Camera Traps, 840 whole sequences, half of them empty): with the placeholder settings
(z=1.0, max_change=0.02) 23.7% of all frames (37% of follow-up burst frames) would skip the
detector; reused pairs with ground-truth box counts disagreed 0 times in 16 pairs (a small
check); the gate cost about 2 ms per frame plus about 9 ms JPEG decode at 320x240 on a
4-core CPU. Copied boxes can lag a moving animal (presence right, position stale).

NOT validated: agreement with the real MegaDetector between a full and a gated run, and any
Indian footage. The settings are development placeholders. Check them on your own footage
with `scripts/burst_gate_eval.py` (manifest mode, or `--compare-runs` on two runs) before
turning the gate on.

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
have their own licences. The optional stock dependency closure currently includes
AGPL packages, including runtime imports on the classifier path. See D-043 in
`docs/DECISIONS.md`; the stock stack is NOT distribution-cleared. One optional component (IND-ADS-v1, CC BY-NC 4.0) is non-commercial and
evaluation-only. So the whole stack must not be described as "open source" without that caveat.

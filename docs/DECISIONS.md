# Decisions log

Records where the implementation interprets, extends or departs from `docs/CONTEXT.md`.
Items marked **FLAG** touch a [DECIDED] requirement or need Navin's confirmation.

## M0 / M1 (28 Nov 2026)

**D-001 Repo layout.** Code sits at the repo root (`src/vanam`, `tests`, `docs`) rather than in a
nested `vanam/` folder, because the repo already *is* `vanam`. `docs/CONTEXT.md` is the build
context file (moved from `Vanam_Build_Context-9f69b76b.txt`). Project roots on disk add a
`quarantine/` folder to the section 9.2 layout (see D-008).

**D-002 `tzdata` dependency.** Windows Python has no system time-zone database, so
`zoneinfo.ZoneInfo("Asia/Kolkata")` fails without the `tzdata` package. Added as a runtime
dependency (works offline once installed).

**D-003 What counts as "the same card imported twice". FLAG.** Section 2.3 says dedupe stops the
same file or card being imported twice. Section 10 step 1.3 says known content gets a *new
capture* per occurrence. Read together, the implementation treats known content like this:
- Same content (SHA-256) **and** same original relative path **and** same camera (both NULL counts
  as the same) as an existing capture → a re-import of the same occurrence. The ledger row is
  marked `duplicate` and linked to the existing capture. No bytes are copied and no new capture is
  created, so re-inserting a card does not double the event counts.
- Otherwise (another camera, another path, another name) → a new capture with
  `was_duplicate_content=1`. If the other captures are on a different camera, Vanam flags it as a
  possible mislabelled card (CLI message plus `audit_log` action `flag_cross_camera_duplicate`).
  Both captures are kept.

Edge case: two *different* cards, both ingested **without** a camera code, holding a byte-identical
file at the same path are treated as one occurrence. Real camera-trap photos are essentially never
byte-identical across cameras, so this seems acceptable. Assigning camera codes at ingest avoids it.

**D-004 `backup_copy` table (schema addition).** Section 10 step 1.8 asks for second-copy results to
be recorded per file, but section 6 has no table for them. Added `backup_copy` to migration 001,
since no database exists outside development yet. Batch status shows "NO VERIFIED SECOND COPY"
until every file of the batch has a `verified` row.

**D-005 `media` immutability is "identity immutable, probe fields fill-once".** Section 6 asks for
UPDATE/DELETE triggers on `media`. `width/height/duration_s/fps` cannot be known at ingest without
`ffprobe` (video), so the trigger allows each probe field to change only from NULL to a value.
`sha256`, `kind`, `size_bytes`, `stored_relpath` and `created_at` never change. Deletes are always
refused.

**D-006 Extra no-delete triggers.** `capture`, `import_batch`, `ingest_file` and `backup_copy`
rows can change state but can never be deleted (section 6: no hard deletes). Migration tests cover
every trigger.

**D-007 Timestamps deferred to M2.** M1 stores `timestamp_quality='unknown'`,
`captured_source='none'` on every capture and never guesses. The source file's mtime is kept in
`ingest_file.src_mtime_ns`, because the card is gone after ingest. M2 reads EXIF from the stored
original and uses that mtime for `fs_fallback`.

**D-008 Crash leftovers.** On every ingest start, while holding the lock:
- A stray temp file whose content matches its name is adopted: it is renamed into place and then
  reused when ingest reaches its source file.
- Any other temp file is deleted. Only temp files are ever deleted.
- A content file with no `media` row and the right hash is kept as a verified orphan and reused.
- A content file with the wrong hash is moved, never deleted, to `quarantine/`, and the move is
  audited.
- At placement, an existing destination with wrong content is also quarantined.

**D-009 Resume identity.** Rerunning `vanam ingest` with the same resolved source path resumes the
newest `interrupted` or `partial` batch that has not been acknowledged. Files already
`copied_verified`, `duplicate` or `skipped_type` are skipped; everything else is retried. If the
same card appears under a different drive letter, a new batch starts and D-003 dedupe prevents
duplicate captures; the old batch stays visible as interrupted. Resuming with a different
`--camera` is refused.

**D-010 Concurrency and dead-process detection.** Ingest holds an OS file lock
(`<project>/.ingest.lock`, via `msvcrt.locking` / `fcntl.flock`), which the OS releases if the
process dies. Any batch still `running` when a new ingest takes the lock must belong to a dead
process, so it is marked `interrupted` (audited). `os.kill(pid, 0)` was rejected because on
Windows it terminates the target process. A real-process kill test (`tests/integration/test_real_kill.py`) covers
this path.

**D-011 Users and acknowledgement.** Passwords use stdlib `hashlib.scrypt` (n=2^14, r=8, p=1,
16-byte salt), which section 6 allows, so no extra dependency is needed. Minimum length is 8, so a
PIN is not enough. Lockout after 5 failures for 15 minutes is [RECOMMENDED]; revisit in M8.
Acknowledging a partial batch requires password authentication and the `range_officer` or `admin`
role, matching the rule for model activation in section 7A.6. Rangers cannot acknowledge.

**D-012 Batch-scoped verify, backup and second-copy status use `ingest_file.media_id`.** They cover
every file on that card, including content first stored by an earlier batch, not only captures the
batch created.

**D-013 Audit granularity.** Batch lifecycle (started, resumed, interrupted, finished,
acknowledged), quarantine moves, cross-camera flags, users, cameras, logins that fail, and backup
runs go to `audit_log`. Per-file ingest states are recorded in the `ingest_file` ledger and are not
duplicated into `audit_log`.

**D-014 Fixtures are generated, not committed.** `tests/fixtures/make_fixtures.py` draws synthetic
JPEGs with Pillow. They carry no third-party licence, no department data and no people. Videos are
**placeholder bytes**, because ffmpeg is not installed on the dev machine; real short clips are
needed before M4.

**D-015 Tools missing on the dev machine.** `exiftool`, `ffmpeg` and `ffprobe` are not installed.
They are not needed for M0/M1. M2 will use Pillow EXIF when exiftool is absent (as section 5
allows). M4 needs ffmpeg.

**D-016 Ingest does not decode media.** Corrupt and truncated files are archived byte-for-byte
like any other file. Decode failures surface at analysis (M3) as per-item errors.

**D-017 Directory fsync** after rename runs on POSIX only. Windows cannot open a directory for
fsync, and NTFS journals the rename.

**D-018 CLI exit codes.** `ingest`: 0 complete, 2 partial, 1 error. `verify` and `backup`: 1 if
any problem is found.

## M2 (28 Nov 2026)

**D-019 Capture time stored with its provenance (migration 002 adds `capture.time_note`).**
- `captured_raw` is the exact string the time came from: EXIF `DateTimeOriginal`, the container
  `creation_time`, or, for `fs_fallback`, the card file's mtime rendered in UTC.
- `time_note` explains every fallback (no EXIF, unreadable image, no container time) and keeps any
  odd raw value that was seen but not used (for example `'0000:00:00 00:00:00'`). That way nothing
  read from the file is lost.

Times are read at ingest from the stored original. Captures imported before M2 are filled by
`vanam timestamps`. It only touches captures that were never read, and it audits the run.

**D-020 Only `DateTimeOriginal` is used for images.** `DateTime` (0x0132) and `DateTimeDigitized`
are not used as substitutes. Subsecond tags are ignored: times are stored at second precision.
Reading is done with Pillow, which §5 allows when exiftool is absent. exiftool support is deferred
until real camera files show something Pillow misses (a Phase 0 check). This avoids shipping a code
path we cannot test here.

**D-021 Accepted EXIF formats.** `YYYY:MM:DD HH:MM:SS` and `YYYY-MM-DD HH:MM:SS`, with optional
fractional seconds and trailing NULs. Anything else, including impossible dates, is treated as
"not usable". It is recorded in `time_note` and the capture falls back.

**D-022 Video container time is UTC by default.**
- `[timestamps] video_container_time = "utc"` is [RECOMMENDED] because the MP4 format specifies
  UTC. Some cameras write local wall time instead; set `"local"` for those after checking a real
  clip (Phase 0).
- Epoch placeholder years (1904, 1970) count as "not set".
- ffprobe is not installed on the dev machine. The real-ffprobe test runs in CI on Linux, where
  ffmpeg is installed.

**D-023 `fs_fallback` uses the source card's mtime** recorded at ingest (`ingest_file.src_mtime_ns`).
On FAT cards this time is written by the camera clock and converted by the OS using the PC's
timezone, so it is low quality. It is labelled as `fs_fallback` everywhere and never shown as a
capture time.

**D-024 Clock-offset rules.**
- The operator gives seconds directly, or a clock reading (`--camera-shows` / `--actual`, where
  offset = actual - shown), plus a reason and their user name.
- A before/after preview is always shown, with sample times in project local time.
- Confirming needs an explicit "y" **and** the user's password. Any authenticated role may confirm.
  The `confirmed_by` user and the full list of affected capture ids are audited.
- Scope: one camera, optionally one batch and/or a time range. The range is inclusive and compared
  with the *uncorrected* camera time.
- An offset applies to exactly the captures in its preview. If the set changed since the preview
  (for example a new import), confirmation is refused. Captures imported later are **not** corrected
  automatically; they need their own confirmed offset (§10 step 2: never automatic).
- `fs_fallback` captures are included, because the card's file times come from the same camera
  clock. Captures with no time at all are never offset.
- Offsets never stack. If any capture in scope already has an active offset, `offset set` is
  refused; `offset replace <id>` creates a new row with the same captures and marks the old row
  `superseded_by` (the only change the trigger allows). Old values stay readable.
- `vanam offset suggest` lists cameras with dates before `[timestamps] earliest_plausible` (a
  placeholder, default 2015-01-01) or in the future. It changes nothing.

**D-025 Camera assignment after ingest.** `vanam batch set-camera <batch> <code>` sets the camera
of a batch imported without one, and of its captures. It runs cross-camera duplicate checks and is
audited. It refuses to *reassign* a batch that already has a camera. Correcting a mislabelled card
is a separate, later decision because it affects events and reviews.

## M3 (28 Nov 2026)

**D-026 `frame_analysis` table (migration 003).**
- §6 can't record "frame analysed, found nothing" or "frame failed in this run": detection rows
  exist only when something was found. Without that, `analyze` could neither resume nor tell
  analysed frames from unanalysed ones. `frame_analysis` holds one row per (frame, run, stage)
  with state `done` or `error`.
- The same migration adds a partial unique index: exactly one still frame per image, because
  `frame_index` is NULL for stills and NULLs are distinct in UNIQUE.
- Model runs, frames, detections, classifications and `frame_analysis` rows are never deleted.
  Detections and classifications are never edited.

**D-027 What "unanalysed" means.**
- A frame is unanalysed if no run with the *same configuration* (detector `ComponentInfo`,
  classifier `ComponentInfo`, and params) has a detect row for it. Params are
  `classify_min_conf`, `country`, `admin1` and the model specs.
- A different model or threshold starts a new run over all frames. Old runs stay readable.
- Frames that errored are not retried automatically; `--retry-errors` re-attempts them.
- An unfinished run with the same configuration is resumed, not duplicated.
- Detect and classify are separate passes, each recorded per frame, so a crash in either resumes
  cleanly (tested with simulated crashes in both passes).
- Classify errors inside a *finished* run are not retried yet. That only matters for real models
  (for example out-of-memory) and will be added in M7 if needed.

**D-028 Analysis unit and video.**
- Stills get one `frame` row (`frame_index` NULL, `extract_rule='still'`) per content. Results are
  therefore shared by every capture of that content (§10 step 4).
- Videos are not analysed until frames are extracted in M4; `analyze` reports how many are waiting.
- A capture becomes `analyzed` once every frame of its media has a successful detect row.

**D-029 The pipeline enforces the model contract.** Wrong result count, results for other paths
or boxes, malformed detections, or unsorted or out-of-range scores stop the run with an error, and
nothing from that batch is stored. Per-item `error`s are recorded and counted; they are never
fatal.

**D-030 Mock adapters.**
- Outputs are a seeded function of file *content* (plus the box, for the classifier). Renamed
  copies therefore get identical fake results.
- Images are fully decoded first, so corrupt or truncated files give per-item errors like a real
  model would.
- The classifier emits 5 real Indian taxon names with fake scores, so label mapping and the UI get
  exercised later.
- `model_run.is_mock=1`; the CLI prints "MOCK MODEL: outputs are fake" before and after; `vanam
  runs` labels the run MOCK. Export refusal arrives with export (M9).

**D-031 `[model] classify_min_conf` must be set.** New projects get `0.1` written into
`vanam.toml` with a comment saying it is a development placeholder, not validated. Projects
created before M3 lack the key, so `analyze` refuses and explains (no silent default).
`country = "IND"` is in the config ([RECOMMENDED], §10 step 4).

**D-032 `model_run.adapter`** is `mock` if either component is a mock. Otherwise it is `package` if
either component is a package, else `stock`.

**D-033 Lock acquisition waits briefly (fix for an intermittent Windows CI failure).**
- `test_real_kill` failed once on Windows CI with "another Vanam ingest is running".
- Root cause:
  - On Windows a venv's `python.exe` is a launcher that runs the real interpreter as a child
    process. The test killed the launcher, so the interpreter holding the lock died a moment later.
  - Windows then releases a dead process's byte-range locks asynchronously; the LockFileEx docs
    say the timing "depends upon available system resources".
  - The test re-ran ingest immediately and sometimes lost that race.
- Fixes:
  1. The test now kills the interpreter itself, using the PID it reports.
  2. `ProjectLock` retries for up to 5 s (polling every 0.1 s) before reporting a concurrent run.
     This also spares users a false "already running" message when they rerun right after a crash.
**D-034 Frame recovery regenerates files in place; frame rows are never removed.**
- The schema makes frame rows append-only (trigger "frame rows are never deleted").
- Frames are derived data, regenerable from the original, so when an indexed frame file is
  missing from disk, extract-frames re-renders it at the row's recorded t_offset_s and reuses
  the row. No delete-and-reinsert path exists.
- Extraction details: ffmpeg fps filter for the interval grid plus a -sseof pass for the final
  frame (the spec's "always include the first and last frame"); rule recorded verbatim in
  frame.extract_rule as "fps=<n>;first_last"; files at frames/<media_id>/<index>.jpg at JPEG
  quality 3; t_offset_s of the final frame is the probed container duration.
- Media probe columns (width, height, duration_s, fps) are filled once from ffprobe with
  COALESCE, per D-005's NULL-to-value rule.
- Test clips are generated per test with ffmpeg's testsrc (real containers), skipped where
  ffmpeg is absent; fixtures/make_fixtures.py keeps its placeholder bytes so ingest-time
  fallback tests keep their meaning. [UNKNOWN] whether placeholder fixtures should become real
  clips everywhere stays open until Phase 0 on Navin's Windows PC.
**D-035 Event grouping and fuse_v1 mechanics.**
- Captures with no camera form their own grouping bucket (camera_id NULL); they are never
  merged into another camera's events. Refined by D-036: NULL-camera buckets are per batch.
- A gap of exactly event_gap_seconds stays in the same event; only a larger gap splits.
- Every `vanam group` run retires the previous active run. ~~An unreviewed retired run's
  events are deleted~~ Superseded by D-036: no run's events are ever deleted.
- "Captures from one video belong to one event" is enforced with union-find over shared video
  media, so duplicate imports of the same clip cannot split it across events.
- A video capture's event end includes the probed container duration when known.
- Grouping skips quarantined captures.
- fuse_v1 uses the latest finished model_run; events without detections get no suggestions and
  keep review_state 'pending'. Score-weighted evidence per label is the sum of
  detection confidence x classification score over frames; the fuse_v1 uncertainty rule is
  "more than one label above suggest_min_score" (versioned; fuse_v2 may refine). A fused score
  is not a probability of correctness.
- protection_conf and suggest_min_score are labelled development placeholders in vanam.toml
  (both 0.2); they are not validated values.
**D-036 Grouping conservatism, fusion run provenance, no destructive rebuilds, placeholder gate.**
- NULL-camera captures are bucketed per import batch, not project-wide: batch provenance is the
  only evidence they share a camera, so two unknown-camera batches never merge into one event.
- A retired grouping run keeps its events, suggestions and evidence whether reviewed or not.
  Event history is never deleted; "current" always means the active run. This replaces the
  D-035 clause that deleted unreviewed runs' events, which conflicted with the
  nothing-is-deleted commitment.
- fuse_v1 picks, per event, the newest finished model_run that analysed that event's frames,
  and every suggestion records its run. Events covered only by an older run still get
  suggestions; detections from different runs are never mixed within one fusion pass.
- `acceptance.placeholder_thresholds_accepted` (default true in new configs, with a warning
  comment) gates `extract-frames` and `group`: set false, the commands refuse rather than run
  on unvalidated development thresholds. Configs predating the key are treated as false for
  these commands until the key is added explicitly.
- Unknown-time captures that share one video stay one singleton event (video unity beats the
  singleton rule).
**D-037 Unknown-camera conservatism, explicit placeholder acknowledgement, coverage marking.**
- placeholder_thresholds_accepted defaults to false in new projects; demos and tests opt in
  explicitly. A fresh project refuses `extract-frames` and `group` until the acknowledgement is
  edited in by hand.
- Captures with no camera are never merged across media, even within one import batch: a batch
  is not proof of a single camera (mixed folders, card collections). Each unknown-camera media
  becomes its own event; only captures sharing one video stay together.
- Every event carries analysis_coverage: 'complete' only when every frame of the event's media
  has a finished detect pass for the event's model run, 'partial' when some do, 'none'
  otherwise (schema 004). Partial or zero coverage is marked, never presented as a complete
  event, and the archive stage (M6) must treat only 'complete' events as archivable.
**D-038 Review app v0 mechanics.**
- Undo: the schema's review_action CHECK has no 'undo' value, so an undo is a 'skip' row whose
  supersedes_id points at the action it reverses and whose note says so. Any action carrying
  supersedes_id is bookkeeping and never counts as a decision; the event state is recomputed
  from the latest standing non-marker action, falling back to 'pending'.
- Roles allowed to view restricted (person/vehicle) imagery are 'protection' and 'admin'
  [provisional; spec step 8 does not enumerate roles; Navin to confirm in M8].
- The web app holds its own SQLite connection (check_same_thread off) and serializes all
  request handling with one lock, so SQLite never sees concurrent access from the ASGI thread
  pool. Single-process single-worker is the supported topology for v0.
- Frame serving: image captures are their own frame (frame_relpath NULL) and are served
  through the same role- and restriction-checked route as extracted video frames; a frame is
  also treated as restricted when any event containing its capture has person/vehicle flags.
- Sessions: HMAC-signed cookie (user id, expiry, nonce), 12 h TTL, secret generated once into
  app_setting. CSRF token derived from the session cookie; Origin checked against Host when
  present.
**D-039 Auto-archive policy (M6).**
- The operative empty threshold comes from the calibration file under calibration/
  (written by 'vanam calibrate', Phase 0 / M10). archive.empty_max_conf in vanam.toml stays a
  labelled development placeholder and is only a fallback when a calibration file omits the
  value. No threshold here is a validated number.
- apply_archive refuses unless BOTH archive.enabled=true (a range officer's explicit switch,
  default false) AND a parseable calibration file exists. It also refuses when no finished
  model run exists, so "empty" never means "never analyzed".
- An event archives only when review_state='pending', analysis_coverage='complete' (D-037),
  and every frame of every capture has no detection above the threshold. Partial coverage or
  reviewed events are skipped and counted in the plan output.
- Archive is a database state only (review_state='archived_auto' + archive_decision rows);
  files are never moved or deleted. Restore is one logged review_action
  ('restore_from_archive') plus restored_at stamps; archive_decision rows are kept.
- archive_decision.model_run_id is the frame's own analyzing run (frame_analysis), falling
  back to the latest finished run.
- Audit sample: draw_sample marks archive_decision.audit_sampled so one frame is never drawn
  twice; the report gives a Wilson 95% interval and states that the miss estimate covers the
  archived set only, not the overall miss rate and not grouping errors.
**D-040 Stock model adapters (M7).**
- Verification results (spec section 14 item 2):
  - PytorchWildlife is MIT-licensed (PyPI 1.3.1 metadata and repo LICENSE). Its wheel ships
    `MegaDetectorV6Apache` (`models/detection/rtdetr_apache/`), a pure-PyTorch RT-DETR path
    that supports `version="MDV6-apa-rtdetr-e"` with weights from Zenodo (record 15398270).
    The upstream GitHub repo has since been renamed to microsoft/SPARROW-Playground; the
    pinned PyPI wheel is what Vanam uses.
  - PytorchWildlife declares ultralytics and yolov5 (both AGPL-3.0) among its install
    dependencies, although the MDV6-apa-rtdetr-e code path never imports them. Flagged for
    Navin: the AGPL packages sit in the dependency tree of a stock install; whether that
    matters for distribution to departments is his call. [provisional; not a legal review]
  - SpeciesNet is Apache-2.0 (PyPI 5.0.6 metadata, google/cameratrapai LICENSE). Its
    classifier accepts EXTERNAL bounding boxes directly
    (`SpeciesNetClassifier.preprocess(img, bboxes)` then `batch_predict`), resolving the
    spec's open question: MDV6 detections feed SpeciesNet with wrapper work only (this
    adapter), no need to run SpeciesNet's own detector. BBox is normalized
    xmin/ymin/width/height, matching Vanam's Det.
  - Neither library processes video; Vanam's own frame extraction (M4) is the video story.
    `megadetector.detection.run_md_and_speciesnet` was not adopted: the agentmorris
    `megadetector` package serves the AGPL MDv5-family variants, which the spec excludes.
- The stock classifier returns RAW top-k labels. SpeciesNet's geographic filtering lives in
  its ensemble step, which Vanam does not use; country/admin1 are accepted by the contract
  and intentionally not applied here (no silent filtering). Geofencing, if wanted, is a
  later, explicit step.
- Weights load from local paths only (vanam.toml `model.stock_detector_weights` /
  `model.stock_classifier_dir`, or the VANAM_STOCK_* env vars for tests). Nothing downloads
  at call time; absent weights mean ModelUnavailable, never a silent swap to another model.
- The detector records every box above a 0.01 floor; Vanam's own configured thresholds decide
  what matters downstream. Scores remain model scores, not probabilities.
**D-041 Auto-archive hardening (M6 rework).**
- A calibration file is the newest *.json under calibration/, strictly validated: id,
  empty_max_conf, model name AND version it calibrates, approver and ISO approval time,
  split='calibration', and the sample behind it (size, misses). Any missing/invalid field
  refuses the operation; an unparseable newest file refuses rather than falling back to an
  older approval. [The exact file schema is provisional until M10 builds vanam calibrate.]
- Mock runs never archive, even with a valid file and archive.enabled: mock outputs are fake.
- An event archives only when its covering analysis run IS the newest finished run (an older
  run's complete coverage never justifies archiving under a newer analysis), the run's
  detector name+version match the calibration, every frame has a finished detect pass for
  that run (zero detections without analysis is not empty), and no detection from THAT run
  exceeds the threshold.
- State-changing archive CLI commands (archive --apply, archive-restore, audit-record)
  authenticate a range_officer/admin account with a password before changing anything; the
  audit actor is user:<name>. Read-only commands (archive preview, audit-report) do not.

## D-042: Stock detector loads the Apache RT-DETRv2 subtree directly, memory-mapped and offline

Date: 2026-11-29 (overnight build, provisional - Navin to review)

PytorchWildlife 1.3.1's `MegaDetectorV6Apache` wrapper class is not used at runtime:

- Its plain `torch.load` materializes the full 1.2 GB MDV6-apa-rtdetr-e checkpoint; on a
  2 GB RAM machine the load is OOM-killed. The checkpoint is now loaded with
  `mmap=True` and only the EMA/module state dict is copied into the model.
- Its constructor downloads a 163 MB ResNet101 backbone from GitHub that the checkpoint
  then fully overwrites (999/999 matching keys, verified). `PResNet: pretrained False`
  is merged into the YAML config so loading never touches the network (contract test
  `test_detector_makes_no_network_calls[stock]` proves it).
- Importing the wrapper pulls in PytorchWildlife's eager top-level imports of
  ultralytics / yolov5 (AGPL). Loading the `rtdetrv2_pytorch` subtree directly avoids
  importing them at runtime. This is NOT a distribution claim: ultralytics and yolov5
  remain install-time dependencies of the stock extra until the isolation research
  (D-039 follow-up) lands; PytorchWildlife itself is unmaintained and its successor
  sparrow-engine (onnxruntime-only deps, no PyTorch) is a migration candidate.

Also in this change:

- MDV6 boxes can extend past the image edge; detections are clipped to the frame so the
  Detector contract's 0..1 invariant holds for real model output.
- speciesnet 5.0.6's `classifications_list` entries are `{"classes": [...], "scores":
  [...]}` dicts, not (label, score) pairs; the wrapper reads that shape and sorts top_k
  descending.
- SpeciesNet silently accepts crop boxes that leave the image; the stock classifier now
  validates boxes with the same `box_is_valid` rule as the mock adapter.
- The stock extra needed two undeclared PytorchWildlife runtime dependencies added
  (soundfile, librosa), and the venv moved to Python 3.11 (no scipy/pandas/ml-dtypes
  wheels for 3.15).

Verified: contract suite passes for both adapters against the real downloaded weights
(MDV6-apa-rtdetr-e sha from Zenodo, SpeciesNet v4.0.3b), including a real CPU forward
pass through the full detector pipeline.

Alternatives considered: monkeypatching torch.load inside the wrapper (fragile across
their releases); vendoring the rtdetrv2_pytorch subtree into vanam (still possible if
the AGPL install-time isolation lands that way); switching to sparrow-engine now
(0.1.x, unverified label/output parity - deferred).

## D-043: AGPL dependency exposure of the stock extra - facts, isolation done, distribution UNKNOWN

Date: 2026-11-29 (overnight build, provisional - Navin to review; distribution question is
Navin's call, possibly with legal advice)

Facts (verified 2026-11-29 against the installed stock extra):

- The stock extra installs two AGPL-3.0 packages: ultralytics 8.4.220 (required by
  PytorchWildlife 1.3.1) and yolov5 7.0.10 (required by BOTH PytorchWildlife and
  speciesnet 5.0.6). pip/uv cannot exclude them: they are hard install-time requirements.
- Runtime import exposure after D-042: Vanam's detector path (MDV6) imports only the
  Apache-2.0 rtdetrv2_pytorch subtree; neither ultralytics nor yolov5 is imported when
  the detector loads or runs (verified: module list checked after load).
- The classifier path is different: `from speciesnet import SpeciesNetClassifier` imports
  yolov5 at runtime even though Vanam never runs SpeciesNet's bundled MDv5a detector
  (verified: yolov5.* modules present in sys.modules after the import). yolov5 7.0.10 is
  AGPL-3.0.
- The model weights themselves are Apache-2.0 (MDV6 from Zenodo; SpeciesNet from
  google/cameratrapai) with sha256 hashes pinned in docs/RUNBOOK.md.

Correction (2026-11-29, checked against primary sources): yolov5 7.0.10 is **GPL-3.0**, not
AGPL-3.0. PyPI lists "GPL" and the pip package repo's LICENSE (fcakyon/yolov5-pip) is the GNU
GPL v3 text. ultralytics is AGPL-3.0 (its repo LICENSE). Obligations as the licence texts
state them (not legal advice):
- Both licences bite on conveying (distributing) a covered work, not on private use. Handing
  someone a bundle or image that contains yolov5/ultralytics means offering their source under
  their licence, and the combined work must meet the GPL/AGPL terms.
- Whether network use (AGPL section 13) or hosting creates obligations depends on whether a
  covered work is modified and how it is combined. This project makes no conclusion on that.
- yolov5 is imported at runtime by the classifier path, so a distributed Vanam build that
  includes it would need to be offered under GPL-compatible terms. Combination terms are
  unresolved.
- Weights: Zenodo lists MDV6 under CC BY 4.0, which differs from the Apache-2.0 stated above;
  attribution is required either way. Treat the weight licence as CC BY 4.0 until verified.
Practical rule until a decision: do not distribute installers, images or the stock extra
bundled. Source-only distribution with the licence notices is the simplest route.

What this does and does not mean:

- Vanam's own code is Navin's; the AGPL question is about distributing/operating a
  combined work that includes ultralytics/yolov5. Whether a SaaS/backend deployment or a
  distributed tool triggers AGPL obligations is a legal judgment this project does NOT
  make. Distribution status: UNKNOWN, flagged for Navin.
- Candidates to remove the AGPL chain entirely, NOT yet evaluated beyond surface facts:
  - sparrow-engine 0.1.32 (Microsoft's stated successor to PytorchWildlife): top-level
    deps are onnxruntime + numpy only, but its transitive dependency closure, model
    support (MDV6-apa-rtdetr-e, SpeciesNet parity) and output compatibility are
    UNVERIFIED. Its PyPI metadata carries no license expression; its repo license was
    not re-checked this session. Do not treat it as AGPL-free on this evidence.
  - Vendoring the rtdetrv2_pytorch subtree (Apache-2.0) for detection and replacing the
    speciesnet package with a direct torch load of the classifier .pt (weights are
    Apache-2.0) would remove both AGPL packages; this is real work and changes the
    support boundary, deferred until Navin decides whether it is needed.
- For now the stock extra is documented as containing AGPL-3.0 components; the mock
  adapters remain the zero-AGPL default.

## D-044: Tamil strings stay English until a verified source and native review exist

Date: 2026-11-29 (overnight build, provisional - Navin to review)

M8 adds the i18n scaffolding of spec section 2.2 (JSON catalogs en.json / ta.json under
src/vanam/web/i18n/, per-user language cookie, EN|TA switcher in the header) and the
species names table (src/vanam/data/species_names.csv, built from the SpeciesNet labels
file by scripts/build_species_names.py: 2,498 rows, scientific + English names from that
verified Apache-2.0 source).

No Tamil text is shipped. ta.json carries English placeholder values with a _meta status
of PLACEHOLDER, and the species table's tamil column is empty. Reason: any Tamil string
written by the build would be an unverified machine translation shown to forest staff;
spec section 13 lists Tamil names and UI strings as needing a verified source and native
review. Tests assert ta values stay ASCII-English and the tamil column stays empty so a
future contribution cannot sneak unreviewed strings in silently. When Navin has a
verified Tamil source (translator or a reviewed list), filling ta.json and the tamil
column is data entry, not code.

Also in M8: `vanam analyze` now sets capture.restricted=1 whenever a person or vehicle
detection is stored for the capture's media (privacy by default, spec section 10 step 8);
the review app's existing role checks (RESTRICTED_VIEW_ROLES = protection/admin,
provisional D-038) then hide it from ranger/range_officer roles.
## D-045: Persisted connected split groups and conservative invalidation

Date: 2026-11-29 (implementation choice, subject to Navin review)

M10 splits require explicit buffer, seed and all four proportions. Unknown cameras
are not one camera. Shared content links across cameras; known-camera temporal links
chain across month boundaries. Regrouping follows media back through prior event ids
so stored assignments survive new grouping runs. New groups alone are hashed.

A bridge between existing groups keeps the lexicographically smaller key. Different
splits cause a logged move, preserving both assignment rows and moving membership.
Migration 005 relaxes the baseline immutable-assignment trigger only for the split
column, as section 7A.5 permits logged exceptions. All existing evaluations receive
append-only invalidations on such a move, deliberately conservative until exact
per-evaluation membership is available. No evaluation evidence is deleted.

## D-046: Label/reference datasets, frozen labels stay local

Date: 2026-11-29 (implementation choice, subject to Navin review)

Dataset exports are immutable manifests, not copied media or generated crops. They
carry source hashes/paths, reviewer/role/time, action, grouping, timestamp quality and
machine suggestion/model provenance. Event labels are weak; only explicit detection
links can produce confirmed/gold crop labels. No inferred crop targets. Reject-only
items go to a relabel file, never a crop target. Frozen labels remain in SQLite only;
calibration references are separate from train/val. Consent and privacy gate events.

Undo/correction appends invalidations without editing prior snapshots. Export and
invalidation reports reconcile permission/privacy changes. Consumers must check the
ledger before using old datasets. No claim of department authority or source-media
licence is inferred from the allowed flag. Box-specific annotation UI and independent
second-review sampling remain unfinished; this slice supports their provenance but
does not claim those workflows complete. Also fixed report labels resurrecting undone
accept/correct actions and a reject SQL CHECK failure for linked suggestions.

## D-047: Frame-labelled calibration, not event labels or a reliability claim

Date: 2026-11-29 (implementation choice, subject to Navin review)

`vanam calibrate` consumes explicit human frame-presence labels, a finished nonmock
run, an explicit upper miss-bound target and authenticated officer/admin approval.
Every frame must resolve exclusively to persisted calibration groups in the active
run. Frozen frames and unanalyzed frames refuse. Threshold selection uses maximum
all-category detector score, matching the archive rule, with a Wilson upper bound
within the would-be archived sample. The reliability table reports observed animal
presence by detector-score bin; it does not turn scores into probabilities.

This is in-sample selection, not independent validation, not the overall animal miss
rate, and not G8. The JSON retains labels, their hash, frame ids, detector metadata,
run, approver and uncertainty. Existing files cannot be overwritten. Real labelled
sampling, independent audit and division operating targets remain Phase 0 work.

## D-048: Candidate registry, explicit offline comparison and manual activation

Date: 2026-11-29 (implementation choice, subject to Navin review)

The registry compares supplied classifier event predictions on the exact current
frozen labelled event set. It stores predictions, hashes, label/action snapshots,
per-class precision/recall with intervals, per-camera accuracy, confusions and event
misses. Explicit accuracy/regression targets and no-worse event misses gate passing.
These are event classification metrics, not detector box recall or a frame miss-rate
claim. Detector comparison refuses without box/frame ground truth. Probability
calibration diagnostics are marked unavailable rather than fabricated.

Activation authenticates officer/admin at CLI, requires a passed noninvalidated
comparison, unchanged labels/splits/weights, the actual active baseline and a separately
recorded licence-chain attestation. Active registry packages override model config on
later analysis. Rollback appends a return to the retained previous package. No files
are deleted. Package loading validates manifest and weight hashes; only supported
stock-compatible runtimes run. Arbitrary model-package Python is never executed.
Sutharshan's actual package is still absent and its format not agreed; no integration
or fine-tuning success is claimed. Predictions supplied to comparison require a trusted
local generation procedure; the tool measures those files, not their authorship.

## D-049: Phase 0 procedure pack, measured benchmark and explicit unfinished work

Date: 2026-11-29 (implementation choice, subject to Navin review)

M11 adds docs/PHASE0.md and `vanam benchmark --folder`, retaining hardware/model
metadata, errors, load and inference timing. No real-data result or G8 pass is claimed.
The README/runbook distinguish implemented code, synthetic coverage, unavailable
native Tamil and actual delivered-model integration. Camtrap export now shares the
standing-action rule so an undone label cannot reappear as human confirmation.
Activation CLI preflights the actual supported runtime and active package manifest
hashes are pinned on registration; changed manifests refuse instead of silently
falling back to config. Arbitrary model architectures still refuse safely.

## D-050: Explicit box labels and independent-review records

Date: 2026-11-29 (implementation choice, subject to Navin review)

Review adds No/Reject with a relabel prompt and negative-only suggestion references.
Box-specific Correct is optional, must name a detection from that event and exactly
one label. It never silently labels every crop. Independent second-review sampling
and authenticated recording are CLI operations: the original reviewer cannot be the
second reviewer, agreement can upgrade explicit crop labels, disagreement appends
invalidations and excludes the primary action from future exports. This is not a
claim that agreement establishes truth. Event labels remain weak even after agreement.
The small-screen action bar now bounds the checkbox list and uses compact controls;
desktop and 390px screenshots were inspected. No second-review UI is claimed.

## D-051: Final provenance review found full-image crop semantics

Date: 2026-11-29 (implementation correction)

The downloaded SpeciesNet folder is v4.0.3b, type full_image. Upstream preprocessing
ignores supplied detection boxes in that mode. Vanam now explicitly crops to the
requested detection before upstream full-image preprocessing, and records component
version 4.0.3b+vanam-crop-v1 so old analysis is not silently reused. This honors the
Vanam crop interface but is a different input distribution from the publisher's full
image recipe: it is not validated and the always-crop v4.0.3a may be the better future
baseline. Do not substitute publisher ensemble accuracy for this adapter's results.
Sources: https://github.com/google/cameratrapai and local speciesnet 5.0.6 classifier
preprocess implementation, lines 128-196; downloaded info.json declares full_image.

The Zenodo collection page https://zenodo.org/records/15398270 lists CC BY 4.0 for
the collection, while the chosen MDV6 architecture/code was described as Apache-2.0.
Weight-level licence interpretation needs review, in addition to D-043's AGPL closure.
Do not call the downloaded detector weights distribution-cleared based on its name.

Final checks also prevent crop labels becoming event ground truth, show a mock banner
on no-suggestion event pages, remove the six-frame UI cap, show only current-run boxes,
and bind newly generated archive calibration to detector weight hashes. Contract
fixtures now cache each adapter for the session, avoiding repeated heavy model loads.

## D-052: Publisher always-crop path is the evaluation baseline candidate

Date: 2026-11-29 (baseline choice, no silent swap)

SpeciesNet publishes two classifier variants: v4.0.3a (type always_crop, crops per
supplied detection box in upstream preprocessing) and v4.0.3b (type full_image,
ignores supplied boxes upstream; D-051). Vanam's adapter contract feeds detection
boxes, so the always-crop variant is the publisher's own recipe for that contract and
needs no Vanam-specific preprocessing. It is therefore the preferred baseline
candidate for local frozen evaluation, ahead of 4.0.3b+vanam-crop-v1, whose explicit
crop is a different input distribution from the publisher's full-image recipe (D-051).
This is a packaging/baseline decision, not an accuracy claim: neither variant has been
validated on Vanam's frozen local data, and publisher ensemble numbers do not transfer
to either adapter path. Adoption still requires trusted generated prediction sets and
officer activation (activation gating is now enforced on trusted prediction_set rows).

No silent swap: existing 4.0.3b+vanam-crop-v1 analysis keeps its recorded component
version, and the adapter reports 4.0.3a plainly because it follows the publisher
path. Both variants remain usable; old results are not reattributed.

Verified facts: classifier weight sha256
d099632044e92a0446869e06e5eb282e24706d5266b4acf5b42f5f23e2b50ade (v4.0.3a
always_crop_99710272_22x8_v12_epoch_00148.pt, downloaded via kagglehub
google/speciesnet/pyTorch/v4.0.3a); upstream classifier source (speciesnet 5.0.6,
preprocess lines 128-196) crops per box only in always_crop mode; stock contract
suite passes against the 4.0.3a folder (6 passed, 20 deselected, CPU).
Sources: https://www.kaggle.com/models/google/speciesnet and
https://github.com/google/cameratrapai . Weight licence per the Kaggle/Zenodo
listings is not settled for redistribution (see D-043 and the D-051 note); the stack
is not distribution-cleared.

## D-053: Review UI returns to React + JSON API

Date: 2026-11-29 (Navin)

Review UI returns to React + JSON API per CONTEXT §5; the M5–M8 server-rendered pages were an
unrecorded deviation and are retired at parity (plan
`docs/superpowers/plans/2026-11-29-ui-foundation-and-review-loop.md`, Task 14). Design:
`docs/superpowers/specs/2026-11-29-ui-ux-design.md`. The JSON API lives under `/api`
(`src/vanam/web/api/`); sessions keep the HMAC-signed HttpOnly SameSite=Strict cookie, and
state-changing API calls send the CSRF token in an `X-CSRF-Token` header plus the Origin check.

## D-054: Grid triage for likely-empty events and single-species bursts

Date: 2026-11-29 (Claude, for Navin's review)

A grid view decides up to 200 events per save, in two sets only: "No animal found" (no
suggestion, no person or vehicle) and "Same species" (exactly one suggestion, normal
priority). Both require complete detection coverage and at least one image (D-037), so partial
or zero coverage is never offered as empty. Protection and uncertain events never enter the
grid. Nothing is pre-decided per event: the reviewer sees every tile of the page and pulls out
any that need a closer look (they stay pending for one-by-one review). The save button states
the count ("Mark 6 empty", "Confirm 12 as Spotted deer"). The server re-checks every event at
save time and reports, rather than saves, any that no longer fit (decided meanwhile, now
restricted for this role). Each saved event is an ordinary `mark_empty` or `accept`
review_action with actor `web:<name>:triage`, so audit and datasets treat them like single
decisions; a batch undo only reverts events whose standing action is still the one the batch
saved. Cost if wrong: bulk marking could hide an animal in a small thumbnail. Z enlarges the
focused tile to the full frame; the G6 usability session should check that this is enough.

## D-055: A new card only ever adds events; reviewed work is never re-opened

Date: 2026-11-29 (Claude, for Navin's review)

When an officer imports a card, its captures are copied, analysed and grouped into *new*
events only. Grouping for an import never merges into, splits, or otherwise changes events
that already exist, so a ranger's reviewed decisions, labels and history from earlier cards
stay exactly as they left them — importing card B can add work to the queue, never move or
rewrite work from card A. The link between an import batch and the events it formed is
recorded in the append-only `batch_event` table (migration 010), which is also what lets the
import job resume safely after a crash: a repeated run sees the captures and events it
already made and continues instead of duplicating them. The plain-language summary the
officer sees (copied / already had / new events / protection events) is counted from that
provenance, never re-derived from live event state. Cost if wrong: a re-grouped queue could
silently change events a ranger already signed off; the new-events-only rule makes every
import additive and auditable, at the price of a burst that straddles two cards appearing as
two events instead of one.

## D-056: Burst reuse gate - detect once per static burst (off by default) **FLAG**

Date: 2026-12-11 (Claude, for Navin's review)

CONTEXT section 10 step 4 runs the detector over every unanalysed frame. Camera traps fire
bursts (usually 3 stills in 1-2 s, or video frames at a fixed interval), and many follow-up
frames are near-identical to the frame before, so the detector does the same work again. With
`[analysis] reuse_gate = true` (default **false**), `vanam analyze` plans each burst before
calling the detector: the first frame is detected; each next frame is compared with the last
frame sent to the detector, and if the change measure is at most `reuse_max_change` it reuses
that frame's detections instead of being detected. Classification follows the detections:
copied detections are never sent to the classifier; they get their source detection's
classification rows. This is the FLAG: with the gate on, some frames are not seen by the
detector at all.

- Bursts: video frames of one media in frame order; stills of one camera within
  `reuse_window_seconds` of the previous still (corrected time, else raw). No camera or no
  time means a burst of one, as in grouping (D-037).
- Change measure `burst_gate_v1` (`src/vanam/burst_gate.py`): greyscale 320x240, 16 rows
  cropped top and bottom, gamma lift sqrt(a)*16, per-image mean removed, 6x8 tiles, per tile
  the fraction of 3x3-blurred absolute differences above `reuse_tile_z` times the tile spread
  (floor 6.0); the largest tile fraction counts. An unreadable image is never reused. Tile
  rows are split like numpy.array_split (208 rows into 35,35,35,35,34,34).
- Fallback: if the source frame's detect pass errored or is missing, the follow-up frame is
  detected normally. A source is always a frame detected in the same model run. On resume,
  frames the run already handled keep their roles.
- Provenance (migration 011, append-only): `frame_reuse(frame_id, model_run_id,
  source_frame_id, change_score, rule)` and `detection_copy(detection_id,
  source_detection_id)`. The rule (e.g. `burst_gate_v1;z=1.0;max=0.02;win=10`) goes into the
  run's `params_json` only when the gate is on, so runs with the gate off keep byte-identical
  params and keep matching earlier runs; turning the gate on starts a new model run. Session
  counts (`frames_reused`, `detector_frames`) are recorded in `hardware_json`.
- Copied person/vehicle detections restrict their media like any detection. Fusion needs no
  change: copies are ordinary detection rows of the run, and coverage stays 'complete'.
- Copied boxes can lag a moving animal (presence right, position stale), so a crop label on a
  copied detection is exported as weak with `box_copied`, never in `crop_labels.jsonl`.
- numpy: the gate needs numpy, which comes with the `stock` extra (and the dev group for
  tests), not the base install: numpy 1.26 (pinned by the stock extra) has no wheels for
  Python 3.13+, so a base dependency would make a plain install need a compiler there.
  `vanam analyze` refuses to run with the gate on and no numpy, with a clear message.
- Reused frames whose source frame's classify stage errored record the error ("source frame
  N: ..."); a later pass in the same run that completes the source also completes the copy.

Evidence (measured outside Vanam on 2,377 LILA images in 840 whole sequences, Snapshot
Serengeti S4 + Caltech Camera Traps, 50% empty sequences, about 30-48% night, 1,537 follow-up
frames): at z=1.0, max_change=0.02, 563/2,377 frames (23.7%; 37% of follow-up frames) would
skip the detector; at max_change=0, 14.8%. Reused pairs with ground-truth box counts on both
frames: 0 disagreements in 16 pairs (a small check). An earlier global-normalisation version
reused a frame where a dark warthog entered at dusk (0 -> 1 boxes); the gamma lift and per-tile
normalisation fix that case. Cost about 2 ms/frame plus about 9 ms JPEG decode at 320x240 on a
4-core CPU. A visual check of 12 random reused pairs from animal sequences found the animals
present in both frames; one small flying bird had moved. `scripts/burst_gate_eval.py` on the
same manifest with this implementation reports 566/2,377 (23.8%) at max_change=0.02, 14.5% at
max_change=0, and 0 box-count disagreements in 18 pairs; the small differences from the
earlier measurement are not explained here (likely tile boundaries).

NOT validated: agreement with the real MegaDetector between full and gated runs (needs the
model weights; use `scripts/burst_gate_eval.py --compare-runs`), and any Indian footage. The
z, max_change and window values are development placeholders. Cost if wrong: a frame where an
animal enters, leaves or a person appears could be given the earlier frame's result; the
tile-level measure targets that case but has only the small check above behind it.

## D-057: Opt-in speed options for the stock models (device, batching, crop caps)

Date: 2026-12-11 (Claude, for Navin's review)

Three changes, all measured with `scripts/measure_vanam.py` before they were added, and two
of them off by default:

- `[model] device = "cpu" | "cuda" | "auto"` (default `cpu`). Both stock models run on the
  chosen device. `cuda` with no usable GPU is refused, never a silent fallback, so a run
  never claims GPU speed it did not have. The device is recorded in `model_run.hardware_json`
  (it used to say `cpu` always). It is not part of `params_json`: on the RTX 3050 laptop the
  GPU detections matched the CPU ones (same boxes, top scores within 0.001), so switching
  device does not re-analyse a project. Measured: about 0.2 s per frame on an RTX 3050 6 GB
  against about 24.6 s per frame on that laptop's CPU for MDV6-apa-rtdetr-e.
- The stock detector now runs frames in batches of 8 (`DETECT_BATCH`) instead of one at a
  time. Same model, same inputs; a batch that fails is retried one frame at a time so a
  bad file still gives a per-file error, never a failed batch.
- `[model] max_crops_per_frame` (absent by default). When set, only the highest-scoring
  animal boxes of each frame go to the classifier; the other boxes keep their detection
  rows with no classification. It is added to `params_json` only when set, so it starts a
  new model run and existing projects are untouched. Reason: on the Caltech sample the
  detector returns about 23 boxes per frame above `classify_min_conf = 0.1`, so the
  classifier is most of the run time.
- `[model] max_crops_per_burst` (absent by default) with `crop_burst_window_seconds`
  (default 10 when the cap is set). Analysis groups the frames it classifies into bursts with
  the same rule as the reuse gate (D-056): the frames of one video, or stills of one camera
  within the window of each other; a still with no camera or no time is a burst of its own.
  Only the best N animal boxes of the burst (highest detector score, earliest detection on a
  tie) go to the classifier; the rest keep their detections with no classification. A burst
  is classified and recorded in one transaction, so a crash never leaves half a burst done.
  It runs after `max_crops_per_frame` when both are set, and frames reused by the gate copy
  their source frame's classifications as before. Both values go into `params_json` only
  when the cap is set. Measured on 150 Caltech bursts (US data, about 222 photos, RTX 3050):
  best 2 crops per burst took the run from 950 s to 107 s (8.9x) with species accuracy
  38.7% -> 45.3% over about 75 animal bursts; best 1 crop: 11.7x, 44.0%. A burst here is the
  dataset's own sequence, so this window rule is close to, not the same as, what was
  measured. Not validated on Indian data. Known limit: a frame added to a burst after the
  burst was classified becomes a burst of its own and gets its own best N.

Not done, on purpose: stopping a burst's detection early once an animal is sure (measured
1.23x). Analysis
(step 4) runs before grouping (step 5), so a burst is not known yet, and skipped frames would
make event coverage partial (D-037), which keeps them out of triage. That needs a design
change, not a flag. Cost if wrong: a crop cap set too low can miss a second species in a
frame or a burst, because fusion only sees classified boxes (person and vehicle protection
flags come from detections and are not affected); keep it off until it is checked on the division's own labelled sample.

## D-058: fuse_v2 - burst fusion by mean log-probability, with an abstain limit (off by default)

Date: 2026-12-11 (Claude, for Navin's review)

- New fusion rule `fuse_v2`, chosen with `[fusion] rule = "fuse_v2"`. `fuse_v1` stays the
  default and is unchanged; `fuse_v1` is never edited in place. The rule used is written on
  every `event_suggestion` row and on the `grouping_run`, so mixed projects stay readable.
- fuse_v2 takes the mean log-probability of each label over the event's classified crops
  (a product of experts) and turns it back into probabilities with a softmax, divided by
  `fusion.temperature` (default 1). Only the top-5 scores are stored, so a label a crop did
  not list gets that crop's floor: min(lowest listed score, mass left unlisted), never under
  1e-6. `fused_score` is then in [0, 1] and an event's scores sum to 1, so
  `suggest_min_score` reads as a probability under fuse_v2.
- `fusion.abstain_below` (optional, fuse_v2 only): an event whose top fused score is below
  it is marked `uncertain`, so a person checks it. Protection always wins over it. Setting
  `temperature` or `abstain_below` with fuse_v1 is refused, never silently ignored.
- Why, and the evidence so far (proxy models only: ViT on Serengeti and Caltech crops,
  December research). Fusing all crops of a burst beat the first frame alone by +0.8 to
  +1.6 points (+3.8 points on multi-crop bursts), but mean, sum and mean-log rules were
  within 0.1 point of each other. So fuse_v2 is not expected to beat fuse_v1 on accuracy
  by itself. Its point is that its scores are probabilities a temperature can calibrate,
  which the abstain limit needs: on the proxies, temperature scaling cut calibration error
  from 5.2% to 2.5%, and keeping the 80% most confident bursts raised their accuracy from
  89.2% to 97.3% (about 4x fewer errors in what is auto-labelled; 20% go to a person).
  None of this is measured on SpeciesNet or Indian data yet. `scripts/research_eval.py`
  measures fuse_v1 against fuse_v2 and the abstain limit on SpeciesNet with
  location-held-out folds, and prints the temperature and abstain values to use. Keep
  fuse_v2 off until that run, and refit both values on labelled Indian bursts before
  relying on them.
- Cost if wrong: one crop that finds the true species very unlikely pulls it down hard
  (that is the point of a product, and also its risk with a bad crop). The laptop run
  compares it against fuse_v1 on the same bursts before anyone turns it on.

## D-059: Real SpeciesNet run - keep fuse_v1; the best crop per burst wins; fuse_v2 stays off

Date: 2026-12-11 (Claude, from the laptop run of `scripts/research_eval.py`; for Navin's review)

- Run: 300 single-species animal bursts from 139 Caltech Camera Traps locations, MDV6 +
  SpeciesNet v4 on the laptop GPU (RTX 3050, 861 s; 0.345 s per frame to detect, 0.174 s
  per crop to classify). Fitting and testing never shared a location. US data, not Indian.
- A. Burst species accuracy (95% bootstrap intervals; change is paired against fuse_v1 on
  all crops):

  | Rule | Accuracy | Change |
  |---|---|---|
  | fuse_v1, all crops (today's default) | 36.7% (31.3 to 42.0) | - |
  | fuse_v1, best 2 crops | 41.0% | |
  | fuse_v1, best 1 crop | 44.0% | +7.3 pts (+3.7 to +11.3) |
  | fuse_v2, all crops | 27.7% | -9.0 pts |
  | fuse_v2, best 2 crops | 40.7% | |
  | fuse_v2, all crops, weighted by detector score | 36.3% | |
  | fuse_v2 on full probabilities | 28.3% | |

- fuse_v2 lost on real data. The proxy result in D-058 did not carry over. A likely cause
  (not tested): low-scoring boxes (down to `classify_min_conf` 0.10) are often background or
  part of an animal, and a product of experts lets one such crop veto the right species.
  fuse_v1 stays the default, and fuse_v2 stays in the code, off, for later tests.
- B. Temperature and abstain (on fuse_v2, all crops). Temperature about 3.1 cut the
  calibration error from 38.3% to 6.6%, so the raw scores are far too sure of themselves.
  But abstaining did not give a useful trade: keeping 80% of bursts gave 29.7% accuracy,
  70% gave 33.2%. By limit: abstain_below 0.3 keeps 26.3% of bursts at 57.0% accuracy, 0.5
  keeps 10.3% at 77.4%, 0.6 keeps 5.3% at 93.8%. High accuracy is only reached by sending
  about 90% of bursts to a person. So no temperature or abstain value is recommended.
- C/D. A small logistic head on SpeciesNet's pooled features (1280 values), trained on
  held-out-location folds over 17 Caltech classes: 50.3% (45.0 to 56.3) against 27.7% for
  SpeciesNet + fuse_v2 on the same bursts. This is not like-for-like (a closed 17-class
  head against SpeciesNet's full label list). Label budget: 10% of the training bursts gave
  35.8%, 25% gave 42.7%, 50% gave 48.1%, 100% gave 50.3%. It points to a head trained on
  the team's own labelled Indian bursts as the next accuracy step; nothing in the app
  uses it yet.
- Decision: recommend `[model] max_crops_per_burst = 1` (D-057's existing option) with
  fuse_v1. It was the only change with an interval above 0, and it also classifies fewer
  crops. It stays opt-in: check it on labelled Indian bursts before making it a default.
- Script fixes found on the laptop and committed here: `preprocess` returns a list (take
  the first crop); `labels` is a dict (built in index order); the features hook now finds
  the pooled layer by shape, because SpeciesNet's last layer is an ONNX MatMul, not an
  nn.Linear (the first run saved logits as features). `uv run` had also swapped the CUDA
  torch build for a CPU one; the run used `.venv\Scripts\python` directly.

## D-060: Why species accuracy was low, and the fixes (crop model, best box, species list)

Date: 2026-12-11. Measured on the laptop GPU (RTX 3050) with Vanam's real models on the
same 300 Caltech bursts (139 locations) as D-059, by `scripts/species_errors.py`. Caltech is
US wildlife, not Indian; every number below needs a check on labelled Indian bursts.

- Main cause: v4.0.3b is a full-image model, and Vanam feeds it tight crops (D-051). On
  crops it answers "blank" (or human / vehicle / "animal") for an animal box in 138 of 300
  bursts (46.0%). The v4.0.3a crop model does this in 59 bursts. Today's errors, v4.0.3b on
  crops, fuse_v1, all boxes: right 110 (36.7%); blank / human / vehicle / "animal" 138
  (46.0%); other wrong animal 24 (8.0%); near miss at the next rank up 12 (4.0%); a species
  not found in the USA 10 (3.3%); right animal at too coarse a rank 6 (2.0%); no box 0.
  Most common: bird answered as blank (33 bursts), then rabbit, coyote and raccoon as blank.
  Worst slices: bursts with 6+ boxes 20.5%, largest box 1-5% of the frame 17.3%, night
  (grey IR) photos 30.8%.
- So the geofence (3.3% of bursts) and roll-up rules were not the main problem. SpeciesNet's
  own ensemble rules did not help (35.3% best box; 23.3% on fused scores).
- Burst accuracy (95% bootstrap intervals where given; v4.0.3b crops | v4.0.3a crops |
  v4.0.3b whole frames):

  | Rule | v4.0.3b crops | v4.0.3a crops | v4.0.3b whole frames |
  |---|---|---|---|
  | fuse_v1, all boxes (today) | 36.7% | 74.0% | 76.0% |
  | fuse_v1, best box per burst | 44.0% (+7.3, +3.7 to +11.3) | 82.3% | 79.3% |
  | geofence USA + fuse_v1 | 37.3% | 74.0% | 76.0% |
  | box floor 0.5 + fuse_v1 | 42.0% | 81.7% | 76.3% |
  | SpeciesNet ensemble, best box | 35.3% | 78.3% | 75.3% |
  | SpeciesNet ensemble on fused scores | 23.3% | 57.7% | 70.3% |
  | 17-class species list, all boxes | 54.3% | 91.0% | 84.3% |
  | species list + box floor 0.5 | 55.3% | 90.7% | 84.3% |
  | small head (location-held-out) | 50.3% | 75.3% | 85.3% |
  | small head + species list | 59.7% | 90.7% | 89.0% |

- Weak spot left: fox, 32.3% on v4.0.3a, and 3.2% with v4.0.3b on whole frames (it answers
  "canine family", too coarse for a genus-level class).
- Changes (all off by default, existing projects unchanged):
  - Model choice: point `model.stock_classifier_dir` at the v4.0.3a folder (RUNBOOK). The
    adapter already handled always_crop; the version recorded is plain 4.0.3a.
  - `model.stock_classifier_input = "frame"`: classify the whole frame for every box (the
    publisher's recipe for v4.0.3b). Version suffix +vanam-frame-v1.
  - `model.species_list = "file"`: answers only among listed SpeciesNet taxa; each label's
    score goes to the deepest listed taxon that contains it (vanam/models/species_list.py).
    Version suffix +list-<sha>. The 17-class list matches this test; a real site needs the
    reserve's full checklist, and a list can never name an animal that is not on it.
  - With `max_crops_per_burst = 1` (D-057, D-059).
- Recommended to try first: v4.0.3a + `max_crops_per_burst = 1` (82.3% here). Add a species
  list once the site's checklist exists (91.0% here with a list that fits the test exactly,
  which is the best case). `scripts/confirm_species_settings.py` re-checks these settings
  through Vanam's classifier adapter and the app's fuse_v1 rule.

## D-061: Ideas to lift species accuracy past the best crop (measured on saved logits)

- Status: measured 11 Dec on the laptop (saved logits from the RTX 3050 run, same 300 Caltech
  bursts, 139 locations). `scripts/accuracy_ideas.py` tests the strongest ideas from the 11 Dec
  research (four parallel research lines) on the saved v4.0.3a crop and v4.0.3b whole-frame
  logits. Paired 95% intervals against the v4.0.3a best crop (82.3%):

  | Rule | Accuracy | vs best crop, fixed / broken |
  |---|---|---|
  | H1 best crop, drop blank / human / vehicle / "animal" | 85.7% | +3.3 (+1.7 to +5.3), 10 / 0 |
  | H2 best box per frame, log-pool + H1 | 86.7% | +4.3 (+2.0 to +6.7), 14 / 1 |
  | H3 top 3 boxes, weighted mean + H1 | 87.7% | +5.3 (+2.7 to +8.0), 17 / 1 |
  | H4 H1 + roll-up 0.65 | 80.7% | -1.7 (-4.0 to +0.7), 4 / 9 |
  | F1 crop 0.7 + whole frame 0.3 + H1 | 85.7% | +3.3 (+0.7 to +6.0), 14 / 4 |
  | F3 fusion by location CV | 85.7% | +3.3 (+1.3 to +5.7), 11 / 1 |
  | L1 auto list from F1 predictions (no labels) | 85.3% | +3.0 (+0.3 to +6.0), 15 / 6 |
  | L5 auto list on v4.0.3a crops (no labels) | 86.3% | +4.0 (+1.7 to +6.7), 14 / 2 |
  | U4 hand-made list + F1 (UPPER BOUND) | 90.3% | +8.0 (+4.7 to +11.7), 29 / 5 |
  | K5 5 verified bursts / class, list + head | 91.3% | +9.0 (+5.7 to +12.7), 30 / 3 |
  | K25 25 verified bursts / class, head | 91.7% | +9.3 (+5.3 to +13.7), 33 / 5 |

  Findings: dropping non-animal labels and pooling the top 3 boxes is the best no-label rule;
  crop + whole-frame fusion adds little on top of it; every taxonomy roll-up rule loses; 5
  verified bursts per class at other locations give the largest gain. F1 auto-labels its most
  confident 80% at 94.2% (91.2 to 97.1). Fox stays weak (21 bursts answered "canine family").
  Each rule was measured alone; combinations (for example H3 + K5) are not measured yet.
  SpeciesNet v4.0.3a allows 304 species in India; 20 of 22 checked Indian mammals are allowed,
  but not Indian fox or grey mongoose.
- Open issue: `confirm_species_settings.py` (same day) measured the app's `species_list = "file"`
  switch at 78.3% with the best box, below 82.3% without it, while the closed list on saved
  logits (U1) scores 90.0%. Not yet checked why; a likely cause is that the app's list decoder (deepest listed taxon) acts like a roll-up,
  which loses here; it needs a fix before the list switch is used.
- Evidence behind each idea (measured by others, not on Vanam):
  - SpeciesNet's own classifier crops only the top box, unpadded, and its ensemble lets "blank"
    win only when the top box is under 0.2 (cameratrapai `classifier.py`,
    `ensemble_prediction_combiner.py`). Vanam's crops all come from animal boxes, so blank /
    human / vehicle / "animal" answers are dropped before choosing (H1).
  - Fusing box probabilities over a burst: 45.2 -> 51.4% (AnimalTrack) and 77.2 -> 81.9%
    (MammAlps), Muthivhi et al. 2026 (arXiv 2605.16672) (H2, H3).
  - Crop + full image: iWildCam 2020 and 2021 winners used 0.7 crop + 0.3 full image without an
    ablation; Kittler et al. 1998 found the sum rule more robust than the product rule (F1-F6).
  - Auto list and prior shift: Saerens et al. 2002, Sulc & Matas 2018 (+2.8% on PlantCLEF with
    MAP-EM); no camera-trap measurement found (L1-L5).
  - Few-shot head on SpeciesNet features: WildObserve (Tabak 2026): balanced accuracy 0.914
    with 5 labels per species on Caltech, new cameras at most 0.016 lower (K rows).
- Settings are fixed in advance (0.2 box, 0.65 roll-up, 0.7 crop weight, list = score >= 0.5
  in >= 2 bursts) or chosen by location cross-validation; nothing is tuned on scored bursts.
- Caveats: Caltech is likely in SpeciesNet's training data, so absolute numbers may be high;
  the sample is US, not Indian. A switch goes into the app only after a rule wins on the
  laptop run, and then off by default.

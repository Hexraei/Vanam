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

**D-009 Resume identity (narrowed by D-070: the path alone is not enough).** Rerunning `vanam ingest` with the same resolved source path resumes the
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

## D-070: An import resumes only the same card
(What proves the same card is stricter since D-076.)
(D-059 to D-061 are used by open pull requests and D-062 onward by the web security branch.)
- Before, resume matched on the source path. Windows reuses drive letters and cameras reuse file
  names, so a second card could join the first card's unfinished batch: files with a "done" name
  were never copied, and the batch still ended `complete`, under the first card's camera.
- Now the card is listed first. A batch is resumed only when every finished file is still there
  with its recorded size and modification time, and at least one photo or video matches (files
  Vanam skips can be alike on every card). Otherwise a new batch starts, with only the camera given
  for it; the old batch stays unfinished until its own card returns or someone acknowledges it.
- A batch that recorded no file at all proves nothing. It is reused only when the camera asked for
  is the one it already has.
- A web import job now records its batch before the first copy. If it is repeated after a crash or
  by Retry and another card is in the slot, it fails with a plain reason, because the job carries
  the first card's camera and label.
- Cost: a card whose finished files changed or went missing gets a new batch. Nothing is lost;
  known content becomes `duplicate`. Not covered: two cards whose finished files agree in name, size
  and time. The volume serial number is not stored (it would need a migration).

## D-071: A bad file or folder is a problem, never a stop and never a skip
- An unreadable folder was filed as `skipped_type`, so the batch was `complete`. Read errors are now
  checked before the file type: it is `source_unreadable` and the batch is `partial`.
- Any error in one file marks that file (`copy_failed`, or a more exact state) and the import goes
  on. `ingest_file.error` holds a fixed code and at most the exception's type name, never its text,
  which can contain paths: `source_unreadable`, `folder_unreadable`, `copy_failed`, `disk_full`,
  `original_missing`, `original_changed`, `unexpected`.
- Names that are not valid Unicode are stored escaped (`\udcff`); the file is opened by its real name.
- Reading a capture time never raises. An oversized image header, a year with no UTC equivalent or
  an impossible file time becomes the usual fallback with its lower time quality.

## D-072: "Already in the project" needs the stored original
(Since D-077 the content is checked too, not only the size.)
- A re-imported file whose content is known is a `duplicate` only if its stored original exists with
  the recorded size. Otherwise it is `copy_failed` with `original_missing` or `original_changed`,
  and the batch is `partial`. Resume makes the same check on files finished earlier.
- This is not a re-hash: a changed original of the same size is still found only by `vanam verify`.
  Vanam does not repair the original by itself, in line with `verify`.

## D-073: Decisions are saved in real transactions
- The connection is in autocommit mode, where `with conn:` opens no transaction. A failure in the
  middle of a save left a decision without its audit row or event state. Every such block outside
  `src/vanam/web/` now uses `transaction()`, and a test refuses new ones. History stays append-only.

## D-074: Reports use the latest human decision
- The latest standing accept, correct, reject or mark-empty decides. The machine label is used only
  for events nobody has decided. Marked empty: counted under "events marked empty". Rejected with no
  replacement: "events with no label" (human), not the next machine guess.
- Skip means "later", so it does not hide an earlier answer. An undone decision does not count.
- A person or vehicle event that a reviewer marked empty is counted as empty, and the checklist names
  it so an officer can look again.
- Camtrap DP: marked empty is one human `blank` observation, and suggestions marked wrong are not
  exported. Accepted events still carry the machine rows next to the human ones, as before.

## D-075: Unfinished imports stay out of reports until acknowledged
- The rule was documented but not implemented. The range report and Camtrap DP now count only imports
  that are `complete` or acknowledged. An event with any photo from another import is left out
  whole, because its label may rest on that photo.
- The checklist (now also in the CSV) names each import left out, with its number of events, and each
  acknowledged one that is counted although files are missing.

## D-076: Only finished photos on the same volume prove the same card
Tightens D-070.
- `import_batch.source_volume` (migration 012, nullable) stores the Windows volume serial number, or
  the device number elsewhere. Two known, different values are never the same card. Older batches
  keep NULL and are matched by their files only.
- A batch is resumed only when the volume is not known to differ, every file it recorded with a size
  is still there with that size and time (finished or still waiting), and at least one of them is a
  photo or video it finished (`copied_verified` or `duplicate`).
- So a batch that recorded no file, finished only skipped types, finished nothing, or met an
  unreadable root is never resumed. It stays `interrupted` or `partial`, and a new batch starts with
  the camera given for it. D-070 still reused such a batch when the camera was the same.
- A repeated web job brings the first request's camera. If its batch finished no photo, it goes on
  only when the source holds exactly the files that batch recorded; otherwise it is refused.
- Cost: an import stopped before its first photo, or whose waiting files changed or went missing,
  leaves an old batch that someone has to acknowledge. Nothing is copied twice. On Linux a device
  number can change when a card is mounted again, which also starts a new batch.
- Still not covered: a second card with the same serial (or a folder on the same disk) that holds
  every recorded file with the same name, size and time.

## D-077: A duplicate is a claim about the stored content
Tightens D-072.
- Before a file is recorded as `duplicate`, its stored original is compared with what was just read
  from the source. Up to 16 MiB (every photo) it is hashed in full. Longer files (videos) are
  compared at 16 places of 64 KiB, from the first byte to the last. A difference is
  `original_changed`; a stored file that cannot be read is `original_missing`.
- The modification time is not used: `media` does not record one, and a restore from a second copy
  changes it.
- Cost: a re-import also reads the stored photos once. Not covered: damage in a long video between
  the sampled places; `vanam verify` finds that. When a batch is resumed, files it finished earlier
  are still checked by existence and size only.

## D-078: Links on a card are listed, never followed
- `os.walk` enters Windows junctions even with `followlinks=False`, so a prepared card or a folder
  inside an allowed import root could bring in files from anywhere on the computer.
- Symlinks, junctions and every other reparse point (OneDrive placeholders too) are recorded as
  `skipped_type` with the note `link not followed`. The batch can still be `complete`; the link is in
  `IngestResult.problems` and a warning is logged. The chosen folder may itself be a link.
- A folder can be swapped for a link after the scan. Each file's real path must be inside the source
  before it is read, after it is hashed and after it is copied; otherwise nothing is stored.
- Remaining gap: someone who can swap a folder and swap it back between two of these checks. That
  needs write access to the source while the import runs.

## D-079: ffprobe and ffmpeg come from PATH only and open local files only
- `shutil.which` and Windows itself look in the current folder first, so a card holding `ffprobe.exe`
  could have run it. `find_tool` returns an absolute path from PATH and never the current folder, even
  when PATH names it. Capture times, the probe and frame extraction all use it.
- `-protocol_whitelist file` is set on every input, so a crafted video cannot make them open a network
  address. It can still name another local file.
- On Windows only `ffprobe.exe` and `ffmpeg.exe` are found, not `.cmd` or `.bat` wrappers.

## D-062: The web app answers only requests addressed to itself

Date: 2026-12-26 (Claude, owner-approved safety fixes)

(D-059 to D-061 are used on open draft branches, so numbering continues at D-062.)

- Every request must carry exactly one `Host` header, equal to `127.0.0.1:<port>` or
  `localhost:<port>` for the port the app is served on. Anything else gets 400
  `{"detail": "request host is not allowed"}` before any route runs.
- Why: with DNS rebinding, a web page on another name that resolves to 127.0.0.1 could sign in
  and read photos. The earlier Origin check compared Origin with Host itself, so it passed.
- `create_app` now needs `port`. There is no default, so a caller cannot forget it.
- Cost if wrong: a reverse proxy or another host name in front of the app does not work. That is
  intended.

## D-063: Loopback only, and security headers on every response

Date: 2026-12-26 (Claude, owner-approved safety fixes)

- `vanam serve --host` accepts only `127.0.0.1` and `localhost`. Other values are refused before
  the project is opened. Forwarded headers (`X-Forwarded-*`) are never believed.
- Every response, including errors, carries a Content-Security-Policy (`default-src 'self'`, no
  framing, no plugins), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: no-referrer`. Every `/api` response is `no-store`.
- The policy has no `unsafe-inline`: the page may not use inline scripts or `<style>` blocks.
- An unexpected error is a plain 500 `{"detail": "something went wrong"}`; the details go to the
  log only.

## D-064: Sessions live on the server, expire, and need a second secret to write

Date: 2026-12-26 (Claude, owner-approved safety fixes). Replaces the signed cookie, the fixed
12 h session and the `X-CSRF-Token` header of D-038 and D-053.

- Signing out ends the session on the server; a copied cookie is useless afterwards. Before, the
  cookie stayed valid for up to 12 h. Sessions are held in memory, so restarting `vanam serve`
  signs everybody out. No migration was needed.
- `[app] session_idle_minutes` and `session_max_hours` are [UNKNOWN] values: `vanam serve` refuses
  to start until both are set. **Existing projects must add them to vanam.toml.** The routes the
  page polls by itself (`/api/status`, `/api/session`) do not count as activity.
- Sign-in returns `token` once. Every write must send it as `X-Vanam-Token`; no other route
  returns it. Before, `GET /api/session` gave the CSRF token to anyone holding the cookie, and
  cookies ignore ports, so another local program could get full access.
- Every write, sign-in included, must also send `X-Vanam-Request: 1` and come from the app's own
  origin.
- **Limit:** reads need only the cookie, because an `<img>` cannot send a header. A stolen cookie
  can still read what that user may read, until the session ends.
- **Effect on the current `frontend/`:** it sends `X-CSRF-Token` and no guard header, so it cannot
  sign in to this server. It is being replaced; the new frontend sends the new headers.

## D-065: Who may open a photo

Date: 2026-12-26 (Navin: range officers may see photos of people; the rest Claude, owner-approved)

- Photos and events with a person or vehicle are visible to `range_officer`, `protection` and
  `admin`, and hidden from `ranger`. This replaces the provisional role list of D-038. Role names
  are unchanged.
- For a ranger, a frame opens only when a real model has finished a detection pass on it. Before,
  a frame was "unrestricted" until detection had marked it, and frame ids are sequential, so
  photos of people could be opened by guessing ids while analysis ran, or after it failed.
- A pass by the mock models does not count: their output is fake and says nothing about who is in
  the photo. A run is mock if either of its two models is. **So rangers see no photos in a project
  that has only mock runs**, including the demo from `scripts/e2e_server.py`.
- A refused photo answers exactly like an id that does not exist (404), not 403.
- Limits: this relies on the detector and on `fusion.protection_conf`; a person the detector
  misses is not restricted. An event whose photos are not all checked still appears in the
  ranger's queue; only the photos are refused.

## D-066: Web imports come only from configured folders; rangers may import

Date: 2026-12-26 (Navin: rangers may import; the rest Claude, owner-approved)

- `[app] import_roots` lists the folders (absolute paths) the web app may import from, subfolders
  included. Before, any typed path was accepted, for example `C:\Windows\Web`. Links are followed
  before the check, so a link inside a root cannot lead out of it. A retry is checked again.
- **No list means folder import is off**, with a message that names the setting. Existing projects
  must set it to keep importing from the web app. Upload from the browser and `vanam ingest` are
  not affected.
- A path outside the roots gets the same 403 whether or not it exists, and a network path is
  refused without being opened.
- Card detection now looks only in the import roots. It used to look on every drive letter; that
  was never a check for removable drives, so detected drives are not allowed automatically.
- Roles that may import: `ranger`, `range_officer`, `admin`. `protection` still may not.
- A ranger's view of an import has no `protection_events`, and its event totals count only events
  that ranger may see. Otherwise the total minus their own queue would give the number away.
- **Known gap:** the copy step itself still follows links it finds inside an allowed folder
  (`ingest/scan.py`), so a prepared card or folder can pull in files from elsewhere on the
  computer. To be fixed in the ingest code.

## D-067: One product line, Figma web app as the only UI; Tamil out of scope for now

Date: 2026-12-26 (owner decisions, Navin)

- One product line: the main backend plus the Figma web app (`web/`). The web app is an overlay on
  the existing backend and adds no new backend code. The older `frontend/` is kept only until the
  web app replaces it, then removed.
- Figma is the only design source.
- Rangers may import (already recorded in D-066).
- Range officers may see photos of people (see D-065).
- `U` means Undo in the review keyboard map.
- Tamil is out of scope for now. This replaces the earlier [DECIDED] Tamil requirement in
  `docs/CONTEXT.md`; D-044 (no Tamil text shipped) stays true and is now a deferral, not a gap.

## D-068: No installer before a licence review

Date: 2026-12-26 (owner decision, Navin)

- No installer is distributed before the licences of the AGPL/GPL packages in the optional
  stock-model extra have been reviewed.
- This is a process gate only. It records no legal conclusion about those licences or about what
  distribution would require.

## D-120: Second copy and check from the web app

Date: 2026-12-26 (Claude, ported from the slice 1 line; owner approved the missing routes)

- `[app] backup_roots` lists where the web app may write a second copy: each folder and its direct
  child folders. No list means the web app offers none. Removable drives are not offered by
  themselves, as for imports (D-066). The browser sends an opaque id, never a path.
- The folder is looked up again by the worker right before it writes. A folder that is a link,
  that overlaps the project, or that overlaps the folder the import came from is refused.
- **Nothing is written through a link** inside the target. Before, `vanam backup` followed one.
  This also holds for the command line, which now reports a refused target as one sentence.
- A file has a second copy only while its **latest** attempt on that disk is verified. A disk that
  was emptied and could not be filled again stops counting.
- Every check of the originals is stored in `verify_run` (append-only, migration 013), from the
  web app and from `vanam verify`. A later clean check of the same scope clears the notice.
- Both run as jobs in the import queue, one after the other, under the project lock. A failure is
  stored as a code (`target_gone`, `target_full`, ...), never as exception text.
- Migration 013 rebuilds the `job` table, because SQLite cannot add a value to a CHECK. Ids and the
  rows that point at them are kept.
- **Limit:** the app does not check that a folder in `backup_roots` is on another disk.

## D-121: Stop, and acknowledging an import from the web app

Date: 2026-12-26 (Claude, ported from the slice 1 line; owner approved the missing routes)

- An import can be stopped while it scans or copies, by whoever may import. The file in hand is
  finished; the batch becomes `interrupted`, the job `cancelled`, and Retry carries on. A waiting
  import is cancelled at once.
- Once every file is copied, stop is refused (409 `not_stoppable`). Analysis, a second copy and a
  check run to their end. The request and the end of the copy are decided in one transaction, so a
  stop is never accepted and then forgotten. It is a mark in the database and outlives a restart.
- At start the server marks batches left `running` as interrupted, unless another program holds
  the import lock. Before, that waited for the next import.
- Acknowledging needs `range_officer` or `admin` and a reason. The state and the role are read
  inside the transaction that saves it, on the command line too.
- Refusals keep the usual `{"detail": ...}` and add a fixed `code`.

## D-122: What Home and the notices count

Date: 2026-12-26 (Claude, ported from the slice 1 line; owner approved the missing routes)

- Home counts **detection events, never animals**: events of the active grouping run whose photos
  all come from finished or acknowledged imports (D-075). The latest human decision replaces the
  model's label (D-074). Events marked empty, or archived as empty, are not counted; a rejected
  event is counted without a species. An event with two species counts once for each.
- **A ranger's Home holds nothing from events with people or vehicles:** no count, no row, and no
  photo time on the map, because the time of a hidden photo would point at it. This includes an
  event that only its label (model or human) names as a person or vehicle.
- Limit: `cameras_with_photos` counts cameras, hidden photos included. A camera with only hidden
  photos shows "unknown" to a ranger, not "none".
- The unfinished-import notice counts partial and interrupted imports, since both are left out of
  every count until somebody finishes or acknowledges them.
- Polled routes (notices, import status) do not keep a session alive.
## D-110: Model checks page shows records only, with their limits

Date: 2026-12-26 (build decision, for the owner to confirm)

- `GET /api/model-checks` (`range_officer`, `admin`) reports what the CLI already recorded. It
  computes nothing, writes nothing and returns no paths, predictions or event ids.
- A comparison is shown as "N of M test events match the reviewers' labels" with its test set,
  size, date, 95% interval and the targets given for it. The page always says that nothing is
  validated on field data (G8 not passed), and says so when two intervals overlap.
- Differences from Figma: the word "accuracy" is not used; bars run from 0 to 100%, not from 90%;
  the "decisions prepared for training" photos are left out because Vanam keeps no such record;
  "Training isolation: Passed" became "Not checked", because Vanam cannot see what a delivered
  model was trained on.
- Settings that are not in `vanam.toml` are shown as "Not configured". Mock models and mock
  timings are labelled as fake. The licence note repeats D-068 and gives no legal conclusion.

## D-111: Only an admin switches models in the web app

Date: 2026-12-26 (build decision, for the owner to confirm)

- `POST /api/model-checks/candidates/{id}/activate` and `POST /api/model-checks/rollback` call the
  existing `activate()` and `rollback()`. Both need the admin role, the session token and a second
  confirmation on the page. The request names the comparison, or the active model, that the admin
  was looking at, and is refused if that has changed.
- **Stricter than the CLI:** the CLI also lets a range officer do this, and accepts an older passed
  comparison when a newer one failed. The web app does neither.
- Registering, predicting, comparing, licence review and calibration stay in the CLI.
- **Known limits:** the package is loaded while other requests wait. As with the CLI, activation
  does not compare the package with the registered hash; that is checked when analysis runs.

## D-140: The release checks are real CI steps

Date: 2026-12-26 (build decision, for the owner to confirm)

- `scripts/check_bundle.py` (before `uv build`) fails when `src/vanam/web/static/index.html` is
  missing, or when a built text file mentions `figma.com` or loads an external http(s) asset (CSS
  `url()`, `@import`, `src`, `href`). `scripts/check_dist.py` (after `uv build`) checks both packages
  for the same, for the bundle itself, for anything from `node_modules/` or `frontend/`, and for the
  sdist size. Both are taken from `slice1-import`, moved to this line's folder, and tested in
  `tests/unit/test_release_checks.py`.
- The `hashFiles` guards on the two CI steps are removed: a missing script now fails the build.
- **Known limit:** the scan is by text pattern, so a URL built at run time in JavaScript is not seen.

## D-141: The range report separates archives by a person from automatic ones

- The two kinds share the event state `archived_auto` (D-090). The report tells them apart by the
  latest `manual_archive` or `auto_archive` entry in `audit_log` for the event. An archived event
  with no such entry counts as automatic, as before.
- The archive stats now read "detection events archived automatically" and "detection events
  archived by a person" (CSV and HTML). Neither says anything about animals: they are events.
- Both kinds stay out of the species counts, as before.

## D-142: The import list carries a second-copy summary

- Each job in `GET /api/imports` has `second_copy: {state, verified, total}`, with `state` `none`
  (nothing verified, or no batch yet), `partial` or `complete`. It uses the same count as the
  single-import view (`second_copy_status`: files by content, verified copies still present), so the
  History screen needs no call per import.
- Additive: the one-import view, its reasons and the target name are unchanged. The list route now
  has a response model, so `web/src/api/schema.d.ts` types the list.

## D-143: The packages now contain the web bundle

- The first real run of `check_dist.py` found that the wheel had no web app: `uv build` builds the
  wheel from the sdist, and the sdist left out the git-ignored `src/vanam/web/static`. It also held
  `web/node_modules` and the old `frontend/` (65 MB). `pyproject.toml` now has an sdist target that
  includes the bundle and leaves out node folders, `frontend/`, `demo-data/`, test output and local
  tool folders. Sdist 1.3 MB, wheel 0.65 MB.
- `demo-data/` is not in the sdist. No test or source file reads it.

## D-130: A decision needs photos the caller may open

Date: 2026-12-26 (build decision, for the owner to confirm)

- Decision, undo, second-review and the two grid routes (decide, undo) answer 404, the same as an
  id that does not exist, for an event the caller could not see every photo of: restricted
  person/vehicle events, and events with a photo no real model has checked yet (D-065). Before
  this the page showed a neutral tile but the server still saved the decision.
- An event with no photos at all hides nothing (only Skip is possible there anyway). Roles that
  may view restricted imagery (protection, range_officer, admin) are never refused by this rule.
- `GET /api/events/{id}` gains `can_decide` (true when the caller could open every photo), in
  both review and second-review mode. Reading an event is unchanged: only restricted events 404.

## D-131: A note kept with the decision

Date: 2026-12-26 (build decision, for the owner to confirm)

- `POST /api/events/{id}/decision` takes an optional `note`: trimmed, at most 500 characters (more
  is a 422), blank is stored as nothing. It goes into the existing `review_action.note` column, so
  there is no migration and the append-only triggers still apply: a note is never edited. The
  standing decision in the event detail carries it as `standing.note`.

## D-132: Event history

Date: 2026-12-26 (build decision, for the owner to confirm)

- `GET /api/events/{id}/history` lists every action on the event, oldest first: decisions, undo
  markers (`kind: "undo"`, `undoes_id`) and second reviews. Each has the person's name in the app,
  time, labels, rejected labels, note, and whether a later undo took it back. No paths, no user id.
- Same visibility as reading the event (restricted: 404 for rangers). It also answers 404 to a
  person whose blind second review of that event is still waiting, because the history would show
  them the first reviewer's labels.

## D-133: Queue states 'needs a label' and 'decided', and counts

Date: 2026-12-26 (build decision, for the owner to confirm)

- `GET /api/queue?state=needs_label` lists events whose standing decision is a Reject (can't tell,
  no species yet). `state=decided` lists those whose standing decision is accept, correct or mark
  empty. The two never overlap; skipped and pending are as before.
- `GET /api/queue/counts[?camera=]` returns `pending`, `skipped`, `needs_label`, `decided`,
  `second_review` and `restricted_waiting` for the caller's role. `restricted_waiting` (pending
  person/vehicle events) is null for roles that may not view them: a number would reveal what the
  queue hides.

## D-134: 'All frames agree'

- Event detail gains `frames_agree`: true when every photo's best animal box got the same top
  species, false when they differ, null with fewer than two classified photos and in blind second
  review. It is a model output, not a statement that the species is right.

## D-135: Model name on suggestions

- Each suggestion gains `model: {name, version, is_mock}` taken from the classifier of the run
  that made it (null fields if the run did not record them). Nothing else of the run is sent.

## D-136: 'Visit N of M'

- Event detail gains `visit_number` and `visit_total`: the event's place among the events waiting
  in the same list (pending, or skipped for a skipped event; the second-review sample in that
  mode), for the same role and camera filter. Null once the event is decided or not in the list.
  Here a "visit" is a detection event, as everywhere else in the app.

## D-137: Photo count on queue rows

- Queue and grid rows gain `photo_count`: the number of distinct photos (frames) in the event.

## D-080: The Visits page shows main's detection events; four thin routes, no new detection code

Date: 2026-12-26

- A "visit" on screen is an `event` of the active grouping run. The page is a view of what the
  import job already produces: no new grouping or fusion rule, table, migration or worker.
- Routes, all in `src/vanam/web/api/visits.py`: `GET /api/visits/batches`, `GET /api/visits`,
  `GET /api/visits/{event_id}` and `POST /api/visits/batches/{batch_id}/prepare`.
- Differences from the slice 2 draft spec (written against the older app): visits with a person or
  vehicle are left out for rangers instead of shown without photos, photos come straight from
  `/api/frames/...`, and the import job does the work.
- Differences from Figma: "Detect animals" and "Identify species" are links named after the page
  they open, because both models have already run by then. The species-area switch is a line of
  text, because the area is a setting in `vanam.toml`. Totals count visits, never animals. An
  import picker and the date of each visit were added.

## D-081: "Prepare visits" runs the import's own job again

Date: 2026-12-26

- It queues the `prepare` job for files that are already copied. The copy step counts as done, so
  the card is not needed. An import made with the command line has no job and gets one.
- Roles: the same as for importing (D-066). `protection` may look but not prepare.
- It refuses, with a reason, when the import is being worked on, its copy did not finish, there is
  nothing left to do, or a setting is missing. Missing settings are named; none has a default.
- Without ffmpeg or `video.frame_interval_seconds`, photos are prepared and the page says how many
  videos were not checked. An unread video is "not checked", never "no animal detected".
- A visit fused before its video could be read is fused again only if it is still pending and has
  no review action, suggestion, or person or vehicle flag. No review is ever overwritten.

## D-082: What a ranger's Visits page may give away

Date: 2026-12-26

- Visits with a person or vehicle are absent from the list, totals and numbering, so no gap in the
  numbers shows. Asking for one gives the same 404 as an id that does not exist.
- A static sentence tells every ranger that some visits may not be listed for their role. It is
  shown whether or not anything is hidden.
- A photo no real model has checked is a neutral tile that does not give the reason. Its boxes are
  not sent, and the page never requests it.
- A person or vehicle box below the protection limit does not hide a visit, but is not sent to a
  ranger either.


## D-083: Visit pages count visits and files, never animals

Date: 2026-12-26

- This number was cited by `src/vanam/web/api/visits.py` (D-080 to D-083) but had no entry. It
  records the rule that file already states: every count on the Visits page is of visits (events of
  the active grouping run) or files, never of animals. The Visits page shows no per-species total.
- Nothing in the code changed for this entry.

## D-090: A manual archive is an event state, written with main's own archive tables

Date: 2026-12-26 (Archive screen; choices by Claude within the scope the owner approved)

- A person ticks detection events and archives them. No migration: the event gets the existing state
  `archived_auto`, each photo gets an `archive_decision` row with `calibration_id = 'manual'` and
  `threshold = 0.0`, and `audit_log` gets `manual_archive` with the user. That log entry, not the
  state name, tells a manual archive from an automatic one.
- It writes no `review_action`, so it never counts as "a human confirmed nothing is there".
- All or none: each event is checked again in the same transaction. The grouping run is frozen, as
  after a review. Files, captures and detections are not touched.
- **Known gap:** the range report (`export/report.py`) calls every event in this state
  "auto-archived events", which is now wrong for manual ones. Not changed here.

## D-091: What counts as a possible empty

- Pending, not restricted for the reader, no person or vehicle, every photo with a finished detection
  pass, and **no box at any score in any run**. No threshold is needed. An event with a weak box stays
  in review, so a detector that stores many weak boxes makes this list short.
- The proof of analysis is `frame_analysis`, not `event.analysis_coverage`. Fusion looks for a model
  run through its detections, so an event without any detection is marked `none`, never `complete`.
  **Found in main, not changed here:** for the same reason `vanam archive` and the grid's "empty" set
  never contain an event that has no detection at all.
- Rangers are offered only photos a real model has checked (D-065); the page says how many it left out.
- An event in which an audit found something is not offered again.

## D-092: Roles in the archive

- Everybody signed in can read the lists and the policy page, with restricted events hidden from
  rangers. `ranger`, `range_officer` and `admin` archive, and restore what a person archived.
  `protection` only reads.
- Restoring an automatically archived event, drawing a sample and answering it stay with
  `range_officer` and `admin`, as the command line requires (D-041).
- `U` undoes the last archive on the page. It names the archive action it reverses, so it cannot undo
  a later one.

## D-093: Audit sample size and miss-rate limit are not configured until the division sets them

- New keys `[archive] audit_sample_photos` and `miss_rate_limit` (a fraction). Absent or invalid means
  "Not configured", and no sample can be drawn from the web app without a size.
- The older `audit_sample_size` is not used by the web app: the project template writes 30 into every
  project, so its presence does not show that anybody chose it. The command line still uses it.
- The policy page is read-only and always "Off". Calibration and officer approval are shown as later.

## D-094: The random audit

- The unit is an archived photo, as in `docs/CONTEXT.md` step 6 and `draw_sample`, not an event. The
  seed, the number of photos drawn from and the drawn ids are logged. One sample is open at a time;
  samples are reported one by one, not pooled.
- An answer is saved once and cannot be changed; the Figma "Reopen audit" is therefore not built. The
  page asks for a choice and then Save. "Decide later" saves nothing.
- A find returns the event to review. A person or vehicle also restricts the photo and gives the event
  protection priority. These steps come before the answer is saved, so that a stop midway never leaves
  a found person visible to rangers or a found event in the archive.
- No rate is shown until every drawn photo has an answer.

## D-095: Exact interval, compared at its upper end

- The result is shown with the exact binomial (Clopper-Pearson) 95% interval, rounded outwards.
  `audit-report` on the command line keeps its Wilson interval.
- The limit counts as shown to be met only when the upper end of the interval is within it and the run
  is not a mock. The Figma sample (4 misses in 1,000 against 0.50%) would not pass.

## D-100: The Reports screen calls the existing exports, through five routes

Date: 2026-12-26

- `src/vanam/web/api/reports.py`: list, preview, generate, open, download. All numbers come from
  `export_report` and `export_camtrap_dp`; the routes read the finished files back and add nothing.
- **No period or camera filter.** `export_report` covers the whole project and has no such option, and
  this change may not alter it. The screen says so instead of offering a filter that does nothing.
- The Figma tiles Photos, Visits and Animal visits, the photo per row, the outcome bar and the
  learning queue have no source in the report and are left out. The tiles show marked empty, time
  unknown, distinct labels, archived and restored. The files are CSV and HTML, not PDF.

## D-101: Range officers and admins use reports; rangers and protection do not

- A report counts events with people and vehicles, which rangers are not told about (D-066). So the
  roles are those that may acknowledge an import (`ACK_ROLES`), for viewing as well as generating.
  Main has no rule that gives `protection` reports, so that role is refused too.
- A download also needs the session token (`X-Vanam-Token`), although it is a GET.

## D-102: Web reports live in exports/reports/<id>

- The server makes the id (kind and UTC time). No request can name a path, an unknown field in the
  request is refused, and only the fixed file names of that kind are served. If the reports folder,
  a report or a file is a link, it is refused.
- `about.json` is written last, in the same step as the `report_generated` audit row. A folder
  without it is unfinished and is not listed; a failed export removes its folder.
- Reports made with `vanam export` stay in `exports/<date>/` and are not listed.

## D-103: Mock results: no report, and the screen says why

- Main refuses to export mock analysis (409 here). The screen shows a banner in place of the numbers
  and offers no Save button. Reports saved earlier from real results can still be opened.

## D-150: The old `frontend/` is removed

- `web/` is the only UI, so `frontend/` (the old React app and its Playwright specs), its CI job
  (`frontend-legacy`) and its `.gitignore` line are gone. Nothing in `web/`, `src/`, `scripts/` or
  `tests/` imported from it or read its dist; the app is built from `web/` into
  `src/vanam/web/static/`. `scripts/e2e_server.py` no longer writes `frontend/e2e/.card2-path`;
  it stays, because `scripts/load_bench.py` and the usability pack use it.
- Server code: none removed. `create_app` only serves the built bundle and the JSON API, and every
  route is kept, whether or not `web/` calls it yet.
- E2E coverage: `web/e2e` covers review (keyboard, reject, Can't tell, expired session, restricted
  thumbnails, no scroll), grid triage, import, a11y (Home, Import, review) and the home security
  and no-external-URL checks. Not ported, by decision: the old smoke login-page axe scan, the
  old "ranger logs in and lands on /review" check, and the old "rangers cannot open the cards
  page API" check (the web import spec covers the protection role).
- The sdist excludes and `check_dist.py` still refuse `frontend/` paths, as a guard.

## D-160: Spreadsheet formulas in exported CSV cells are neutralised

- Free text a person types (decision labels, camera names, import labels, notes) can start with
  `=`, `+`, `-`, `@`, tab or CR, which a spreadsheet would run as a formula. Every cell of the
  range report CSV and the Camtrap DP tables goes through `export/csvsafe.safe_cell`: such a cell
  gets one leading `'`.
- Numbers, strings that are plain numbers (a negative longitude) and a lone `-` placeholder stay
  as they are. JSON and HTML output are unchanged (HTML is already escaped).

## D-161: Detector weights are hash-checked before they are loaded

- `torch.load(weights_only=False)` unpickles the file, so a replaced `.pth` could run code.
  `StockDetector` now checks the file's sha256 against a pinned value before `torch.load` and
  refuses, with a clear message, on a mismatch or when no hash is available. The pin is
  `MDV6_SHA256` (the value in docs/RUNBOOK.md); a model package passes the hash from its
  manifest, which `inspect_package` has already verified.
- `weights_only=True` could not be tried here (the weights and torch are not installed in this
  environment). The checkpoint is a full training archive, so `weights_only=False` stays, and is
  only reached for bytes whose hash matches. Revisit when the weights can be tested.

## D-162: What a browser may be told, and who may stop an import

Date: 2026-12-27

- Older import routes (`/api/imports*`) return one fixed sentence in `error`, never the exception
  text. A problem file keeps only its short code (`hash_mismatch`, `disk_full`) or one of two fixed
  sentences. A ranger gets the folder name of `source`, not its absolute path; range officers,
  protection and admins keep the full path. The text is still stored for the log.
- `GET /api/imports/cards` and `/api/import/backup-targets` still send absolute folders to every
  importer: the Import page's picker shows them and the card path is the value posted to start an
  import. Left as is, by decision.
- Triage decide answers a hidden event and a nonexistent id with the same "not found".
- `GET /api/events/{id}` sends a ranger no person or vehicle box (same rule as visits). When mode is
  `review`, a person who owes the event a blind second review gets no suggestions and no standing
  answer, as in `second_review` mode.
- Uploads refuse Windows device names (NUL, CON, COM1...), a colon and `< > " | ? *` with a 400, and
  remove their staging folder when anything fails or the request is cancelled.
- Free text typed by a person is limited: 200 characters per decision label (50 labels), triage
  label, camera and import label; 422 above that. Notes stay at the stricter 500 set earlier.
- A locked account gets the same sign-in answer as a wrong password. The lock and the audit entry
  stay.
- Stopping an import needs the person who started it, or a range officer or admin: 403 `not_yours`.

## D-163: Report downloads keep the session token

Date: 2026-12-27

- `GET /api/reports/{id}/files/{name}` needs the session cookie and the `X-Vanam-Token` header (the
  rule of a write route), unlike other GETs, so a bare link or a page that merely embeds the URL
  cannot fetch a report. The web client's `api.download` sends the token. A plain `<a href>` to a
  report file will answer 403: do not add one.
- Report ids and file names come from fixed patterns; nothing a request says reaches a path.

## D-180: The stock classifier gets the country filter and, by default, the whole frame

Date: 2026-12-27

- **Geofence.** `StockClassifier` now applies SpeciesNet's own geofence and taxonomic roll-up to its
  top-5 for `model.country` / `model.admin1`, using the taxonomy and geofence tables in the model
  folder (offline). The processed label comes first; labels blocked for that country are dropped.
  Before this, `country` was accepted and ignored. `admin1` must be exactly 2 characters
  (`ConfigError` otherwise). New runs record `geofence = "speciesnet-v1"` in `params_json`, so
  results made without the filter are never reused as filtered ones.
- **Whole frame.** New `[model] classify_input = "frame" | "crop"`. `frame` classifies the whole photo
  once (as `SpeciesNet.predict` does) and gives that result to every picked animal box of the photo;
  the detector's boxes still give localisation and counts. Version string `...+vanam-frame-v1`;
  `crop` keeps the earlier behaviour and `...+vanam-crop-v1`. New projects get `frame`; a
  `vanam.toml` without the key means `crop`, so existing projects do not change under their feet.
- **Reason.** The published SpeciesNet model is a full-image model. Feeding it tight detector crops
  gave it inputs it was not trained on (a second top/bottom trim, then a non-aspect stretch). On 12
  demo photos, whole-frame input fixed 2 of 3 leopard frames that came back jaguar, the peacock that
  came back human, and a US deer that came back domestic cattle. That is an observation on 12
  photos, not validation; see docs/MODEL_EVAL_SANITY.md. No accuracy is claimed.
- **Speed.** One decode per photo and one classifier call per chunk of photos instead of one per box;
  `model.device` ("cpu" | "cuda" | "auto") already decides where it runs.

## D-190: Empty-frame false alarms are detector clutter hits; a frame-level blank rule cuts them (eval only)

Date: 2026-12-27

- **Cause, measured on split=tune.** The detector preprocessing is not the cause. `StockDetector`
  resizes to 640x640 with `T.Resize((640, 640))` + `ToTensor` (stretch, no normalisation), which is
  exactly what PytorchWildlife's own `RTDETRApacheBase` does (`transform`, `single_image_detection`,
  `batch_image_detection`), and the checkpoint is loaded the same way (`ema.module`). Re-running the
  1,025 tune photos with letterbox (keep aspect, grey pad to 640) gave the same numbers: empty-frame
  false alarms at 0.5 were 54.0% (stretch) and 56.0% (letterbox); camera-trap animal recall at 0.5 was
  99.5% and 99.0%. So no preprocessing change was made and the adapter version is unchanged. The false
  boxes are real detector hits on forest clutter (leaves, stems, shadows, a vine, a lens flare): of the
  81 tune empties with an animal box >= 0.5, the median box covers 0.75% of the frame (animal photos:
  16%), and the median score is 0.63 (animal photos: 0.96). SpeciesNet's own reference also runs the
  detector at a low threshold and filters later; it does not give a way to separate these.
- **Thresholds alone do not fix it.** Any animal box on tune empties (150) vs recall on tune photos
  with an animal (camera trap n=207, field n=668); at each threshold:

  | threshold | empty false alarms | person on empties | ct recall | field recall |
  |---|---|---|---|---|
  | 0.2 | 100% | 17 | 100.0% | 98.1% |
  | 0.3 | 97.3% | 10 | 99.5% | 97.3% |
  | 0.4 | 76.7% | 6 | 99.5% | 94.8% |
  | 0.5 | 54.0% | 5 | 99.5% | 90.7% |
  | 0.6 | 32.0% | 3 | 98.6% | 85.5% |
  | 0.7 | 16.0% | 1 | 96.6% | 82.8% |
  | 0.8 | 6.0% | 0 | 95.2% | 77.8% |
  | 0.9 | 2.0% | 0 | 87.9% | 62.4% |

  A minimum box area (fraction of the frame) at threshold 0.5: 0.25% gives 49.3% false alarms and
  loses 2.8 points of field recall; 0.5% gives 35.3% and loses 5.1; 1% gives 24.0% and loses 10.5 and
  1.4 on camera traps. Every setting that loses more than 2 points of recall was rejected.
- **The rule.** The whole-frame classifier (D-180) says blank, with a high score, on most of these
  frames. `EmptyRule` (src/vanam/empty_rule.py): an animal box at or above `alarm_conf` counts, unless
  the frame's top-1 is blank at >= `blank_score` AND the best animal box is below `blank_max_conf`.
  A grid over alarm_conf 0.3-0.6, blank_score 0.5-0.95, blank_max_conf 0.6-0.95, minimum area 0-2%,
  decided on tune only, limited to <= 2 points absolute recall loss against the 0.5 baseline on camera
  traps and on field photos, gave the lowest false-alarm rate at **alarm_conf 0.4, blank_score 0.9,
  blank_max_conf 0.7, no area filter**: tune empties 54.0% to 28.0% false alarms (81 to 42 of 150);
  camera-trap animal photos found 99.5% to 98.6% (206 to 204 of 207); field photos 90.7% to 88.9%
  (606 to 594 of 668). A minimum area added nothing once the blank rule was in.
- **Where it applies.** `vanam eval` only (`--alarm-conf 0.4 --blank-empty-score 0.9
  --blank-empty-max-conf 0.7`; the settings are stored in run_meta.json and the report gets an
  "Empty-frame rule" section). It is NOT wired into `vanam analyze`, and no config key or template
  default was added, because every app place that reads detections would then need to agree on what a
  cleared photo is (the review boxes, the animal flag on visits, fusion, burst reuse copies), and a
  schema choice (a suppressed flag on detections vs dropping rows) belongs to the owner. The rule is
  off unless the flags are given.
- **Not addressed.** Person boxes >= 0.5 on empties (5 of 150 on tune) are unchanged: the rule only
  concerns animal boxes, protection_conf is deliberately low, and the set has no person
  photos, so person recall cannot be checked and raising a person threshold would be a guess.
- **Caveats.** The 150 tune empties are one source (WCS Camera Traps, forest); the rule has four
  free values chosen on them; the blank answer comes from the same model family as the detections'
  context. Proxy data, not validation for the owner's cameras.

## D-170: The real models are the default; mock is opt-in

Date: 2026-12-27

- Owner requirement: one project, with the real models loaded, mock data not the default, an app
  that actually works. `vanam init` now writes `detector = "stock"` and `classifier = "stock"`;
  `vanam init --mock` (or setting both to `mock`) is the only way to fake models. A config without
  the keys also means `stock`. Tests, CI and e2e fixtures pass `mock=True` / `--mock` explicitly.
- Weights are per user, outside every project: `VANAM_WEIGHTS_DIR`, else `%LOCALAPPDATA%\vanam\weights`,
  else `~/.local/share/vanam/weights`. `vanam.toml` paths and the old env variables still win.
  `vanam models fetch` downloads the detector (Zenodo, parallel range requests, resumable) and the
  SpeciesNet classifier (kagglehub), checks both against pinned sha256, and installs only on a match.
  `vanam models status` lists them (exit 1 if not all verified). Weights are never committed.
- Missing weights never fall back to mock: `serve` and `analyze` exit 1 with plain ASCII text naming
  the missing file and `vanam models fetch`. The web app reports `models_missing` in `/api/status`
  and `/api/notices`, shown as a banner and a notice; Model checks says the weights were not found.
- Chosen behaviour: `serve` refuses to start rather than start in a broken state.

## D-171: Sample data is a separate, optional path with cached real results

Date: 2026-12-27

- `vanam sample-data load` imports demo cards A-C and replays the stock models' recorded answers
  (`demo-data/cache/stock-analysis-v1.json`, keyed by photo sha256, with the model names and
  versions recorded) through the normal analysis, grouping and fusion steps. No model runs and no
  weights are needed, so the sample opens in seconds.
- The run is stored with `adapter = stock`, `is_mock = 0` and `hardware_json.cached_sample`; the
  detector and classifier JSON are the stock models'. The app shows an info notice and "(cached
  sample result)" next to the model name. Because the model and settings match, a later live
  analysis skips these photos and only analyses new ones.
- The cache is made by `scripts/build_sample_cache.py` (real models, about 10 minutes CPU). It is
  an observation of one run on public demo photos, not evidence of accuracy.
- `--accept-placeholders` writes demo placeholder settings (event gap, session limits, accepted
  placeholder thresholds) into `vanam.toml`; without it the command lists what is missing.

## D-200: Optional local species suggestions for coarse answers (default off)

Date: 2026-12-27. Owner approved "local species list".

- **Problem.** For India, SpeciesNet's country filter (D-180) blocks its top pick (white-tailed deer for a
  chital) and the answer rolls up to "cervidae family", "cat family", "mammal". docs/MODEL_EVAL.md shows many
  Indian species are only ever named at that coarse level.
- **What was added.** `[model] local_species = "off" | "suggest"` (default `off`; no default changed). In
  `suggest` mode `StockClassifier` still returns exactly the same `top_k` (label and score), and the
  `ClassifyResult` gets an optional `suggestions` field: a list of `Suggestion(slug, name, scientific,
  kind, score)`. With `off` the field is `None` and the result is identical to before (tested). Nothing is
  wired into analyze storage, the DB or the review UI; routing of these suggestions is a separate step.
- **D-201: list file.** `src/vanam/data/local_species_IND.csv` (77 species; `local_species_<ISO3>.csv` is
  looked up by the run's country, no file means no suggestions). Columns: slug, common and scientific name,
  class/order/family/genus, priority (encounter-rate rank from eval/SPECIES_PRIORITY.md, a plain tie-break),
  `label_keys` (the species' own SpeciesNet labels, if it has any) and `hint_keys` (look-alike foreign
  SpeciesNet labels). Written by hand from public field-guide knowledge; **not reviewed by a wildlife
  expert**. It was written knowing the evaluation species, so "the true species is somewhere in the full
  list" is close to true by construction: the informative numbers are the capped hit rates and the list
  length. A test checks every label key against SpeciesNet's taxonomy file when the weights are present.
- **D-202: when and what.** Only when the model's (country-filtered, rolled-up) top-1 stops above species
  level and has at least a class: the suggestions are the list's species whose lineage lies under that label
  (family -> its species; genus -> its species; order/class -> all of them). A species label, blank or the
  root "animal" gives none; so does a country without a list.
- **D-203: ordering.** By SpeciesNet's raw top-5 from before the country filter, kind first, then raw score,
  then the list priority: `raw` (the species' own label is in the raw top-5), `hint` (a look-alike foreign
  label, e.g. white-tailed deer for chital, is; a hint only), `taxon` (a raw genus label contains it),
  `listed` (no evidence). The kind is returned so a UI can show hints as hints. Chosen on split=tune against
  score-first and priority-only ordering (tune, first 3 hit: kind-first 199/229, score-first 188, priority
  only 179).
- **D-204: eval.** `vanam eval --local-species suggest` runs one extra whole-frame classification of every
  animal photo with a box >= the floor, writes `suggestions.csv` and appends a "Local species suggestions"
  section to report.md; results.csv and every existing report number are unchanged. The mode is recorded as
  `local_species` in run_meta.json, and in `vanam analyze` run params only when it is not `off`. Stored model
  labels are not version-suffixed because they are unchanged. The section's denominator is photos whose
  top-1 is a rolled-up taxon containing the true species (the "rolled_up" outcome), with the exclusion list
  applied (`--exclude eval/EXCLUDED.csv`).
- **Results and caveats:** see "Local species suggestions" in docs/MODEL_EVAL.md. Tune was used to pick the
  ordering; test was run once afterwards. Public proxy set, hand-written list, no accuracy claim.

## D-210: Confidence routing rule: species-level label, score >= 0.60, margin >= 0.60 (chosen on tune)

Date: 2026-12-27 (Claude, for Navin's review). Owner policy: route low-confidence answers to a person.

- **What "routing" means here.** The app already puts every animal event in front of a ranger. A
  routing rule only decides which events are marked "Confident suggestion" and which "Needs a careful
  look", and (optionally) how the queue is ordered. It never accepts, rejects, hides or deletes
  anything. Human decisions stay append-only, counts stay "detection events".
- **What existed before.** The only uses of model confidence were: `suggest_min_score` (a label must
  reach it to become a suggestion), `protection_conf` (person/vehicle flags), the fuse_v1 rule that
  marks an event `uncertain` when more than one label passes `suggest_min_score` (queue priority class
  2 of 4, D-035/D-036), and the optional fuse_v2 `abstain_below`. The queue shows the top suggestion
  without any statement of how sure the model is. Grid triage (D-054) offers only single-suggestion
  events and never uncertain ones.
- **The rule** (src/vanam/confidence.py, `[review] confident_score`, `confident_margin`, both 0.60):
  confident = the top label names a species (a family, genus, order, class or blank label never does),
  its classifier score >= 0.60, and score minus the runner-up's score >= 0.60. Anything missing,
  tied, malformed or out of range is "careful". Scores are model scores, not probabilities.
- **How it was chosen.** On the camera-trap tune split only (n=177 answered animal photos after
  eval/EXCLUDED.csv, run `fixed`), over score limits 0.30-0.95 and margins 0-0.8: the highest exact
  rate among settings that keep about 75% of photos. Score alone gives 88.3% exact at 87% coverage
  (0.50) down to 93.3% at 59% (0.90); the margin adds a little at the same coverage. The curve is
  flat: 0.60/0.60 gives 92.8% exact on 78.0% of tune camera-trap photos. The field-photo split was not
  used to choose.
- **Test split, evaluated once** (same run, same exclusions), confident photos: camera trap tune
  128/138 exact (92.8%), test 115/130 (88.5%, 77.4% of the 168 answered photos); field photos tune
  40/79 (50.6%, 16.4% coverage), test 45/86 (52.3%, 18.2%). The photos not marked confident were
  exact 33.3% (13/39 tune) and 39.5% (15/38 test) on camera traps. So among camera-trap photos the
  rule separates a group that is right about nine times in ten from one that is right about one in
  three, on this proxy set. On field photos most of the 60% rolled-up answers can never be confident,
  and the species-level ones are right about half the time even above 0.9.
- **Where it applies.** The `Confidence routing` section of `vanam eval` (tables per source type,
  tune split) and the queue (D-211). Not used by fusion, grid triage, archive or exports.
- **Caveats.** The camera-trap proxy rows come from other countries; none of this is validation for
  the owner's cameras. Field photos are daytime iNaturalist photos, single well-framed animals, so
  their numbers are a proxy for nothing in particular. Tune n=177 means the 92.8% could be a few
  points either way; the test drop to 88.5% is within that noise but should not be read as the
  expected rate. Empty frames: of 80 tune and 73 test false alarms (animal named on an empty frame)
  the rule calls 2 and 0 confident. The limits are development placeholders until the owner's own
  labelled frames exist.

## D-211: The queue carries a server-computed `confidence_band`, a badge and an optional order

Date: 2026-12-27 (Claude, for Navin's review)

- `GET /api/queue` rows (and grid rows) gain `confidence_band`: `confident`, `careful` or `null`.
  It is computed on the server, read only, from stored classification rows
  (src/vanam/confidence_events.py): the event's best animal box (highest detector confidence) in the
  run that made the top suggestion, its rank-1 and rank-2 scores, with the rule of D-210. It is
  `careful` whenever the top suggestion is not that box's own rank-1 label, the event is
  `uncertain` (several species), or coverage is not complete. It is `null` for events with no
  suggestion, for protection events (they already have their own cue and group) and for blind
  second-review rows.
- The eval signal is a photo's top-1 and top-2 from its best box. The stored fused event score is
  deliberately not used: fuse_v1 sums detector confidence x classifier score over frames and is not
  on the same scale.
- Labels that are not SpeciesNet-style 7-field labels (the mock classifier, a custom label set)
  are never species level, so they are always `careful`. That is the safe direction.
- `GET /api/queue?sort=careful_first` keeps the priority classes in order (protection, uncertain,
  normal, low) and puts `careful` and unbanded events ahead of `confident` ones within a class. It
  only reorders; every event is still listed and still decided by a person. Default order is
  unchanged.
- UI: a small text chip ("Confident suggestion" / "Needs a careful look") in the existing chip row of
  a queue row, and an "Order" select next to the camera filter. Existing tokens and the `chip` style,
  no new colours, no change to any contrast. The review screen and the grid are unchanged.
- Cost if wrong: a "Confident suggestion" chip could make a ranger glance instead of look. It is
  wrong about one in ten on the proxy set (D-210), the chip says "suggestion", and nothing is
  pre-decided. If that proves a problem, set `confident_score = 1.0` to turn confident off.

## D-212: Routing never decides

Date: 2026-12-27 (Claude, for Navin's review)

The band is not stored, not audited, not used in any decision, count, export or report other than
the eval section. It cannot change an event's review state or priority class, cannot filter events
out of a list, and no endpoint accepts it as input except the sort option. A change of limits in
vanam.toml takes effect on the next request and touches no data.


## D-220: The empty-frame rule can be turned on in the app; marked photos stay reachable

Date: 2026-12-27

- **What it is.** `[model] empty_rule = "on"` makes `vanam analyze` apply D-190's rule
  (`EmptyRule.says_empty`, the same function `vanam eval` uses; defaults `empty_alarm_conf` 0.4,
  `empty_blank_score` 0.9, `empty_blank_max_conf` 0.7) to every analysed photo, after detection and
  classification, and store the verdict. The template writes `empty_rule = "off"`, and a
  `vanam.toml` without the key is off, so no existing project changes. It is off by default because
  the evidence is a public proxy set (D-190), not the owner's cameras, and the template's default
  models are the mock ones. `on` needs `classify_input = "frame"` (the rule reads the whole-frame
  answer) and refuses to start otherwise. Mock runs never get a verdict: the mock classifier's
  "blank" is invented.
- **Stored, not deleted.** Migration 014 adds `frame_empty_rule` (frame, model run, verdict 0/1,
  the rule values and version `empty-v1` as JSON, time) and `empty_decision` (a ranger's
  "there is an animal" and its undo). Both are append-only (triggers). The rule's values are stored
  with each verdict rather than in the run's `params_json`: putting them there would start a new
  model run, and re-detect every photo, just to turn a post-processing rule on or change a number.
  Because the verdict only reads stored detections and classifications, `vanam analyze` applies the
  rule to already-analysed photos without running a model, and running it again changes nothing.
  Detections and classifications are never touched. A changed rule appends new verdicts; the newest
  verdict of a photo counts.
- **What counts as "photo says empty".** The verdict is 1 when no person or vehicle box is at or
  above `protection_conf`, no capture of the photo is restricted, and the rule says no animal.
  This includes photos with no box at all, as in the D-190 table. A photo with a person or vehicle
  is never marked, whatever its animal boxes say; the protection logic is untouched.
- **What it does to events.** An event is "model says empty" only when every one of its photos has
  verdict 1, it shows no person or vehicle, and nobody has acted on it (no review action, no
  put-back). A human answer of any kind therefore always wins over the rule. Such events leave the
  default queue ("To review" and its next/previous order), the Home detection-event counts, the
  bulk species grids, the Visits animal counts and the report's per-label counts. They are listed
  under a "Model says empty" tab of the queue with a count, as a "Model says empty (N)" link on
  Home, and as their own line in the range report ("events the model says are empty") and a
  checklist note. The Camtrap DP export gives them no machine species observation (a note says so).
  Nothing is hidden from a ranger who looks: the tab, the event page and its photos stay open.
- **Reversible.** On the event page, "Put back in queue" (a ranger may do it, same login, CSRF and
  photo-visibility rules as a decision) appends `not_empty`; the event returns to the queue. U (or
  the Undo button) appends `undo_not_empty` and the event is listed under "Model says empty" again.
  Turning the rule off in `vanam.toml` returns every event to the queue at once; the stored
  verdicts stay as history.
- **The trade, stated plainly.** On the tune split the rule cost about one point of recall on
  camera-trap animal photos (99.5% to 98.6%) and about two on field photos (90.7% to 88.9%), and
  removed roughly half of the empty-frame false alarms (54.0% to 28.0%). Those are proxy-set
  numbers (D-190), not validation for the owner's cameras. A missed animal is not lost: its event
  is one click away in "Model says empty", but a ranger who never opens that tab will not see it.
- **Sanity run through the app path** (GPU, throwaway project, 112 tune photos, one event each):
  see docs/MODEL_EVAL.md, "Empty-frame rule in the app".

## D-221: Counts say what they leave out

Date: 2026-12-27

- Home shows "Model says empty (N)" beside the detection-event count, the queue tabs show their
  own count, the Visits summary has a `model_empty` count, and the range report has a line
  "events the model says are empty" per camera. None of these numbers are animal counts; they count
  detection events, and the marked events are not folded into any other number.
- The rule is not used by auto-archive (D-090, still off by default) and does not change what an
  audit sample draws.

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

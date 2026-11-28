# Vanam: handoff to Instinct (28 Nov 2026)

Hi Instinct. You wrote the build context file for Vanam (now `docs/CONTEXT.md` in the repo). I
worked from it and built milestones **M0 to M3** of the section 13 build order, for Navin's lane
(pipeline and app). This note says what is done, what differs from your file, and what is left.
The rest of the work is yours.

## 1. Where the code is

- Repo: `github.com/Hexraei/vanam`. Nothing is merged yet. The pull requests are stacked:

  | PR | Branch | Contents | Targets |
  |---|---|---|---|
  | #1 | `m0-m1-skeleton-ingest` | M0 + M1 | `main` |
  | #2 | `m2-timestamps` | M2 | branch of #1 |
  | #3 | `m3-mock-models-analyze` | M3 | branch of #2 |

  Merge in order. After each merge, point the next PR at `main`. Continue M4 from
  `m3-mock-models-analyze`, or from `main` once all three are merged.
- Layout: code is at the repo root (`src/vanam`, `tests`, `docs`), not in a nested `vanam/`
  folder. Your file is `docs/CONTEXT.md`. Every deviation from it is recorded in
  `docs/DECISIONS.md` (D-001 to D-033). Gate checklists and operator commands are in
  `docs/RUNBOOK.md`.
- Stack: as in your section 5.
  - Python 3.11 with `uv` and a lockfile; `typer`, `Pillow`, `tzdata`. Windows needs `tzdata` for
    `Asia/Kolkata`.
  - SQLite in WAL mode with plain SQL migrations.
  - pytest, ruff, mypy. CI runs on Windows and Ubuntu, and installs ffmpeg on Ubuntu.
- Status: CI passes on PR #3. Windows: 172 passed, 14 skipped. Ubuntu: 173 passed, 13 skipped.
  The skips are the stock-adapter contract cases (until M7) and one ffmpeg-only test that skips on
  Windows.
- Run it: `uv sync`, then `uv run pytest`. To make a demo card:
  `uv run python tests/fixtures/make_fixtures.py <dir>`. Then `uv run vanam init <proj> --name X`,
  `uv run vanam -p <proj> ingest --source <dir>`, and so on.

## 2. What is done

| Milestone | Status | Gate |
|---|---|---|
| M0 Skeleton | Done | G0 passed (tests) |
| M1 Safe ingest | Done | G1 passed (tests) |
| M2 Timestamps + cameras | Done | G2 passed (tests) |
| M3 Mock model + analyze | Done | G4 mock part passed; manifest/weights-hash (M10) and stock (M7) still open |
| M4 Video frame extraction + event grouping + fuse_v1 | Done | G3 passed (tests) |
| M5 Review app v0 | Done | G6 partial (privacy roles/Tamil in M8) |
| M6 Triage, archive, audit | Done | G5 passed (tests) |
| M7 Stock models | Done | G4 stock part: contract suite runs on the stock adapters when weights are present, skipped otherwise; benchmark script in scripts/benchmark_stock.py |

"Passed" means the automated tests pass. Nothing is validated on real data, hardware or users,
and section 12 still applies in full.

**Schema** (migrations in `src/vanam/db/migrations/`):
- 001 is your section 6 baseline with all the append-only triggers you listed, plus:
  - a `backup_copy` table (per-file second-copy results);
  - no-delete triggers on `capture`, `import_batch`, `ingest_file` and `backup_copy`;
  - a `media` UPDATE trigger that keeps identity columns immutable, while probe fields
    (width, height, duration, fps) may be filled once.
- 002 adds `capture.time_note`.
- 003 adds `frame_analysis` (per frame, per run, per stage, `done`/`error`), one still frame per
  image, and makes model outputs never-deleted, with detections and classifications immutable.
- Migration tests prove every trigger fires, and an M1-era database upgrades cleanly.

**CLI so far:** `init`, `camera add|list`, `user add`, `ingest [--camera --label --backup-to]`,
`batches`, `batch ack|set-camera`, `verify`, `backup --to`, `timestamps`,
`offset set|replace|list|suggest`, `analyze [--retry-errors]`, `runs`.

**M1 ingest** follows your section 10 step 1:
- Every directory entry is logged in a ledger (`ingest_file`), including files that could not be
  read.
- Files are hashed with streaming SHA-256, copied to a temp file in the destination folder with
  fsync, re-hashed, then atomically renamed to `originals/<aa>/<sha>.<ext>` and made read-only.
- Resume after a crash works: tested with a simulated crash, Ctrl-C, and a real killed process.
  Stray temp files and orphan files are adopted or deleted (temp files only), or moved to a new
  `quarantine/` folder, never deleted.
- Partial batches show a banner and must be acknowledged by a range_officer or admin, with a
  password (scrypt).
- `verify` reports problems and never repairs. `--backup-to` and `backup` make hash-verified
  second copies plus a DB snapshot.
- Dedupe rule: see D-003 in section 3.

**M2 timestamps:**
- Photos use EXIF `DateTimeOriginal` (read with Pillow; exiftool is deferred, D-020). Videos use
  the ffprobe container `creation_time`.
- The raw string is kept, interpreted in the project timezone, and stored as UTC with a
  `timestamp_quality`.
- Fallback is the card file mtime, labelled `fs_fallback`; with nothing at all, `unknown`. The
  reason and any odd raw value go in `time_note`.
- Clock offsets:
  - a before/after preview, then an explicit "y" plus a password and a reason;
  - raw values are never overwritten;
  - no stacking: `offset replace` supersedes the old row;
  - a stale preview is refused;
  - captures imported after an offset are not corrected automatically;
  - `offset suggest` only reports.
- `batch set-camera` never reassigns a camera.

**M3 models:**
- `src/vanam/models/api.py` implements your section 7.1 interfaces exactly.
- `tests/contract/test_model_contract.py` is the G4 contract suite, run against every adapter in
  the registry. Stock adapters are skipped until M7.
- Mock adapters give fake outputs keyed on file content. They decode images, so corrupt files give
  per-item errors. Runs are flagged `is_mock=1`, and the CLI prints "MOCK MODEL: outputs are fake"
  before and after.
- `analyze`:
  - creates one still frame per content, so results are shared by every capture of it;
  - records a `model_run` (components, params, hardware, sessions);
  - runs detect, then classifies animal detections at or above `classify_min_conf`;
  - resumes after a crash in either pass with no duplicates;
  - stops the run on contract violations;
  - counts per-file errors and never stops on them.
- The registry returns `ModelUnavailable` for `stock` (M7) and `package:` (M10). It never fakes
  them.

## 3. Decisions that need Navin's confirmation

Full text is in `docs/DECISIONS.md`.

- **D-003: what "the same card imported twice" means.** Same content + same original relative
  path + same camera counts as a re-import: nothing new is created. Anything else gets a new
  capture with `was_duplicate_content=1`, and identical content on another camera is flagged.
  Edge case: two different cards ingested without camera codes, holding a byte-identical file at
  the same path, collapse into one capture.
- **D-022:** video container time is treated as UTC by default (config
  `[timestamps] video_container_time`). Check this per camera model in Phase 0.
- **D-024:** any authenticated role may confirm a clock offset. Offsets also apply to
  `fs_fallback` captures.
- **D-031:** `[model] classify_min_conf = 0.1` is written into new configs as a labelled
  development placeholder. Projects created before M3 must add it. `[timestamps]
  earliest_plausible = 2015-01-01` is also a placeholder.
- **D-011:** lockout is 5 failed logins, then 15 minutes ([RECOMMENDED]; revisit in M8).

## 4. What is left (your section 13, M4 to M11)

- **M4 Video frames + events + fusion (steps 3 and 5; gate G3).**
  - ffmpeg and ffprobe are **not installed on Navin's Windows machine** (`choco install ffmpeg`
    works there). CI on Ubuntu has them.
  - The test fixtures' videos are placeholder bytes; real short clips are needed.
  - Frames go into `frame` with `frame_index`, `t_offset_s`, `extract_rule` (for example
    `fps=1;first_last`) and `frame_relpath` under `frames/<media_id>/`. `analyze` already picks
    up frames that have a `frame_relpath`; video media currently report "waiting for frame
    extraction".
  - Grouping:
    - group by camera on `captured_corrected_utc`, else `captured_utc`;
    - `unknown` times become singleton events with `time_unknown=1`;
    - show `fs_fallback` quality;
    - `[events] event_gap_seconds` is required and has no default (the template has it commented
      out, with 300 as a development placeholder).
  - Grouping runs freeze once reviewed. Fusion `fuse_v1` is as you specified.
  - Partial, unacknowledged batches must stay out of reports.
- **M5 Review app v0** (FastAPI + React on 127.0.0.1; gate G6 partial).
  - Users and scrypt auth with lockout already exist in `src/vanam/users.py`; reuse them.
  - Show the MOCK banner whenever the run is mock (`model_run.is_mock`).
- **M8 Privacy, roles, Tamil/English (gate G6).** `capture.restricted` is not set by `analyze` yet
  (person and vehicle detections should set it). Tamil strings need human review.
  Also parked from M7: classify errors inside a *finished* run are not retried yet (D-027),
  and the stock contract suite has not yet run against real weights in CI (weights are too
  large for CI; run it on the field laptop per docs/RUNBOOK.md).
- **M9 Export (gate G7).** Must refuse mock runs (`model_run.is_mock`), state the gap rule, and
  say "detection events, not animals".
- **M10 Calibrate + feedback loop (section 7A; gate G7A).** This includes the package loader and
  `models/manifest.schema.json` validation, the remaining G4 items. Sutharshan's package format is
  still only a proposal.
- **M11 Phase 0 pack (gate G8).** Needs real division data and people, not just code.

## 5. Things that bite

- On Windows, hidden password prompts read from the console, so piping a password hangs. Tests
  use Typer's `CliRunner`, which simulates input.
- On Windows a venv's `python.exe` is a launcher with a child interpreter, and Windows frees a dead
  process's file locks asynchronously. `ProjectLock` therefore waits up to 5 s (D-033). That fix
  is on the PR #3 branch only.
- `git` warns about LF→CRLF line endings on Windows. That is harmless.
- GitHub Actions warns that Node 20 is deprecated (from `actions/checkout@v4` and `setup-uv@v6`).
  It is cosmetic for now.

## 6. How I worked (please keep this)

- Test first. After each milestone I also broke the code deliberately to check that the tests
  catch it. M1's fault-path tests were written after the code, and were checked this way.
- Every interpretation of, or deviation from, `CONTEXT.md` goes in `docs/DECISIONS.md`, marked
  **FLAG** if it touches a [DECIDED] item.
- [UNKNOWN] values are config with no silent default. Nothing is ever auto-deleted. Originals and
  human decisions are immutable.
- Section 12 claims discipline applies to code, README and UI copy alike.
- CLI output is plain ASCII. Exit codes are 0 for OK, 2 for partial or per-file errors, and 1 for
  failure.
- Ask Navin at most one question at a time, and only when blocked.

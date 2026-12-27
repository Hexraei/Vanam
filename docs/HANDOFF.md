# Vanam: handoff to Instinct (28 Nov 2026, refreshed 29 Nov 2026)

Original handoff covered M0 to M3. This refresh (29 Nov 2026, commit on `ui-ux-design`) records
the state of M4 to M11 as read from the source, tests and RUNBOOK. **Demo readiness and field
readiness are different things; see section 4.** Nothing here claims accuracy or reliability.

## 1. Where the code is

- Repo: `github.com/Hexraei/vanam`. `main` is frozen at `1ceb77e` (merge of PR #3, M3).
  M4 onward lives on feature branches and is **not merged**:
  - `m4-video-events` (model scaffold, preflight, pinned preprocessing).
  - `ui-ux-design` (contains m4-video-events plus the review app, import jobs/browser upload,
    stock models, privacy roles, export, learning loop, demo pack, demo docs).
  Whether and how to merge to `main` is the owner's decision; no PR is open.
- Layout: code is at the repo root (`src/vanam`, `tests`, `docs`), not in a nested `vanam/`
  folder. Your file is `docs/CONTEXT.md`. Every deviation from it is recorded in
  `docs/DECISIONS.md` (D-001 to D-055). Gate checklists and operator commands are in
  `docs/RUNBOOK.md`.
- Stack: as in your section 5.
  - Python 3.11 with `uv` and a lockfile; `typer`, `Pillow`, `tzdata`. Windows needs `tzdata` for
    `Asia/Kolkata`.
  - SQLite in WAL mode with plain SQL migrations.
  - pytest, ruff, mypy. CI runs on Windows and Ubuntu, and installs ffmpeg on Ubuntu.
- Status: CI (Windows + Ubuntu) is green on `ui-ux-design`; stock-weight contract tests skip
  without weights and were run separately (see RUNBOOK "Verified build checks").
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
| M4 Video frame extraction + event grouping + fuse_v1 | Done | G3 tests pass; real MP4 (CARD_F) ran through ffmpeg in the demo |
| M5 Review app v0 | Done | G6 partial at the time, superseded by M8 row |
| M6 Triage, archive, audit | Done | G5 tests pass (calibration-gated archive, restore, audit sample); no G5 section in RUNBOOK yet |
| M7 Stock models | Done | G4 stock part: contract suite on MDv6-apa-rtdetr-e + SpeciesNet 4.0.3b passes with weights present (RUNBOOK); skips otherwise |
| M8 Privacy, roles, Tamil/English | Code done, gate PARTLY OPEN | Server-side restricted hiding, roles, lockout, CSRF, offline bundle, a11y checks done. Tamil is English placeholders (D-044): native review NOT done. Ranger usability session NOT run. No explicit network-disabled test found. |
| M9 Export | Done | G7: report (gap-rule + "detection events, not animals" footer), Camtrap DP 1.0.2 validated with frictionless against vendored schemas, mock runs refused, restricted media excluded. Tests pass. |
| M10 Calibrate + feedback loop | Code done, gate PARTLY OPEN | G7A automated coverage in RUNBOOK; package loader + manifest validation done. Open: detector box recall and probability calibration diagnostics on local held-out data. |
| M11 Phase 0 pack | Procedures written (`docs/PHASE0.md`, `docs/usability/`) | G8 NOT PASSED: needs authorised real data and people. Not a code item. |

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
- 011 (Dec 2026, branch `perf/burst-reuse-gate`) adds append-only `frame_reuse` and
  `detection_copy` for the optional burst reuse gate (D-056, off by default).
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

## 4. What is left

**Demo readiness (done).** A hosted demo ran the real stock models on a licensed demo pack
(`demo-data/`, `docs/DEMO.md`). It proves the workflow only: upload, automatic processing,
grouping, review, restricted-role view, edge-case handling. It is not an accuracy result.

**Field readiness (NOT done).** Gates that code and CI cannot pass:
- **G8 Phase 0:** real-data calibration, miss rate measured on a labelled sample with a
  confidence interval, audit procedure run, hardware benchmark recorded, usability check with
  real rangers. Needs authorised department data and people.
- **G6 remainder:** usability session (pack ready in `docs/usability/`, not run); native
  Tamil review (TA values are English placeholders; the UI must not be called bilingual yet);
  explicit network-disabled run not found in the test suite.
- **G7A remainder:** detector frame/box recall and probability calibration on local held-out
  data.
- **Models:** stock adapters stay the default. A fine-tuned detector reported by a peer scored
  AP 0.735 vs stock 0.740 on one frozen 2000-image set and does not replace stock; that result
  is reported by the peer and was not reproduced here. No India-specific accuracy exists.
  The stock classifier applies SpeciesNet's geofence and roll-up for `country`/`admin1` (D-180), and by default
  classifies the whole frame (`classify_input = "frame"`); older projects keep `crop` until the setting is added.
- **Licences:** D-043 corrected 29 Nov: yolov5 is GPL-3.0, ultralytics AGPL-3.0 (not imported
  by Vanam); MDV6 weights are CC BY 4.0 on Zenodo. Obligations depend on modification and combination and are
  not resolved here. Do not ship bundles or installers of the stock extra; keep source notices. Not
  legal clearance.
- **Thresholds:** `classify_min_conf`, `protection_conf`, `suggest_min_score` and event gap are
  development placeholders (`placeholder_thresholds_accepted`).

**Known product gaps (documented, not fixed):** no in-app project, camera or user creation
(CLI only); truncated JPEGs can be analysed without a flag; byte-identical files still create
extra captures; person-detector false positives restrict empty events from officers; classify
errors inside a finished run are not retried (D-027); no packaging/installer (out of scope).

**Runtime verification, 29 Nov 2026 (this machine):** export, privacy/auth/hardening, i18n,
second review (42 tests); calibration, candidate loop, datasets, splits, model control, archive,
benchmark (53 tests); stock contract suite with real weights (26 tests); Playwright smoke (3)
and review (6) specs, including the no-external-URL check and axe at 1366x768. All passed.

**Proposed merge route (needs Navin's approval; nothing merged):** one PR `ui-ux-design` to
`main`. `main` (1ceb77e) is an ancestor of the branch and `m4-video-events` is already inside
it, so it merges as a fast-forward-able 77-commit history (251 files). Merge-commit rather than
squash keeps the per-gate history. CI is green on the branch.

**Owner decisions pending:** approve the merge; Tamil reviewer; who runs G8 data collection and
the ranger session; accept or replace the placeholder thresholds.

## 5. Things that bite

- On Windows, hidden password prompts read from the console, so piping a password hangs. Tests
  use Typer's `CliRunner`, which simulates input.
- On Windows a venv's `python.exe` is a launcher with a child interpreter, and Windows frees a dead
  process's file locks asynchronously. `ProjectLock` therefore waits up to 5 s (D-033). That fix
  shipped with PR #3.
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

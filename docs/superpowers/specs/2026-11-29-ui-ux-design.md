# Vanam UI/UX design: whole-workflow app (React + JSON API, light theme)

## Context
Vanam is an offline camera-trap pipeline for Tamil Nadu forest staff (rangers, protection staff, range officers), used on department laptops with little or no network. On `m4-video-events` the only browser UI is a 663-line server-rendered page set (`src/vanam/web/app.py`): login, queue, review screen and second review. It is wordy: instructions in paragraphs, a score caveat printed next to every suggestion, and raw `box #123` IDs. Labels are typed as comma-separated text. Everything else (about 40 CLI commands) has no UI.

Navin asked for the best possible UI/UX for the target users: every element must earn its place, no unnecessary text, light theme, informed by niche and broader references.

**Decided by Navin:**
- **Scope:** whole workflow. A range officer does the full cycle in the browser. The CLI stays for technical use.
- **Build:** React (Vite + TypeScript) frontend plus a FastAPI JSON API. This matches CONTEXT §5. Record it as a new D-entry, noting that Instinct's server-rendered pages were an unrecorded deviation.
- **Grouping:** each import groups only its own new captures. Reviewed events are never touched.
- **Review decision:** follows the spec. Nothing is pre-ticked; scores are shown as muted hints; Reject asks "What is it?" inline.
- **Restricted imagery:** protection staff and admin only (D-044 stands). Range officers see counts, never the images.

## References and what we take from each
| Reference | Lesson used |
|---|---|
| Timelapse (+ AddaxAI) | Keyboard shortcuts and quick-paste labels matter more than the AI. Label entry is one keystroke. |
| Photo Mechanic / ShotSelect / Photo Cull Pro | One key per decision; no dialogs inside the decide→next loop; the next image appears instantly (preloaded). |
| Camelot | Keyboard-driven library; per-camera context. |
| Wildlife Insights / TrapTagger | AI suggestions as ranked choices for a human to confirm. Avoid their cloud-first, form-heavy uploads. |
| Gmail / Superhuman / Linear | Triage inbox: "38 left", auto-advance, an Undo toast instead of confirmation dialogs, a command palette for power users. |
| Google Photos / Lightroom | Image-first layout: neutral surround, filmstrip, scroll-to-zoom. |
| Apple Photos import | Card detected → "Import"; progress you can leave; plain-language problems at the end. |

Sources: [WildLabs on Timelapse](https://wildlabs.net/node/13495), [Timelapse image recognition](https://timelapse.ucalgary.ca/imagerecognition/), [ShotSelect keyboard guide](https://shotselect.pages.dev/guides/keyboard-shortcuts), [Photo Mechanic shortcuts](https://home.camerabits.com/speed-up-your-workflow-with-photo-mechanics-new-custom-keyboard-shortcuts-mac-only/), [MegaDetector camera-trap software list](https://microsoft.github.io/MegaDetector/camera-trap-software/), [Greenberg et al. 2019](https://grouplab.cpsc.ucalgary.ca/grouplab/uploads/Publications/Publications/2019-DesignPatterns.EcologyAndEvolution.pdf).

## Users and the one job each comes to do
| Role | Comes to | Lands on |
|---|---|---|
| Ranger | label animals in a card's events, fast | **Review** (straight into the next event) |
| Protection staff | see person/vehicle events first (spec §2.2), then the rest | **Review**, protection events first |
| Range officer | bring a card in, get it ready, supervise review, produce reports, approve archive and models | **Home** ("Needs you") |
| Admin | people, storage, settings | **Home** |

## Design principles
1. **One primary action per screen**, in green; everything else is secondary or hidden until needed.
2. **No paragraphs of instructions.** Use labels, icons, and an empty state that says what to do next. Required caveats are fixed short strings, shown where the spec requires them:
   - the mock strip on every page while any mock run exists (CONTEXT §7.1, "everywhere");
   - "Counts are detection events…" in reports;
   - "archived set only" on audit results;
   - partial coverage as a chip.
3. **Undo beats confirm.** Review saves at once, with an "Undo" toast. A password is asked only where the code or spec requires it:
   - confirming a clock offset (any user, plus a reason; `offsets.py:152`);
   - acknowledging a partial batch;
   - enabling archive;
   - approving a licence and activating a model.
4. **Keyboard first, mouse and touch complete.** Single-key actions; targets ≥ 44 px; works at 1366×768.
5. **Never block on long work.** Import and prepare run as background jobs with live progress.
6. **Honest by construction.** Scores are labelled "model score", never a probability; mock and partial state are never hidden; no accuracy claims (CONTEXT §12).
7. **Bilingual-ready.** Language is a per-user setting. D-044 stands: Tamil UI text and Tamil species names appear only once a native speaker has reviewed them. Until then the Tamil option renders English and says so in the language menu. The layout is built and tested with long Tamil strings (Noto Sans Tamil bundled).

## Information architecture (role-filtered left rail, icon + label)
- **Home** (range officer, admin): "Needs you", actionable items only:
  - partial batches to acknowledge;
  - cards with no verified second copy;
  - `verify` problems found at server start (§11.2);
  - a camera clock that looks off (`suggest_offsets`);
  - failed jobs and analysis errors (retry);
  - a "Draw second-review sample" action and its progress;
  - running jobs, one line each.

  No vanity charts.
- **Review** (all roles): the queue (filters: priority, camera, date; a **Skipped** tab so skipped events can be found again) and the review screen.
- **Cards** (range officer): import, past imports, problems, set a missing camera, second copy / backup, analysis runs with "Retry errors".
- **Cameras** (range officer): add or list cameras; clock offsets: suggestions → preview → confirm, replace, history.
- **Reports** (range officer): range report preview and download; Camtrap DP with its missing-fields checklist. Disabled with a one-line reason when the run is mock.
- **Archive** (range officer):
  - status (off until calibrated) → **Calibrate** (labels come from a calibration sample reviewed in the normal review screen in calibration mode) → enable (password);
  - audit sample → audit review (review screen in audit mode) → audit report;
  - restore.
- **Models** (range officer, admin): active model; candidates as a stepper: Register package → Licence approval → Predict → Compare → Activate. Rollback is one action.
- **Data** (range officer): per-batch training consent, splits assignment, dataset export, invalidations list.
- **People** (admin): add user, role, reset password, unlock.

Header: project name, "38 left", language menu, user menu. The mock strip sits above everything and can't be dismissed.

## Review screen (where most time is spent)
```
┌ Vanam ─ Review ── 38 left ────────────────────── EN ▾ ── Ravi ▾ ┐
│ ┌────────────────────────────────────────┐ ┌──────────────────┐ │
│ │                                        │ │ CAM-07 · 14 Nov  │ │
│ │            FOCUS IMAGE                 │ │ 05:42 · 3 photos │ │
│ │  neutral grey surround · B = boxes     │ │                  │ │
│ │  wheel = zoom                          │ │ 1 ☐ Spotted deer │ │
│ │                                        │ │     Axis axis .82│ │
│ │                                        │ │ 2 ☐ Wild boar    │ │
│ └────────────────────────────────────────┘ │     Sus scrofa.41│ │
│ [▣][▣][▣]  filmstrip ←/→                   │ + Add species  / │ │
│                                            └──────────────────┘ │
│ [✓ Confirm ⏎]  [✗ Wrong R]  [∅ Empty E]  [→ Skip S]  [↶ Undo U] │
└─────────────────────────────────────────────────────────────────┘
```
- **Suggestions** are ranked rows with the common name and scientific name, plus a small muted score (hover: "model score, not a probability"). Nothing is pre-ticked. Keys 1–9 tick or untick.
- **Confirm (Enter)** saves the ticked labels. Suggestions only → `accept`; added or changed labels → `correct`. With nothing ticked, Enter opens the picker instead of failing (`review.py:107`).
- **Wrong (R)** on the focused suggestion marks it rejected and opens the inline **"What is it?"** picker:
  - choosing a species → `correct` with that label, plus the rejection;
  - **Can't tell** → `reject` only (relabel queue).

  Only suggestions the ranger actively marks Wrong become `event_rejection` rows. Unticked ones mean nothing (spec §7A.3). `record_review` already takes labels and rejected IDs in one action (`review.py:129-142`).
- **Species picker (/)**, inline, no modal:
  - type-ahead over English, scientific and (once reviewed) Tamil names;
  - project-local and recent species first, then the full list;
  - optional count stepper;
  - "this box": click a box on the image. Allowed only for a single-label correct (`review.py:117`).

  The picker saves the same label string the suggestions use, so second-review agreement (exact string match, `second_review.py:34`) works.
- **Auto-advance** to the next event, preloaded, in `PRIORITY_ORDER` (`app.py:516`). The toast says "Saved · Undo (U)", and Undo returns to that event.
- **Chips** appear only when true: Time unknown, Clock fallback, Partly analysed, Calibration/Audit/Second review mode.
- **Restricted events** never reach roles without permission. The queue and every image or thumbnail route filter them server-side. Protection staff and admin get them at the top.
- **Second review** is blind: the first reviewer's label and the suggestions are hidden; it uses the same picker.

## Import a card (range officer)
1. Removable drive with `DCIM` detected → "Card found: E:\ · 1,204 files". Otherwise use "Choose folder" (a server-side folder browser, on the same machine).
2. One form:
   - camera: pre-filled from that card's last import; "Add camera" inline;
   - optional label;
   - "Also copy to backup disk": pre-filled if one was used before.
3. **Import and prepare**: one job, shown as steps with counts. It is resumable, and the officer can leave.
   - Steps: ingest → timestamps → frames → analyse → group this card's captures.
   - If another process holds `.ingest.lock` / `.analyze.lock`, it shows "Waiting for another import/analysis to finish" instead of failing.
4. Plain-language summary:
   - "1,198 copied and checked · 6 unreadable", with an expandable problem list;
   - **Acknowledge** (password) if the batch is partial;
   - a clock-offset card with before/after preview if a camera clock looks off;
   - **Start reviewing**.

## Visual system (light theme)
- **Colour:**
  - background `#F7F7F4`; surfaces `#FFFFFF`; text `#1B1F1A`; muted `#5E655C`; hairlines `#E3E5DF`;
  - accent forest green `#1F6B3A` (primary actions, focus);
  - protection `#B3261E`; attention `#8A5A00` on `#FFF4DB`;
  - image surround neutral `#E6E6E3`, since many frames are monochrome IR.
- **Rules:** AA contrast; colour never the only signal.
- **Type:** system UI stack plus bundled Noto Sans Tamil (OFL); 16 px base; Tamil line-height 1.6; tabular figures.
- **Components:** Tailwind CSS, Radix UI primitives (combobox, dialog, menu, toast) and Lucide icons (ISC). All bundled; no network fonts or CDNs.
- **Motion:** at most 120 ms; none on decide→next.

## Architecture and backend changes
- **Frontend:** `frontend/` (Vite, React, TypeScript, React Router, TanStack Query). `npm run build` outputs to `src/vanam/web/static/`; FastAPI serves it with an SPA fallback. Users need no Node.
- **API:** `src/vanam/web/api/` with JSON routes under `/api`. They reuse the domain modules:
  - `vanam.review` (`queue_events`, `record_review`, `undo_last`), `vanam.second_review`;
  - `vanam.ingest.run.ingest`, `vanam.timestamps`, `vanam.video.frames`, `vanam.analyze`, `vanam.events.grouping`;
  - `vanam.offsets`, `vanam.batches`, `vanam.cameras`, `vanam.backup`, `vanam.verify`;
  - `vanam.export.report` / `camtrap_dp`;
  - `vanam.archive.policy` / `audit_sample`, `vanam.calibration`;
  - `vanam.model_control`, `vanam.predictions`;
  - `vanam.datasets`, `vanam.splits`, `vanam.users`.
- **Security:**
  - keep the HMAC session cookie (`WebApp.make_session` / `read_session`) and the Origin check; CSRF moves to an `X-CSRF-Token` header from `/api/session`;
  - all image routes, thumbnails included, keep the server-side role and restricted checks (`review.RESTRICTED_VIEW_ROLES`).
- **Required backend changes:**
  1. **Per-batch grouping.** A new mode in `vanam.events.grouping` builds events from one batch's ungrouped captures and adds them to the active run, without retiring it (today `grouping.py:93-99` always retires it). Global regroup stays a CLI-only, explicit action.
  2. **Jobs.**
     - A migration rebuilds `job` so `kind` allows `prepare` (plus `timestamps` and `analyze`). The CHECK at `001_baseline.sql:75` doesn't allow them.
     - A worker thread in `serve` drains the queue and writes `progress_json`; the UI polls every 1 s.
     - On start, an interrupted `prepare` job is resumed instead of marked failed (`ingest/resume.py:35` behaviour is kept for plain ingest jobs).
     - `LockedError` is surfaced as "waiting".
  3. **`record_review`** gains an optional count (written to `event_observation.count_note`).
  4. **Species table** seeded from `src/vanam/data/species_names.csv` by migration. It is empty today.
  5. **Second-review sample** persisted (a new table: event, assigned reviewer, drawn by, at), so Home and the queue can show what's awaiting a second review.
  6. **Archive enable** keeps writing `archive.enabled` (`archive/policy.py:241`), via an API action that also writes an audit row.
  7. **Thumbnails** generated once into `frames/thumbs/` (derived, never originals) and served through the same restricted check.
  8. **Queue API** filters restricted events by role, and exposes skipped events for the Skipped tab.

## Phases
1. **Foundation:**
   - frontend scaffold, design tokens, app shell, left rail;
   - login, session and CSRF, i18n plumbing, mock strip;
   - D-entry; Node build in CI.
2. **Review loop:**
   - queue and review screen, picker, decision keys, Undo toast, preloading;
   - thumbnails, restricted filtering, Skipped tab, count;
   - species seed; blind second review.
   - Retire the server-rendered pages once at parity.
3. **Cards and Home:** per-batch grouping, the `prepare` job and worker, card detection, progress, summary, acknowledge, offsets, verify at start, retry errors.
4. **Reports and export.**
5. **Archive (calibrate, audit), Models stepper, Data, People, Cameras.**
6. **Validation (not code):** native review of the Tamil strings and species names; a usability session with 2–3 rangers and one range officer (gate G6), measuring time per event and errors.

## Anti-goals
- Charts nobody acts on.
- Copy implying accuracy, or "AI found N animals".
- Confirmation dialogs on review decisions.
- Pre-ticked suggestions.
- Hiding mock or partial state.
- Restricted imagery reaching roles without permission.
- Network fonts or CDNs.

## Calls I made (please check)
- Rangers land in Review; officers land on Home.
- Protection staff see all events, protection first (no protection-only view).
- A single "Import and prepare" job; global regroup stays CLI-only.
- Calibration and audit labelling reuse the review screen in a mode, not separate screens.
- Until Tamil is reviewed, choosing Tamil shows English with a note in the language menu.

## Verification
- **API:** pytest with TestClient for every `/api` route, covering:
  - role and restricted checks on frames and thumbnails;
  - CSRF rejection;
  - mock export refusal;
  - per-batch grouping leaving reviewed events untouched;
  - `prepare` job resume after a killed worker;
  - only actively rejected suggestions written as `event_rejection`.

  Existing `test_webapp.py` cases are ported.
- **Frontend:** Vitest (picker search, decision-to-action mapping, key map).
- **End to end:** Playwright at 1366×768:
  - keyboard-only review of 5 events, with undo;
  - Wrong → "What is it?" → Can't tell;
  - import fixture card → progress → review;
  - a ranger never receives restricted events or thumbnails;
  - report download.

  Plus axe accessibility checks.
- **CI:** add Node and the frontend build; ruff, mypy and pytest unchanged.
- **Manual:** `uv run vanam serve` on Navin's Windows laptop with a demo project; every role walks its main flow.

## After approval
1. Write this design to `docs/superpowers/specs/2026-11-29-ui-ux-design.md` on a new branch off `m4-video-events`.
2. Then produce the step-by-step implementation plan (superpowers:writing-plans).
3. No product code before that.

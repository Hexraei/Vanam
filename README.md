<div align="center">

# Vanam

**An offline review desk for forest camera-trap photos and videos: put in an SD card, get a review-ready worklist.**

[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/UI-React-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/lang-TypeScript-3178C6?logo=typescript&logoColor=white)
![Offline first](https://img.shields.io/badge/offline-first-2E7D32)
![Status: early / proposal](https://img.shields.io/badge/status-early%20%2F%20proposal-orange)

![Vanam: offline review desk for forest camera-trap photos](docs/images/hero.png)

![Vanam home screen](docs/images/02-home.png)

</div>

> **Status: early code and a proposal.** Vanam is not field-tested. This README makes no claim
> about recognition quality, speed, time saved or adoption by any forest department. See
> [Honest limits](#honest-limits).

## Contents

[Screenshots](#screenshots) · [What it does](#what-it-does) · [Who it is for](#who-it-is-for) ·
[Quick start](#quick-start) · [Configuration](#configuration) · [Roles](#roles) ·
[Security and privacy](#security-and-privacy-model) · [Project layout](#project-layout) ·
[Development](#development-and-testing) · [Documentation](#documentation) ·
[Honest limits](#honest-limits) · [Licensing](#licensing) · [Contributing](#contributing-and-security-reports)

**Live demo (mock data, no server):** https://vanam-demo.vercel.app - sign in with the demo logins shown on the page. The pictures are real; the model suggestions, counts and decisions are fake mock data, and nothing is stored on a server.

The hosted demo shows real, licensed wildlife photos from `demo-data/` (resized JPEG copies, 57 pictures). The model suggestions, counts and decisions are mock data. Authors, licences and source links for every picture are listed on the demo's **Photo credits** page (https://vanam-demo.vercel.app/credits) and in `demo-data/MANIFEST.csv` and `demo-data/ATTRIBUTION.md`. Rebuild the pictures with `cd web && uv run --python 3.11 --with pillow python scripts/gen_demo_images.py`.

## Screenshots

The screenshots show a demo project with **real, licensed wildlife photos** (credits in
`demo-data/ATTRIBUTION.md`) and **mock models**, so the species labels in them are placeholders and
sometimes wrong. They do not show what the real models suggest.

| | |
|---|---|
| ![Sign in](docs/images/01-login.png)<br>**Sign in.** Local accounts only. | ![Home](docs/images/02-home.png)<br>**Home.** Detection events per day and week. |
| ![Import](docs/images/03-import.png)<br>**Import SD card.** Pick a card, name the camera, start. | ![Review queue](docs/images/04-review-grid.png)<br>**Review queue.** Protection events first, bulk groups below. |
| ![Review event](docs/images/05-review-event.png)<br>**Review an event.** Accept, change, mark empty or set aside, with Undo. | ![Visits](docs/images/06-visits.png)<br>**Visits.** Files of one camera taken close together. |
| ![Archive](docs/images/07-archive.png)<br>**Archive.** Manual archive, restore and random audit. | ![Reports](docs/images/08-reports.png)<br>**Reports.** Refuses to report on mock-model output. |
| ![Model checks](docs/images/09-model-checks.png)<br>**Model checks.** Which models ran, and the candidate and rollback flow. | |

## What it does

- **Ingest from an SD card.** Copies a card (or any folder) into the project with SHA-256
  checksums. Every file seen is logged, including unreadable ones. Duplicate content is not stored
  twice, so re-importing a card adds nothing. An interrupted import resumes, and a partial import
  is flagged loudly and never merged silently. The card is never modified.
- **Review queue.** Detection events that need a human look, with people and vehicle events first.
  Work by keyboard: Accept, Change species, Nothing there, Set aside, and Undo. Similar events are
  grouped for bulk review. An optional, off-by-default empty-frame rule (D-220) moves events the
  model says are empty to a separate "Model says empty" list, where they stay open to a ranger.
  Each row shows a small "Confident suggestion" or "Needs a careful look" chip, and the queue can
  sort careful ones first. Nothing is hidden or accepted for you. An optional local species list
  (off by default) offers Indian species when the model only answers "deer family" or "cat family".
- **Visits.** Photos and video stills of one camera taken close together are grouped into one
  detection event. The time gap is a project setting.
- **Archive.** Move events you have judged uninteresting out of the way, restore them at any
  time, and audit a random sample of what was archived. Archiving only changes a database state;
  files are never moved or deleted. Automatic archiving is off by default.
- **Reports.** A range report preview, CSV/HTML output and Camtrap DP 1.0.2 tables. Reports refuse
  to run on mock-model output and list missing fields.
- **Model checks.** Shows which detector and classifier produced the suggestions, whether they are
  real, cached sample results or mock, and supports candidate models with manual activation and rollback.
- **Roles.** Four local roles control who may see what, including restricted imagery.
- **Verification and second copies.** `vanam verify` re-hashes originals and reports problems
  without repairing anything. Second copies are written to another disk and hash-checked.

## Who it is for

Forest rangers and range officers who collect camera-trap cards in the field and have to turn
thousands of captures into reviewed records, often on a laptop with no network.

## Quick start

Prerequisites: [uv](https://docs.astral.sh/uv/) (it installs Python 3.11 for you), and Node 24 to
build the web app once. Vanam needs the network only for the install and for the one-time model
download; after that it runs offline.

```bash
# 1. Install and build
uv sync --python 3.11 --extra stock
npm --prefix web ci
npm --prefix web run build

# 2. Download the real models once (about 1.7 GB, sha256-checked, resumable)
uv run --python 3.11 vanam models fetch
uv run --python 3.11 vanam models status

# 3. Create a project and a first user (the password is prompted)
uv run --python 3.11 vanam init D:\vanam-project --name "My Range"
uv run --python 3.11 vanam -p D:\vanam-project user add officer --role range_officer

# 4. Optional: the demo photos with cached results of the real models (no model run)
uv run --python 3.11 vanam -p D:\vanam-project sample-data load --accept-placeholders

# 5. Edit vanam.toml if needed (see Configuration), then start the app
uv run --python 3.11 vanam -p D:\vanam-project serve
```

Open <http://127.0.0.1:8090> and sign in. `vanam serve` listens on `127.0.0.1` only. Use
`--port` to change the port.

**The real models are the default.** A new project uses MegaDetector MDV6-apa-rtdetr-e and
SpeciesNet 4.0.3b. If their weights are missing, `vanam serve` and `vanam analyze` stop with exit
code 1 and name the file and the command that fixes it; Vanam never falls back to fake models.
The weights live in a per-user folder (`%LOCALAPPDATA%\vanam\weights` on Windows,
`~/.local/share/vanam/weights` elsewhere, or `VANAM_WEIGHTS_DIR`), not in the project or the repo.
The models are published, unmodified, and not validated on your cameras.

**Mock models are opt-in:** `vanam init PATH --name NAME --mock` (for tests and trials). Their
output is fake, the app shows a MOCK banner, and Reports refuse it.

**Sample data is separate and optional.** `vanam sample-data load` imports demo cards A-C and
loads *cached* results the stock models gave on those photos (`demo-data/cache/`), so the sample
project opens at once. The app labels them as cached sample results. Card D is left for you to
import live.

Run `uv run --python 3.11 vanam --help` for the full command list (`analyze`, `group`, `backup`,
`batches`, `offset`, `archive`, `export` and more). Details: [docs/RUNBOOK.md](docs/RUNBOOK.md);
a one-run report is in `docs/STOCK_MODEL_RUN.md`.

## Configuration

Settings live in `<project>/vanam.toml`. Values that must be agreed with the division have no
silent default: Vanam refuses to start the step that needs them.

| Key | Section | Purpose |
|---|---|---|
| `session_idle_minutes` | `[app]` | Sign users out after this many minutes without activity. Required by `vanam serve`. |
| `session_max_hours` | `[app]` | Sign users out this many hours after sign-in, even if in use. Required by `vanam serve`. |
| `import_roots` | `[app]` | Absolute folders the web app may import cards from, for example a card-reader drive. Empty or absent turns web import off. |
| `backup_roots` | `[app]` | Absolute folders on another disk where the web app may write a second copy. Empty or absent turns it off. |
| `event_gap_seconds` | `[events]` | Time gap that separates detection events. Required before grouping. |
| `placeholder_thresholds_accepted` | `[acceptance]` | Must be set to `true` to use the development placeholder thresholds. |
| `detector`, `classifier` | `[model]` | `stock` (default), `package:<path>` or `mock` (fake, opt-in). |
| `enabled` | `[archive]` | Auto-archive switch (default `false`; also needs a calibration file). |

Example `[app]` block (the numbers are placeholders, not validated values):

```toml
[app]
session_idle_minutes = 30
session_max_hours = 12
import_roots = ["E:\\", "D:\\CameraCards"]
backup_roots = ["F:\\VanamBackup"]
```

All thresholds shipped in the template are **development placeholders**. Real values need
calibration on the division's own footage.

## Roles

| Role | Typical use | What it sees and does |
|---|---|---|
| `ranger` | Field staff | Wildlife events only. People and vehicle events and their photos are hidden. |
| `range_officer` | Range-level reviewer | All events; reviews, imports cards, makes second copies, generates reports. |
| `protection` | Protection staff | All events, including restricted people and vehicle imagery. |
| `admin` | Administrator | Everything, plus user and settings management. |

The exact permission policy is provisional and is still to be agreed with the department.

## Security and privacy model

- **Loopback only.** The app binds to `127.0.0.1`. That is not an access-control boundary on its
  own, so every endpoint that serves an image, frame, video or export also checks the caller's role
  on the server. Originals are only served through authenticated routes.
- **Local accounts.** Passwords are stored as salted scrypt hashes. Repeated failures lock an
  account, and a locked account answers like a wrong password. Sessions end after the idle and
  maximum times you set.
- **Nothing is auto-deleted.** Archive, set-aside and "nothing there" are states in the database.
  Files stay where they are.
- **Originals and decisions are append-only.** Originals are stored read-only under
  content-derived names. Review decisions, undo and restore are logged as new records and never
  overwrite history.
- **Rangers never see people photos.** Captures with a person or vehicle detection are flagged
  restricted and hidden from roles without permission, including direct image URLs. No face
  detection or recognition is built.
- **Limits of this model.** Anyone with operating-system access to the project folder can read its
  files directly. Disk encryption and OS permissions are the department's responsibility.

## Project layout

```
src/vanam/        Python package: CLI, ingest, events, archive, review, export, FastAPI app
src/vanam/web/    Serves the built web bundle (generated, not committed)
web/              React + TypeScript web app (Vite), unit tests and Playwright e2e tests
web/e2e-tools/    Scripts that capture the README screenshots and the demo video
tests/            pytest suites: unit, integration, contract, and synthetic fixtures
docs/             Decisions, runbook, demo notes, build context, images
demo-data/        Attribution and manifest for demo imagery
models/           Model manifest JSON schema
scripts/          Helper scripts (synthetic cards, bundle checks, benchmarks)
```

## Development and testing

```bash
# Python: tests, lint, types
uv run --python 3.11 pytest
uv run --python 3.11 ruff check .
uv run --python 3.11 mypy src

# Web app (from web/)
npm ci
npm run typecheck
npm run lint
npm test            # vitest, including the user-facing copy lint
npm run build
npm run e2e         # Playwright; needs `npm run build` first and installs nothing online
```

The **copy lint** (`web/src/i18n/copy-lint.ts`, run by `npm test`) scans user-facing strings
and rejects words that overclaim (for example about recognition quality, savings or safety). Keep new UI copy
plain and factual. For a live check of the screens, `web/e2e-tools/shots.mjs` captures the
screenshots in this README against a running demo project.

## Documentation

- [docs/DECISIONS.md](docs/DECISIONS.md): design decisions and their reasons.
- [docs/RUNBOOK.md](docs/RUNBOOK.md): operations, gates, stock models, checklists.
- [docs/DEMO.md](docs/DEMO.md): running a local demo on Windows.
- [docs/CONTEXT.md](docs/CONTEXT.md): full build context and data model.
- [docs/PHASE0.md](docs/PHASE0.md): plan for a real-data trial.
- [docs/MEASURE.md](docs/MEASURE.md): how timings are measured.

## Honest limits

- **Early.** This is proposal-stage code. Operating thresholds and permission rules are
  placeholders that need local decisions.
- **No performance claims.** This repository makes no claim about recognition accuracy, speed,
  time saved or adoption.
- **Counts are detection events**, meaning photos grouped by time. They are not head-counts of
  individuals and not population estimates.
- **Real models by default; mock is opt-in; not validated on your cameras.** New projects use the
  published MegaDetector and SpeciesNet models, which `vanam models fetch` downloads once. Without
  the weights the app refuses to analyse; it never silently runs fake models. Nobody has measured
  how they do on your cameras or species.
- **Measured only on a public proxy set.** `vanam eval` scored the real models on 2,024 public
  images, mostly daytime field photos plus camera-trap frames from other countries, and none from
  your cameras. The write-up, with per-species results, failures and the bad rows removed, is in
  [docs/MODEL_EVAL.md](docs/MODEL_EVAL.md). It is observation, not a measure of accuracy for you.
- **Not tested on a real SD card.** Imports so far use folders and a synthetic card.
- **Tamil is out of scope** for now. The interface is English only.
- **Not built yet:** the Detection history, Camera traps and Field guide screens (they appear in the
  sidebar), a dedicated second-review screen, and Invite.

## Licensing

Vanam's own code is released under the **Apache License 2.0** (see [LICENSE](LICENSE)). Third-party
credits are in [NOTICE](NOTICE).

The optional **stock-model extra** (`uv sync --extra stock`) pulls in dependencies that include
AGPL and GPL packages, and the model weights have their own licences. Both are outside the base
install. **A licence review is needed before distributing any installer or bundle** that includes
them. This README draws no legal conclusion. Details are in D-040 and D-043 in
[docs/DECISIONS.md](docs/DECISIONS.md). One optional dataset component (IND-ADS-v1, CC BY-NC 4.0)
is non-commercial and for evaluation only, so do not describe the whole stack as open source
without that caveat.

## Contributing and security reports

Issues and pull requests are welcome. Please run the Python and web test suites above first, keep
UI copy factual, and never commit real camera-trap data, passwords or personal details.

To report a security problem, do not open a public issue with exploit details. Contact the
maintainers privately through the repository's security contact or the maintainers' profile page.

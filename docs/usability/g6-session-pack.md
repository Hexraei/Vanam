# G6 usability session pack (review app)

> **Status: PREPARATION ONLY. The session has not taken place.** Nothing in this folder
> is ranger feedback. Result fields stay empty until a facilitator fills them in during a real
> session. Real-camera checks (section 7) stay **PENDING** until Navin supplies authorised data.

Gate G6 (`docs/RUNBOOK.md`) has two open items this session closes: *"Usability session with
rangers and a range officer (time per event, errors)"*, and, where a native speaker is
present, a first look at Tamil needs (the Tamil strings themselves still need native review,
D-044).

## 1. Who and what

| Item | Plan |
|---|---|
| Participants | 2–3 rangers (role `ranger`), 1 range officer (`range_officer`). One protection user (`protection`) only if restricted events are part of the data and the person is authorised to see them. |
| Facilitator | 1 person running the script; ideally a second person taking notes on the observation sheet. |
| Length | About 60 minutes per participant: 5 intro, 40 tasks, 15 debrief. |
| Place | The laptop the team will actually use, at 1366×768 or the laptop's real resolution, mouse plus keyboard available. |
| Data | Until authorised data arrives: the demo project from `scripts/e2e_server.py` (mock output, the mock strip is visible). With authorised data: a prepared project, see section 7. |
| Network | Disabled for the whole session (G6 requires offline use). |

**Privacy and consent.** Ask each participant before starting; record consent on the timing
sheet (`consent` column). Identify people only as P1, P2, … in every file. Record the screen
only if they agree, and never their face. Rangers get ranger accounts: they must not see
restricted (person/vehicle) imagery, and the facilitator does not show it to them.

## 2. Setup checklist (day before)

- [ ] `uv sync`, `npm --prefix frontend ci`, `npm --prefix frontend run build` done on the laptop.
- [ ] Session project ready (demo or authorised data), one account per participant
      (`vanam user add P1 ranger` etc.), passwords on paper for the facilitator only.
- [ ] `uv run vanam serve` starts; the browser opens the app with Wi-Fi off.
- [ ] Note the project's starting counts: pending events, likely-empty count, bursts (queue page).
- [ ] Printed: this script, the observation sheet (`g6-observation-sheet.md`), the timing sheet
      (`g6-timing-sheet.csv` one row per participant per task).
- [ ] Clock visible to the note-taker (timing is also taken from the database, section 5).
- [ ] Spare copy of the project folder, to reset between participants (copy, don't edit).

## 3. Facilitator script (read out)

> "Thank you for helping. We are testing the software, not you; if something is hard, that is
> what we need to find. Please say what you are thinking as you go. I will not help unless you
> are stuck for a couple of minutes, because we need to see where the software confuses
> people. Images marked 'mock' are test data, not real detections. You can stop at any time."

Rules for the facilitator: no hints about keys or buttons before a task; if asked, reply "what
would you try?"; after 2 minutes stuck, give the smallest hint and mark the task *assisted*.

## 4. Tasks

Give each task as the sentence in quotes. Do not name buttons or keys.

| # | Who | Task (said to participant) | Done when | Watch for |
|---|---|---|---|---|
| T1 | all | "Sign in with the name and password on this card." | Queue visible | Language of labels; error message if mistyped |
| T2 | rangers | "Start reviewing. Do the next 10 events as you normally would." | 10 decisions saved | Time per event; discovers keys or uses mouse; reads score as accuracy? |
| T3 | rangers | "This one is wrong. Fix it to the right animal." (facilitator picks an event with a wrong suggestion) | Saved as corrected with the right species | Finds Wrong; species search by common/scientific name; Tamil names wanted? |
| T4 | rangers | "If you cannot tell what the animal is, what do you do?" | Can't tell used, or Skip | Difference between Skip and Can't tell understood? |
| T5 | rangers | "You just saved the wrong answer. Take it back." | Undo used, event back | Notices the toast; time to find Undo |
| T6 | rangers | "Find the event you skipped earlier." | Opens it from Skipped | Finds the Skipped tab |
| T7 | rangers | "Clear the events where no animal was found." | Batch saved from the grid | **Checks each tile? Uses Enlarge (Z)? Pulls out any doubtful one?** (risk in D-054) |
| T8 | rangers | "There is a group of the same animal. Confirm them together." | Burst saved | Checks tiles before confirming |
| T9 | range officer | "See what is waiting for review on camera X only." | Camera filter set | — |
| T10 | range officer | "Check another reviewer's work on the sampled events." | One second review saved | Understands it is blind; no first label shown |
| T11 | range officer | "Bring in the photos from this card." (only once card import is in the build) | Import finished, summary read | Understands progress and the summary; what they do with problems |
| T12 | all | "Switch the language." | Menu opened | Expectation of Tamil; note what they would need |

## 5. What to measure

- **Time per event** (T2): taken from the database, not a stopwatch. Each decision is a
  `review_action` row with a timestamp; the gap between a participant's consecutive actions is
  the time per event. After the session:

  ```sql
  SELECT u.name, ra.id, ra.action, ra.at,
         (julianday(ra.at) - julianday(lag(ra.at) OVER (PARTITION BY ra.user_id ORDER BY ra.id)))
           * 86400 AS seconds_since_previous
  FROM review_action ra JOIN app_user u ON u.id = ra.user_id
  WHERE u.name IN ('P1','P2','P3') ORDER BY u.name, ra.id;
  ```

  Report the median and the slowest three per participant; ignore the first action of a task.
- **Errors**: decisions the participant later undid or changed (`supersedes_id` rows and
  later corrections), wrong species saved (facilitator knows the answer for chosen events),
  tasks not completed or assisted.
- **Grid triage safety (T7/T8)**: how many tiles were pulled out; whether any tile with an
  animal was marked empty (facilitator checks the saved batch afterwards against the images).
- **Discoverability**: for each key action, did they find it unaided (Y / after hint / no).

## 6. Debrief questions (ask, write answers word for word)

1. What was the slowest or most annoying part?
2. Was anything on the screen unclear or untrue-looking?
3. Did the score number mean anything to you? What did you think it meant?
4. When you cleared empty events in the grid, did you feel sure? What would make you surer?
5. What would you need in Tamil first?
6. Would you use this on a card from the field next week? What stops you?

## 7. Real-camera readiness checks: **ALL PENDING**

These cannot be done on the mock demo. Each needs authorised data from Navin (state who
authorised it and when in the `Source` column). Do not fill a result without real data.

| Check | Why it matters | Source (authorised by, date) | Result |
|---|---|---|---|
| Monochrome IR night images readable in tiles and full view | Grid triage risk (D-054) | PENDING | PENDING |
| Small/distant animals visible enough in a 320 px thumbnail | Grid triage risk (D-054) | PENDING | PENDING |
| EXIF times and camera clock drift on a real card | Event grouping, clock offsets | PENDING | PENDING |
| A card holding more than one camera's photos | Import and grouping | PENDING | PENDING |
| Video clips from the deployed camera model | Frame extraction | PENDING | PENDING |
| Real person/vehicle frames stay hidden from ranger accounts | Privacy (D-044 roles) | PENDING | PENDING |
| Card size and time to import + prepare on the field laptop | Background import job | PENDING | PENDING |

## 8. After the session

- Fill the timing sheet and observation sheet; keep raw notes with P-numbers only.
- Write findings as a short list ranked by severity (blocks the task / slows it / cosmetic),
  each with how many participants hit it. Quote people only from the debrief notes.
- Only then tick the G6 usability item in `docs/RUNBOOK.md`, linking the findings file.

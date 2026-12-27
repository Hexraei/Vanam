// In-browser stand-in for the Vanam server, used only by the hosted demo (VITE_DEMO=1).
// Every answer is synthetic and typed like the real routes (src/api/types.ts). Nothing leaves the browser.
import type {
  ArchivedRow, AuditItem, AuditOut, AuditResult, AuditSample, CameraPoint, CandidateModel, DecisionBody, EventChip,
  EventDetail, HistoryItem, HomeOut, ImportJob, ImportStatus, ImportStep, LabelView, ModelChecksOut, ModelComparison,
  QueueRow, QueueState, ReportKind, ReportListItem, ReportRow, ReportSummary, Role, SavedReport, StandingAction,
  Status, User, VisitRow, VisitsBatch,
} from '../api/types'
import { isoWeekOf, shiftWeek } from '../home/format'

export const DEMO_PASSWORD = 'demo1234'
export const DEMO_USERS: User[] = [
  { id: 1, name: 'ranger', role: 'ranger' },
  { id: 2, name: 'range_officer', role: 'range_officer' },
  { id: 3, name: 'protection', role: 'protection' },
  { id: 4, name: 'admin', role: 'admin' },
]
const USER_KEY = 'vanam.demo.user'
const STATE_KEY = 'vanam.demo.state.v2'
const HOUR = 3_600_000

// --- the reserve: three cameras named as on the demo cards, with the licensed photos in demo-data/ ----
const CAMERAS = [
  ['CAM-01', 'Waterhole', 11.61, 76.41], ['CAM-02', 'NightTrail', 11.64, 76.45], ['CAM-03', 'RoadCrossing', 11.58, 76.47],
] as const
const sp = (raw: string, common: string, scientific: string): LabelView => ({ key: raw, common, scientific, raw })
const SPECIES: LabelView[] = [
  sp('tiger', 'tiger', 'Panthera tigris'), sp('leopard', 'leopard', 'Panthera pardus'), sp('chital', 'chital', 'Axis axis'),
  sp('indian peafowl', 'Indian peafowl', 'Pavo cristatus'), sp('binturong', 'binturong', 'Arctictis binturong'),
  sp('porcupine', 'porcupine', 'Hystrix brachyura'), sp('sloth bear', 'sloth bear', 'Melursus ursinus'),
  sp('deer', 'deer', 'Cervidae'), sp('cow', 'cow', 'Bos taurus'), sp('dog', 'dog', 'Canis familiaris'),
  sp('fox', 'fox', 'Vulpes'), sp('sambar', 'sambar', 'Rusa unicolor'), sp('barasingha', 'barasingha', 'Rucervus duvaucelii'),
  sp('golden jackal', 'golden jackal', 'Canis aureus'), sp('dhole', 'dhole', 'Cuon alpinus'),
  sp('hanuman langur', 'gray langur', 'Semnopithecus'), sp('asian elephant', 'Asian elephant', 'Elephas maximus'),
]
// The restricted class (hidden from rangers): vehicles in the card C road sequences.
const VEHICLE = sp('vehicle', 'vehicle', 'vehicle')
const byRaw = (raw: string) => SPECIES.find((s) => s.raw === raw) ?? VEHICLE

interface Ev {
  id: number; cam: string; hoursAgo: number; top: LabelView | null; priority: QueueRow['priority']
  person: boolean; empty: boolean; imported: boolean; secondReview: boolean; batch: number
  frames: number[]; chips: EventChip[]
}
// One row per detection event: [camera, batch, species (null = no animal), first frame, frame count, priority, chips, hours ago].
// Frames are numbered A 1-5, B 6-15, C 16-48, D 49-57. Bursts and sequences stay together in one event.
type Row = [string, number, string | null, number, number, Ev['priority'], EventChip[], number]
const ROWS: Row[] = [
  // card A, CAM-01 (batch 11)
  ['CAM-01', 11, 'tiger', 1, 1, 'normal', [], 70], ['CAM-01', 11, 'chital', 2, 1, 'normal', [], 64],
  ['CAM-01', 11, 'leopard', 3, 1, 'uncertain', [], 58], ['CAM-01', 11, 'indian peafowl', 4, 1, 'normal', [], 52],
  ['CAM-01', 11, 'tiger', 5, 1, 'normal', [], 46],
  // card B, CAM-02 (batch 12): the 4-frame burst is one event
  ['CAM-02', 12, 'leopard', 6, 4, 'normal', [], 40], ['CAM-02', 12, 'leopard', 10, 1, 'normal', [], 36],
  ['CAM-02', 12, 'leopard', 11, 1, 'uncertain', [], 33], ['CAM-02', 12, 'binturong', 12, 1, 'normal', [], 30],
  ['CAM-02', 12, 'porcupine', 13, 1, 'low', [], 27], ['CAM-02', 12, 'sloth bear', 14, 1, 'uncertain', [], 24],
  ['CAM-02', 12, null, 15, 1, 'low', ['clock_fallback'], 21],
  // card C, CAM-03 (batch 13): three-frame sequences; the vehicle ones are protection events
  ['CAM-03', 13, 'vehicle', 16, 3, 'protection', [], 20], ['CAM-03', 13, 'deer', 19, 3, 'normal', [], 18],
  ['CAM-03', 13, 'cow', 22, 3, 'normal', [], 16], ['CAM-03', 13, 'dog', 25, 3, 'normal', [], 14],
  ['CAM-03', 13, 'fox', 28, 3, 'normal', [], 12], ['CAM-03', 13, 'deer', 31, 3, 'normal', [], 10],
  ['CAM-03', 13, 'vehicle', 34, 3, 'protection', [], 9], ['CAM-03', 13, null, 37, 3, 'low', [], 8],
  ['CAM-03', 13, null, 40, 3, 'low', [], 7], ['CAM-03', 13, null, 43, 3, 'low', [], 6],
  ['CAM-03', 13, 'vehicle', 46, 3, 'protection', [], 5],
  // card D, second CAM-01 card (batch 14): appears when the demo import finishes
  ['CAM-01', 14, 'tiger', 49, 1, 'normal', [], 4], ['CAM-01', 14, 'leopard', 50, 1, 'normal', [], 3.6],
  ['CAM-01', 14, 'sambar', 51, 1, 'normal', [], 3.2], ['CAM-01', 14, 'barasingha', 52, 1, 'normal', [], 2.8],
  ['CAM-01', 14, 'chital', 53, 1, 'normal', [], 2.4], ['CAM-01', 14, 'golden jackal', 54, 1, 'normal', [], 2],
  ['CAM-01', 14, 'dhole', 55, 1, 'normal', [], 1.6], ['CAM-01', 14, 'hanuman langur', 56, 1, 'normal', [], 1.2],
  ['CAM-01', 14, 'asian elephant', 57, 1, 'normal', [], 0.8],
]
const EVENTS: Ev[] = ROWS.map(([cam, batch, raw, first, n, priority, chips, hoursAgo], k): Ev => ({
  id: k + 1, cam, hoursAgo, top: raw === null ? null : byRaw(raw), priority, person: raw === 'vehicle', empty: raw === null,
  imported: batch === 14, secondReview: k + 1 === 15 || k + 1 === 18, batch,
  frames: Array.from({ length: n }, (_, f) => first + f), chips,
}))
const BASE = Date.now()
const startMs = (e: Ev) => BASE - e.hoursAgo * HOUR
const startUtc = (e: Ev) => new Date(startMs(e)).toISOString().replace(/\.\d+Z$/, 'Z')
const localText = (ms: number) => new Date(ms - new Date(ms).getTimezoneOffset() * 60_000).toISOString().slice(0, 19)
const evOf = (id: number) => EVENTS.find((e) => e.id === id)

// --- the state the visitor changes (kept in memory and in localStorage) ----------------------------
interface Decision {
  id: number; eventId: number; kind: HistoryItem['kind']; labels: string[]; rejected: string[]
  note: string | null; at: string; by: string; undoesId: number | null; undone: boolean; agrees: boolean | null
}
interface Run { id: number; source: string; camera: string | null; label: string | null; startedAt: number
  cancelledAt: number | null; secondCopy: boolean; recheckedAt: string | null; acknowledged: boolean }
interface AuditRow { id: number; eventId: number; frameId: number; result: AuditResult | null }
interface Sample { id: number; at: string; population: number; items: AuditRow[] }
interface Saved { id: string; kind: ReportKind; at: string; by: string }
interface State {
  decisions: Decision[]; nextId: number; archived: Array<{ archiveId: number; eventId: number; at: string; by: string }>
  restoredCount: number; runs: Run[]; importDone: boolean; preparedAt: number | null
  samples: Sample[]; reports: Saved[]; activeCandidate: number | null
}
const ago = (h: number) => new Date(BASE - h * HOUR).toISOString()
function seed(): State {
  const d = (id: number, eventId: number, kind: Decision['kind'], labels: string[], by = 'range_officer'): Decision =>
    ({ id, eventId, kind, labels, rejected: [], note: null, at: ago(40 - id), by, undoesId: null, undone: false, agrees: null })
  return {
    decisions: [d(1, 2, 'accept', ['chital']), d(2, 17, 'accept', ['fox']), d(3, 11, 'skip', []),
      d(4, 8, 'reject', []), d(5, 20, 'mark_empty', []), d(6, 21, 'mark_empty', [])],
    nextId: 100, archived: [{ archiveId: 1, eventId: 21, at: ago(12), by: 'range_officer' }], restoredCount: 0,
    runs: [
      { id: 1, source: 'DEMO:/cards/CARD_A', camera: 'CAM-01', label: 'visit 1', startedAt: BASE - 60 * HOUR, cancelledAt: null, secondCopy: true, recheckedAt: null, acknowledged: false },
      { id: 2, source: 'DEMO:/cards/CARD_B', camera: 'CAM-02', label: 'visit 2', startedAt: BASE - 30 * HOUR, cancelledAt: null, secondCopy: false, recheckedAt: null, acknowledged: false },
      { id: 3, source: 'DEMO:/cards/CARD_C', camera: 'CAM-03', label: 'visit 3', startedAt: BASE - 22 * HOUR, cancelledAt: null, secondCopy: false, recheckedAt: null, acknowledged: false },
    ],
    importDone: false, preparedAt: null, samples: [],
    reports: [{ id: 'range-20261226T101112-123456', kind: 'range', at: ago(30), by: 'range_officer' }],
    activeCandidate: null,
  }
}
let S: State = (() => {
  try {
    const raw = window.localStorage.getItem(STATE_KEY)
    if (raw) return JSON.parse(raw) as State
  } catch { /* blocked or damaged: start again */ }
  return seed()
})()
const save = () => { try { window.localStorage.setItem(STATE_KEY, JSON.stringify(S)) } catch { /* private mode */ } }
export function resetDemo(): void { S = seed(); save() }

// --- helpers ----------------------------------------------------------------------------------------
class Refusal extends Error {
  constructor(readonly status: number, readonly body: unknown) { super('refused') }
}
const refuse = (status: number, detail: string, code?: string) => new Refusal(status, code ? { detail, code } : { detail })
const standing = (e: Ev): Decision | null => {
  const last = S.decisions.filter((x) => x.eventId === e.id && !x.undone && x.kind !== 'undo').at(-1)
  return last ?? null
}
const isArchived = (e: Ev) => S.archived.some((a) => a.eventId === e.id)
const visible = (e: Ev, role: Role) => (!e.imported || S.importDone) && !(role === 'ranger' && e.person)
function stateOf(e: Ev): QueueState {
  const s = standing(e)
  if (s === null || s.kind === 'restore_from_archive') return e.secondReview && s === null ? 'second_review' : 'pending'
  if (s.kind === 'skip') return 'skipped'
  if (s.kind === 'reject') return 'needs_label'
  return 'decided'
}
const PRIO = { protection: 0, uncertain: 1, normal: 2, low: 3 }
const sorted = (list: Ev[]) => [...list].sort((a, b) => PRIO[a.priority] - PRIO[b.priority] || a.hoursAgo - b.hoursAgo)
const listFor = (role: Role, state: QueueState, camera: string | null) =>
  sorted(EVENTS.filter((e) => visible(e, role) && !isArchived(e) && stateOf(e) === state
    && (camera === null || e.cam === camera) && (state === 'second_review' ? role !== 'ranger' : true)))
const rowOf = (e: Ev): QueueRow => ({
  event_id: e.id, priority: e.priority, start_utc: startUtc(e), camera: e.cam, top: e.top, chips: e.chips,
  thumb_frame_id: e.frames[0] ?? null, photo_count: e.frames.length,
})
const scores = (e: Ev) => e.priority === 'uncertain' ? [0.46, 0.38, 0.1] : [0.93 - (e.id % 5) * 0.03, 0.31, 0.12]
function suggestionsOf(e: Ev) {
  if (e.top === null || e.person) return []
  const others = SPECIES.filter((s) => s.raw !== e.top?.raw)
  const sc = scores(e)
  return [e.top, others[e.id % others.length], others[(e.id + 3) % others.length]].map((label, i) => ({
    id: e.id * 10 + i, rank: i + 1, score: sc[i], label,
    model: { name: 'demo-classifier', version: '1', is_mock: true },
  }))
}
// The demo draws no detection boxes: they would have to be made up, and the photos are real.
const boxesOf = (): Array<{ detection_id: number; category: string; conf: number; bbox: number[] }> => []
function nextAfter(role: Role, id: number, camera: string | null, state: QueueState): number | null {
  const list = listFor(role, state, camera).filter((e) => e.id !== id)
  return list[0]?.id ?? null
}
function record(eventId: number, kind: Decision['kind'], user: string, extra: Partial<Decision> = {}): Decision {
  const d: Decision = { id: S.nextId++, eventId, kind, labels: [], rejected: [], note: null,
    at: new Date().toISOString(), by: user, undoesId: null, undone: false, agrees: null, ...extra }
  S.decisions.push(d)
  return d
}
const needEvent = (id: number, role: Role): Ev => {
  const e = evOf(id)
  if (!e || !visible(e, role)) throw refuse(404, 'event not found', 'event_unknown')
  return e
}

// --- screens ----------------------------------------------------------------------------------------
function detail(role: Role, id: number, mode: string, camera: string | null): EventDetail {
  const e = needEvent(id, role)
  const second = mode === 'second_review'
  const st = second ? null : standing(e)
  const waiting = listFor(role, second ? 'second_review' : 'pending', camera)
  const at = waiting.findIndex((x) => x.id === id)
  return {
    id, priority: e.priority, camera: e.cam, start_utc: startUtc(e), end_utc: null, chips: e.chips,
    blind: e.frames.length === 0, mode: second ? 'second_review' : 'review',
    frames: e.frames.map((f, i) => ({ id: f, t_offset_s: i * 2, boxes: boxesOf() })),
    suggestions: second ? [] : suggestionsOf(e),
    standing: st ? { id: st.id, action: st.kind as StandingAction, labels: st.labels, note: st.note } : null,
    next_event_id: nextAfter(role, id, camera, second ? 'second_review' : 'pending'),
    can_decide: true, frames_agree: e.frames.length > 1 ? true : null,
    visit_number: st || at < 0 ? null : at + 1, visit_total: st || at < 0 ? null : waiting.length,
  }
}
function decide(role: Role, user: string, id: number, camera: string | null, b: DecisionBody) {
  const e = needEvent(id, role)
  const cur = standing(e)
  if ((cur?.id ?? null) !== (b.expected_action_id ?? null)) {
    throw refuse(409, 'this event changed since you opened it', 'decision_changed')
  }
  if (e.frames.length === 0 && b.kind !== 'skip') throw refuse(409, 'no images to judge yet', 'no_images')
  const wrong = b.wrong_ids.map((w) => suggestionsOf(e).find((s) => s.id === w)?.label.raw).filter((x): x is string => !!x)
  const kind: Decision['kind'] = b.kind === 'confirm'
    ? (b.labels.length === 1 && b.labels[0] === e.top?.raw ? 'accept' : 'correct')
    : b.kind === 'cant_tell' ? 'reject' : b.kind === 'empty' ? 'mark_empty' : 'skip'
  const d = record(id, kind, user, { labels: b.kind === 'confirm' ? b.labels : [], rejected: wrong, note: b.note?.trim() || null })
  save()
  return { action_id: d.id, next_event_id: nextAfter(role, id, camera, 'pending') }
}
function undo(role: Role, user: string, id: number, actionId: number) {
  needEvent(id, role)
  const d = S.decisions.find((x) => x.id === actionId && x.eventId === id && !x.undone)
  if (!d || standing(evOf(id)!)?.id !== actionId) throw refuse(409, 'nothing to undo', 'undo_changed')
  d.undone = true
  const u = record(id, 'undo', user, { undoesId: actionId })
  save()
  return { action_id: u.id }
}
const historyOf = (role: Role, id: number): { items: HistoryItem[] } => {
  needEvent(id, role)
  return { items: S.decisions.filter((d) => d.eventId === id).map((d) => ({
    agrees: d.agrees, at: d.at, by: d.by, id: d.id, kind: d.kind, labels: d.labels, note: d.note,
    rejected: d.rejected, undoes_id: d.undoesId, undone: d.undone })).reverse() }
}
const counts = (role: Role, camera: string | null) => ({
  pending: listFor(role, 'pending', camera).length, skipped: listFor(role, 'skipped', camera).length,
  needs_label: listFor(role, 'needs_label', camera).length, decided: listFor(role, 'decided', camera).length,
  second_review: listFor(role, 'second_review', camera).length,
  restricted_waiting: role === 'ranger'
    ? EVENTS.filter((e) => e.person && (!e.imported || S.importDone) && stateOf(e) === 'pending').length : null,
})
function triage(role: Role) {
  const pend = listFor(role, 'pending', null)
  const species = new Map<string, { raw: string; count: number; label: LabelView }>()
  for (const e of pend) if (e.top && !e.person) {
    const cur = species.get(e.top.raw) ?? { raw: e.top.raw, count: 0, label: e.top }
    cur.count++
    species.set(e.top.raw, cur)
  }
  return { empty: pend.filter((e) => e.empty && e.frames.length > 0).length,
    species: [...species.values()].filter((s) => s.count > 1).sort((a, b) => b.count - a.count) }
}
function triageRows(role: Role, kind: string, label: string | null) {
  const rows = listFor(role, 'pending', null).filter((e) => kind === 'empty' ? e.empty && e.frames.length > 0
    : e.top?.raw === label && !e.person)
  return { total: rows.length, rows: rows.map(rowOf) }
}

// Home
function mondayOf(week: string): string {
  const m = /^(\d{4})-W(\d{2})$/.exec(week)
  if (!m) return week
  const jan4 = new Date(Date.UTC(Number(m[1]), 0, 4))
  const mon = new Date(jan4.getTime() - ((jan4.getUTCDay() || 7) - 1) * 86_400_000 + (Number(m[2]) - 1) * 7 * 86_400_000)
  return mon.toISOString().slice(0, 10)
}
function home(role: Role, week: string | null): HomeOut {
  const evs = EVENTS.filter((e) => visible(e, role))
  const dayOf = (e: Ev) => localText(startMs(e)).slice(0, 10)
  const latest = evs.map(dayOf).sort().at(-1) ?? null
  const iso = week ?? (latest ? isoWeekOf(new Date(`${latest}T00:00:00Z`)) : null) ?? '2026-W52'
  const monday = mondayOf(iso)
  const days = Array.from({ length: 7 }, (_, i) => {
    const date = new Date(new Date(`${monday}T00:00:00Z`).getTime() + i * 86_400_000).toISOString().slice(0, 10)
    return { date, events: evs.filter((e) => dayOf(e) === date).length,
      weekday: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][i] }
  })
  const cameras: CameraPoint[] = CAMERAS.map(([code, name, lat, lon], i) => {
    const mine = evs.filter((e) => e.cam === code)
    const lastMs = mine.length ? Math.max(...mine.map(startMs)) : null
    const age = lastMs === null ? null : (BASE - lastMs) / HOUR
    return { id: i + 1, code, name, lat, lon, last_photo_local: lastMs === null ? null : localText(lastMs),
      time_quality: lastMs === null ? null : 'exif',
      band: age === null ? 'none' : age < 24 ? 'day' : age < 168 ? 'week' : 'older' }
  })
  const bySpecies = new Map<string, Ev[]>()
  for (const e of evs) if (e.top) bySpecies.set(e.top.raw, [...(bySpecies.get(e.top.raw) ?? []), e])
  return {
    cameras, day: latest, events_available: true,
    latest_photos: cameras.filter((c) => c.last_photo_local).map((c) => ({
      camera_code: c.code, camera_name: c.name, last_photo_local: c.last_photo_local!, time_quality: c.time_quality ?? 'exif' })),
    species: [...bySpecies.entries()].map(([raw, list]) => {
      const last = [...list].sort((a, b) => a.hoursAgo - b.hoursAgo)[0]
      return { label: byRaw(raw).common ?? raw, events: list.length, scientific_name: byRaw(raw).scientific,
        last_location: CAMERAS.find((c) => c[0] === last.cam)?.[1] ?? last.cam, last_seen_local: localText(startMs(last)),
        time_quality: 'exif' }
    }).sort((a, b) => b.events - a.events),
    totals: { cameras_registered: CAMERAS.length, cameras_with_photos: cameras.filter((c) => c.band !== 'none').length,
      events: evs.length, events_time_unknown: 0, species_labels: bySpecies.size },
    week: { days, iso_week: iso, total_events: days.reduce((n, d) => n + (d.events ?? 0), 0),
      label: shiftWeek(monday, 0) ?? iso },
  }
}

// Import
const filesOf = (batch: number) => EVENTS.filter((e) => e.batch === batch).reduce((n, e) => n + e.frames.length, 0)
const eventsOf = (batch: number) => EVENTS.filter((e) => e.batch === batch).length
const RUN_MS = 7000
function runView(r: Run): { job: ImportJob; status: ImportStatus } {
  const TOTAL_FILES = filesOf(10 + r.id)
  const NEW_EVENTS = eventsOf(10 + r.id)
  const elapsed = (r.cancelledAt ?? Date.now()) - r.startedAt
  const cancelled = r.cancelledAt !== null && elapsed < RUN_MS
  const done = !cancelled && elapsed >= RUN_MS
  if (done && r.id > 3 && !S.importDone) { S.importDone = true; save() }
  const st = (a: number, b: number): ImportStep['state'] =>
    cancelled && elapsed < b ? (elapsed >= a ? 'failed' : 'pending') : elapsed >= b ? 'done' : elapsed >= a ? 'running' : 'pending'
  const seen = Math.min(TOTAL_FILES, Math.floor((TOTAL_FILES * Math.min(elapsed, 3000)) / 3000))
  const steps: ImportStep[] = [
    { name: 'copy', state: st(0, 3000), done: seen, total: TOTAL_FILES, problems: 0 },
    { name: 'frames', state: elapsed >= 3000 ? 'skipped' : 'pending' },
    { name: 'analyse', state: st(3000, 6000) }, { name: 'group', state: st(6000, RUN_MS) },
  ]
  const batch = 10 + r.id
  const started = new Date(r.startedAt).toISOString()
  const finished = done || cancelled ? new Date(r.startedAt + Math.min(elapsed, RUN_MS)).toISOString() : null
  const secondCopy = { verified: r.secondCopy ? TOTAL_FILES : 0, total: r.secondCopy ? TOTAL_FILES : 0,
    target_label: r.secondCopy ? 'Backup disk (demo)' : null, skipped_reason: null }
  const recheck = r.recheckedAt ? { at: r.recheckedAt, checked: TOTAL_FILES, problems: 0 } : null
  const job: ImportJob = {
    id: r.id, state: cancelled ? 'cancelled' : done ? 'done' : 'running', source: r.source, camera: r.camera, label: r.label,
    created_at: started, started_at: started, finished_at: finished, error: null, waiting: null, batch_id: batch,
    steps, can_retry: false, problems: [],
    summary: done ? { copied: TOTAL_FILES, already_had: 0, not_media: 0, problems: 0, not_processed: 0, partial: false,
      new_events: NEW_EVENTS, events_in_review: NEW_EVENTS, events_not_fully_analysed: 0 } : null,
  }
  const status: ImportStatus = {
    batch_id: batch, status: cancelled ? 'interrupted' : done ? 'complete' : 'running', kind: done || cancelled ? null : 'import',
    phase: done ? 'done' : elapsed < 3000 ? 'copying' : 'checking', stopping: false, counts_by_state: {},
    done: seen, total: TOTAL_FILES, scanning: false, found_so_far: TOTAL_FILES, current_file: null, problems: [],
    problems_total: 0, second_copy: secondCopy, cross_camera: [], time_quality: { counts: {} },
    needs_acknowledgement: false, recheck, empty: false, source_label: r.source, camera: r.camera,
    started_at: started, finished_at: finished, last_error_code: null, source_id: null, can_stop: !done && !cancelled,
  }
  return { job, status }
}
const runOf = (id: number) => { const r = S.runs.find((x) => x.id === id); if (!r) throw refuse(404, 'no such import', 'not_found'); return r }
const running = () => S.runs.find((r) => r.cancelledAt === null && Date.now() - r.startedAt < RUN_MS)

// Visits
function visitRows(role: Role, batch: number): VisitRow[] {
  if (batch === 12 && S.preparedAt === null) return []
  return sorted(EVENTS.filter((e) => e.batch === batch && visible(e, role))).sort((a, b) => b.hoursAgo - a.hoursAgo)
    .map((e, i): VisitRow => {
      const sg = suggestionsOf(e)
      const best = e.frames[0] && !e.empty ? { frame_id: e.frames[0], viewable: true,
        category: e.person ? 'vehicle' as const : 'animal' as const, score: 0.9, bbox: null } : null
      return {
        event_id: e.id, number: i + 1, camera: e.cam, start_local: localText(startMs(e)), time_unknown: false,
        time_estimated: false, review_state: stateOf(e), photos: e.frames.length, videos: 0, unchecked: 0,
        animal: !e.empty && !e.person, no_animal: e.empty, uncertain: e.priority === 'uncertain',
        suggestions: sg.slice(0, 1).map((s) => ({ id: s.id, score: s.score, rule: 'demo', label: s.label })),
        frames: e.frames.map((f) => ({ frame_id: f, viewable: true, label_score: 0.8 })), best,
        ...(role === 'ranger' ? {} : { has_person: false, has_vehicle: e.person }),
      }
    })
}
function visitBatches(role: Role): VisitsBatch[] {
  const prep = S.preparedAt !== null ? Date.now() - S.preparedAt : null
  const busy = prep !== null && prep < 4000
  const cards: Record<number, [string, string, number]> = { 11: ['CARD_A', 'CAM-01', 60], 12: ['CARD_B', 'CAM-02', 30],
    13: ['CARD_C', 'CAM-03', 22], 14: ['CARD_D', 'CAM-01', 1] }
  return (S.importDone ? [11, 12, 13, 14] : [11, 12, 13]).map((id) => {
    const needs = id === 12 && S.preparedAt === null
    return { id, label: cards[id][0], camera: cards[id][1],
      started_at: new Date(BASE - cards[id][2] * HOUR).toISOString(), status: 'complete',
      files: EVENTS.filter((e) => e.batch === id).reduce((n, e) => n + e.frames.length, 0),
      visits: busy && id === 12 ? 0 : visitRows(role, id).length, videos_waiting: 0, needs_prepare: needs,
      blocked: needs ? null : busy && id === 12 ? 'running' : 'nothing_to_prepare',
      job: id === 12 && busy ? { id: 900, state: 'running', step: 'analyse', waiting: false } : null } as VisitsBatch
  })
}

// Archive
const archRow = (e: Ev) => ({ event_id: e.id, start_utc: startUtc(e), camera: e.cam, chips: [] as string[],
  thumb_frame_id: e.frames[0] ?? null, frame_ids: e.frames })
const page = <T,>(rows: T[], q: URLSearchParams) =>
  rows.slice(Number(q.get('offset') ?? 0), Number(q.get('offset') ?? 0) + Number(q.get('limit') ?? 50))
function auditOut(): AuditOut {
  const samples: AuditSample[] = S.samples.map((s) => {
    const answered = s.items.filter((i) => i.result !== null)
    const all = answered.length === s.items.length
    const cnt = { empty_confirmed: 0, animal_found: 0, person_found: 0, vehicle_found: 0 } as Record<AuditResult, number>
    answered.forEach((i) => { cnt[i.result!]++ })
    const found = s.items.length - cnt.empty_confirmed
    return { id: s.id, drawn_at: s.at, population: s.population, drawn: s.items.length, answered: answered.length,
      mock: true, counts: all ? cnt : null, found: all ? found : null,
      interval: all ? { low: 0, high: Math.min(1, (found + 3) / Math.max(1, s.items.length)) } : null, limit_shown_met: null }
  })
  const todo: AuditItem[] = S.samples.flatMap((s) => s.items.filter((i) => i.result === null)
    .map((i) => ({ id: i.id, frame_id: i.frameId, event_id: i.eventId, archived_by_you: false })))
  return { audit_sample_photos: 3, miss_rate_limit: null, not_drawn_yet: S.archived.length, samples, todo }
}

// Reports
function summary(kind: ReportKind, role: Role): ReportSummary {
  const evs = EVENTS.filter((e) => visible(e, role))
  if (kind === 'camtrap') {
    return { kind, valid: true, validation_errors: [], checklist: ['Demo data: nothing in this report is real.'],
      tables: { deployments: CAMERAS.length, media: evs.reduce((n, e) => n + e.frames.length, 0), observations: evs.length } }
  }
  const rows = new Map<string, ReportRow>()
  const add = (camera: string, section: string, label: string, source: string) => {
    const k = [camera, section, label, source].join('|')
    const r = rows.get(k) ?? { camera, section, label, source, count: 0 }
    r.count++
    rows.set(k, r)
  }
  for (const e of evs) {
    const s = standing(e)
    if (e.person) add(e.cam, 'person/vehicle events', 'vehicle', '-')
    else if (s?.kind === 'mark_empty') add(e.cam, 'events marked empty', '-', 'human')
    else if (s && s.labels.length) s.labels.forEach((l) => add(e.cam, 'detection events by label', byRaw(l).common ?? l, 'human'))
    else if (e.top) add(e.cam, 'detection events by label', e.top.common ?? e.top.raw, 'machine')
  }
  return { kind: 'range', valid: true, checklist: ['Demo data: nothing in this report is real.'], rows: [...rows.values()],
    archived: S.archived.length, restored: S.restoredCount, gap_seconds: 300,
    models: [{ run: 1, models: 'demo-detector 1, demo-classifier 1', mock: true }] }
}
const FILES: Record<ReportKind, string[]> = {
  range: ['range_report.html', 'range_report.csv'],
  camtrap: ['datapackage.json', 'deployments.csv', 'media.csv', 'observations.csv'],
}
const savedOf = (r: Saved, role: Role): SavedReport => ({
  ...summary(r.kind, role), id: r.id, created_at: r.at, by: r.by, files: FILES[r.kind].map((name) => ({ name, size: 1024 })) })
function fileBody(id: string, name: string, role: Role): { body: string; type: string } {
  const r = S.reports.find((x) => x.id === id)
  if (!r || !FILES[r.kind].includes(name)) throw refuse(404, 'no such report', 'not_found')
  if (name.endsWith('.json')) return { body: '{"name":"demo-package","note":"Mock data"}', type: 'application/json' }
  if (name.endsWith('.html')) return { body: '<!doctype html><title>Demo report</title><p>Mock data. Nothing here is real.</p>', type: 'text/html' }
  const s = summary(r.kind, role)
  const lines = s.kind === 'range' ? ['camera,section,label,source,count', ...s.rows.map((x) =>
    [x.camera, x.section, x.label, x.source, x.count].join(','))] : [`table,rows`, ...Object.entries(s.tables).map((kv) => kv.join(','))]
  return { body: lines.join('\n') + '\n# mock data: nothing here is real\n', type: 'text/csv' }
}

// Model checks
const cmp = (id: number, passed: boolean): ModelComparison => ({
  id, at: ago(48), test_set: 'frozen demo set', passed, withdrawn: false, trusted: true,
  baseline: { id: 1, name: 'demo-baseline', version: '1' }, targets: { min_match: 0.9, max_drop: 0 },
  baseline_result: { events: 120, matched: 108, ci95: [0.84, 0.94], labelled_events: 100, labelled_events_missed: 3 },
  candidate_result: { events: 120, matched: passed ? 112 : 104, ci95: passed ? [0.87, 0.96] : [0.8, 0.92], labelled_events: 100, labelled_events_missed: 2 },
  per_label: [{ label: 'chital', found: 40, missed: 1, extra: 2 }, { label: 'sambar', found: 22, missed: 1, extra: 0 }],
})
function modelChecks(): ModelChecksOut {
  const mk = (id: number, name: string, ok: boolean): CandidateModel => ({
    id, name, version: '2', role: 'classifier', active: S.activeCandidate === id, licence_reviewed: ok,
    registered_at: ago(60), evaluation: cmp(id + 4, ok),
    blockers: S.activeCandidate === id ? ['active'] : ok ? [] : ['licence', 'comparison_failed'] })
  const cands = [mk(3, 'demo-net', true), mk(2, 'demo-slow-net', false)]
  const on = S.activeCandidate !== null
  return {
    in_use: [
      { role: 'detector', kind: 'mock', candidate: null, previous: null, activated_at: null, activated_by: null,
        weights_configured: null, last_run: null },
      { role: 'classifier', kind: on ? 'registered' : 'mock', candidate: on ? { id: 3, name: 'demo-net', version: '2' } : null,
        previous: on ? { id: 1, name: 'demo-baseline', version: '1' } : null, activated_at: on ? ago(0.1) : null,
        activated_by: on ? 'admin' : null, weights_configured: null, last_run: null }],
    test_events: 120, candidates: cands, calibration: { state: 'none' },
    benchmarks: [{ at: ago(70), is_mock: true, images: 48, crops: 40, platform: 'demo', load_seconds: 1.2, detect_seconds: 3.4,
      classify_seconds: 2.1, detect_errors: 0, classify_errors: 0, detector: 'demo-detector', classifier: 'demo-classifier' }],
    benchmarks_unreadable: 0,
    settings: { event_gap_seconds: 300, split_buffer_hours: 24, split_test_frozen: 0.2, split_calibration: 0.1,
      classify_min_conf: 0.1, archive_empty_max_conf: 0.1, placeholders_accepted: true },
  }
}

// --- the router -------------------------------------------------------------------------------------
interface Ctx { m: string[]; q: URLSearchParams; body: any; user: User } // eslint-disable-line @typescript-eslint/no-explicit-any
type Out = unknown | { __raw: Response }
const raw = (r: Response): Out => ({ __raw: r })
const ROUTES: Array<[string, RegExp, (c: Ctx) => Out]> = [
  ['GET', /^\/api\/status$/, (c): Status => ({ mock: true, pending: listFor(c.user.role, 'pending', null).length,
    user: c.user, project_name: 'Demo reserve (mock data)' })],
  ['GET', /^\/api\/notices$/, () => [{ kind: 'mock_run', count: 1, severity: 'info' }]],
  ['GET', /^\/api\/home$/, (c) => home(c.user.role, c.q.get('week'))],
  // import
  ['GET', /^\/api\/imports\/cards$/, () => ({ import_enabled: true, cards: [
    { path: 'DEMO:/cards/CARD_D', label: 'CARD_D (demo)' }] })],
  ['GET', /^\/api\/imports$/, () => ({ jobs: [...S.runs].reverse().map((r) => runView(r).job) })],
  ['GET', /^\/api\/imports\/(\d+)$/, (c) => runView(runOf(Number(c.m[1]))).job],
  ['POST', /^\/api\/imports$/, (c) => {
    if (c.user.role === 'protection') throw refuse(403, 'your role cannot import', 'forbidden')
    const cur = running()
    if (cur) return { job: runView(cur).job, created: false }
    const r: Run = { id: Math.max(...S.runs.map((x) => x.id)) + 1, source: c.body.source, camera: c.body.camera ?? null,
      label: c.body.label ?? null, startedAt: Date.now(), cancelledAt: null, secondCopy: false, recheckedAt: null, acknowledged: false }
    S.runs.push(r)
    save()
    return { job: runView(r).job, created: true }
  }],
  ['POST', /^\/api\/imports\/(\d+)\/retry$/, (c) => runView(runOf(Number(c.m[1]))).job],
  ['POST', /^\/api\/import\/stop$/, () => {
    const r = running()
    if (r) { r.cancelledAt = Date.now(); save() }
    return { batch_id: r ? 10 + r.id : null, job_id: r?.id ?? null, kind: 'import' }
  }],
  ['GET', /^\/api\/import\/backup-targets$/, () => [{ id: 'bk-1', label: 'Backup disk (demo)', display_path: 'DEMO:/backup', kind: 'folder' }]],
  ['GET', /^\/api\/import\/batches\/(\d+)$/, (c) => runView(runOf(Number(c.m[1]) - 10)).status],
  ['POST', /^\/api\/import\/batches\/(\d+)\/recheck$/, (c) => {
    const r = runOf(Number(c.m[1]) - 10); r.recheckedAt = new Date().toISOString(); save()
    return { batch_id: 10 + r.id, job_id: r.id, kind: 'recheck' }
  }],
  ['POST', /^\/api\/import\/batches\/(\d+)\/backup$/, (c) => {
    const r = runOf(Number(c.m[1]) - 10); r.secondCopy = true; save()
    return { batch_id: 10 + r.id, job_id: r.id, kind: 'backup' }
  }],
  ['POST', /^\/api\/import\/batches\/(\d+)\/acknowledge$/, (c) => runView(runOf(Number(c.m[1]) - 10)).status],
  // review
  ['GET', /^\/api\/queue$/, (c) => listFor(c.user.role, (c.q.get('state') ?? 'pending') as QueueState, c.q.get('camera'))
    .map(rowOf).slice(Number(c.q.get('offset') ?? 0), Number(c.q.get('offset') ?? 0) + Number(c.q.get('limit') ?? 200))],
  ['GET', /^\/api\/queue\/cameras$/, (c) => CAMERAS.map((x) => x[0]).filter((k) => EVENTS.some((e) => e.cam === k && visible(e, c.user.role)))],
  ['GET', /^\/api\/queue\/counts$/, (c) => counts(c.user.role, c.q.get('camera'))],
  ['GET', /^\/api\/events\/(\d+)\/history$/, (c) => historyOf(c.user.role, Number(c.m[1]))],
  ['GET', /^\/api\/events\/(\d+)$/, (c) => detail(c.user.role, Number(c.m[1]), c.q.get('mode') ?? 'review', c.q.get('camera'))],
  ['POST', /^\/api\/events\/(\d+)\/decision$/, (c) => decide(c.user.role, c.user.name, Number(c.m[1]), c.q.get('camera'), c.body)],
  ['POST', /^\/api\/events\/(\d+)\/undo$/, (c) => undo(c.user.role, c.user.name, Number(c.m[1]), c.body.action_id)],
  ['POST', /^\/api\/events\/(\d+)\/second-review$/, (c) => {
    const e = needEvent(Number(c.m[1]), c.user.role)
    const agrees = c.body.labels.length === 1 && c.body.labels[0] === e.top?.raw
    record(e.id, 'second_review', c.user.name, { labels: c.body.labels, agrees })
    e.secondReview = false
    save()
    return { agrees, next_event_id: nextAfter(c.user.role, e.id, null, 'second_review') }
  }],
  ['GET', /^\/api\/species$/, (c) => {
    const q = (c.q.get('q') ?? '').toLowerCase()
    return SPECIES.filter((s) => `${s.common} ${s.scientific} ${s.raw}`.toLowerCase().includes(q)).slice(0, Number(c.q.get('limit') ?? 20))
  }],
  ['GET', /^\/api\/triage$/, (c) => triage(c.user.role)],
  ['GET', /^\/api\/triage\/events$/, (c) => triageRows(c.user.role, c.q.get('kind') ?? 'empty', c.q.get('label'))],
  ['POST', /^\/api\/triage\/decide$/, (c) => {
    const saved: Array<{ event_id: number; action_id: number }> = []
    const refused: Array<{ event_id: number; error: string }> = []
    for (const id of c.body.event_ids as number[]) {
      const e = evOf(id)
      if (!e || !visible(e, c.user.role) || standing(e)) { refused.push({ event_id: id, error: 'this event changed since you opened it' }); continue }
      const d = c.body.kind === 'empty' ? record(id, 'mark_empty', c.user.name) : record(id, 'accept', c.user.name, { labels: [c.body.label] })
      saved.push({ event_id: id, action_id: d.id })
    }
    save()
    return { saved, refused }
  }],
  ['POST', /^\/api\/triage\/undo$/, (c) => {
    const undone: number[] = []
    for (const a of c.body.actions as Array<{ event_id: number; action_id: number }>) {
      const d = S.decisions.find((x) => x.id === a.action_id && !x.undone)
      if (d) { d.undone = true; record(a.event_id, 'undo', c.user.name, { undoesId: d.id }); undone.push(a.event_id) }
    }
    save()
    return { undone, refused: [] }
  }],
  // visits
  ['GET', /^\/api\/visits\/batches$/, (c) => ({ settings: { missing: [], country: 'IND', admin1: 'TN' },
    video: { ready: true, reason: null }, batches: visitBatches(c.user.role) })],
  ['POST', /^\/api\/visits\/batches\/(\d+)\/prepare$/, () => { S.preparedAt = Date.now(); save(); return { job_id: 900 } }],
  ['GET', /^\/api\/visits$/, (c) => {
    const all = visitRows(c.user.role, Number(c.q.get('batch_id')))
    const show = c.q.get('show') ?? 'all'
    const rows = all.filter((r) => show === 'detected' ? r.best : show === 'suggested' ? r.suggestions.length : true)
    const off = Number(c.q.get('offset') ?? 0)
    return { batch_id: Number(c.q.get('batch_id')), total: rows.length,
      summary: { visits: all.length, files: all.reduce((n, r) => n + r.photos, 0), animal: all.filter((r) => r.animal).length,
        no_animal: all.filter((r) => r.no_animal).length, unchecked: 0, suggested: all.filter((r) => r.suggestions.length).length },
      gap_seconds: 300, models: { detector: 'demo-detector 1', classifier: 'demo-classifier 1', mock: true },
      rows: rows.slice(off, off + Number(c.q.get('limit') ?? 50)) }
  }],
  ['GET', /^\/api\/visits\/(\d+)$/, (c) => {
    const e = needEvent(Number(c.m[1]), c.user.role)
    return { event_id: e.id, frames: e.frames.map((f, i) => ({ frame_id: f, viewable: true, t_offset_s: i * 2,
      boxes: [] })) }
  }],
  // archive
  ['GET', /^\/api\/archive\/candidates$/, (c) => {
    const rows = EVENTS.filter((e) => visible(e, c.user.role) && !isArchived(e) && standing(e)?.kind === 'mark_empty')
    return { total: rows.length, rows: page(rows.map(archRow), c.q), not_fully_analysed: 0, photos_not_checked: 0 }
  }],
  ['GET', /^\/api\/archive\/events$/, (c) => {
    const rows: ArchivedRow[] = S.archived.map((a) => ({ ...archRow(evOf(a.eventId)!), archive_id: a.archiveId, archived_at: a.at,
      archived_by: a.by, manual: true, can_restore: c.user.role !== 'ranger' }))
    return { total: rows.length, rows: page(rows, c.q) }
  }],
  ['GET', /^\/api\/archive\/policy$/, () => ({ state: 'off', audit_sample_photos: 3, miss_rate_limit: null })],
  ['GET', /^\/api\/archive\/audit$/, () => auditOut()],
  ['POST', /^\/api\/archive\/events$/, (c) => {
    const archived = (c.body.event_ids as number[]).map((id) => {
      const a = { archiveId: S.nextId++, eventId: id, at: new Date().toISOString(), by: c.user.name }
      S.archived.push(a)
      return { event_id: id, archive_id: a.archiveId }
    })
    save()
    return { archived }
  }],
  ['POST', /^\/api\/archive\/restore$/, (c) => {
    const restored: number[] = []
    for (const it of c.body.items as Array<{ event_id: number; archive_id: number }>) {
      const at = S.archived.findIndex((a) => a.archiveId === it.archive_id)
      if (at < 0) continue
      S.archived.splice(at, 1)
      S.restoredCount++
      record(it.event_id, 'restore_from_archive', c.user.name)
      restored.push(it.event_id)
    }
    save()
    return { restored, refused: [] }
  }],
  ['POST', /^\/api\/archive\/audit$/, () => {
    const items = S.archived.slice(0, 3).map((a, i) => ({ id: S.nextId++ + i, eventId: a.eventId,
      frameId: evOf(a.eventId)?.frames[0] ?? 1, result: null as AuditResult | null }))
    S.samples.push({ id: S.nextId++, at: new Date().toISOString(), population: S.archived.length, items })
    save()
    return auditOut()
  }],
  ['POST', /^\/api\/archive\/audit\/(\d+)\/result$/, (c) => {
    for (const s of S.samples) for (const i of s.items) if (i.id === Number(c.m[1])) i.result = c.body.result
    save()
    return auditOut()
  }],
  // reports
  ['GET', /^\/api\/reports$/, (c) => ({ reports: [...S.reports].reverse().map((r): ReportListItem => {
    const s = savedOf(r, c.user.role)
    return { id: s.id, kind: r.kind, created_at: s.created_at, by: s.by, files: s.files, valid: s.valid, checklist_count: s.checklist.length }
  }) })],
  ['GET', /^\/api\/reports\/preview$/, (c) => summary((c.q.get('kind') ?? 'range') as ReportKind, c.user.role)],
  ['POST', /^\/api\/reports$/, (c) => {
    const d = new Date()
    const stamp = d.toISOString().replace(/[-:]/g, '').slice(0, 15)
    const r: Saved = { id: `${c.body.kind}-${stamp}-${String(S.nextId++).padStart(6, '0')}`, kind: c.body.kind,
      at: d.toISOString(), by: c.user.name }
    S.reports.push(r)
    save()
    return savedOf(r, c.user.role)
  }],
  ['GET', /^\/api\/reports\/([\w-]+)\/files\/([\w.]+)$/, (c) => {
    const f = fileBody(c.m[1], c.m[2], c.user.role)
    return raw(new Response(new Blob([f.body], { type: f.type }), { status: 200,
      headers: { 'Content-Type': f.type, 'Content-Disposition': `attachment; filename="${c.m[2]}"` } }))
  }],
  ['GET', /^\/api\/reports\/([\w-]+)$/, (c) => {
    const r = S.reports.find((x) => x.id === c.m[1])
    if (!r) throw refuse(404, 'no such report', 'not_found')
    return savedOf(r, c.user.role)
  }],
  // model checks
  ['GET', /^\/api\/model-checks$/, () => modelChecks()],
  ['POST', /^\/api\/model-checks\/candidates\/(\d+)\/activate$/, (c) => {
    S.activeCandidate = Number(c.m[1]); save()
    return { role: 'classifier', active_candidate_id: S.activeCandidate }
  }],
  ['POST', /^\/api\/model-checks\/rollback$/, (c) => { S.activeCandidate = null; save(); return { role: c.body.role, active_candidate_id: 1 } }],
]

const json = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' } })
const currentUser = (): User | null => {
  try { return JSON.parse(window.sessionStorage.getItem(USER_KEY) ?? 'null') as User | null } catch { return null }
}

async function answer(url: URL, method: string, init: RequestInit | undefined): Promise<Response> {
  const path = url.pathname
  if (method === 'POST' && path === '/api/login') {
    const b = JSON.parse(String(init?.body ?? '{}')) as { name: string; password: string }
    const u = DEMO_USERS.find((x) => x.name === b.name.trim())
    if (!u || b.password !== DEMO_PASSWORD) return json(401, { detail: 'invalid user name or password', code: 'invalid_credentials' })
    window.sessionStorage.setItem(USER_KEY, JSON.stringify(u))
    return json(200, { user: u, token: 'demo-token' })
  }
  if (method === 'POST' && path === '/api/logout') {
    window.sessionStorage.removeItem(USER_KEY)
    return new Response(null, { status: 204 })
  }
  const user = currentUser()
  if (!user) return json(401, { detail: 'log in required' })
  for (const [m, re, fn] of ROUTES) {
    const hit = m === method ? re.exec(path) : null
    if (!hit) continue
    try {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      const out = fn({ m: hit, q: url.searchParams, body, user }) as { __raw?: Response } | undefined
      if (out && out.__raw) return out.__raw
      return out === undefined ? new Response(null, { status: 204 }) : json(200, out)
    } catch (e) {
      if (e instanceof Refusal) return json(e.status, e.body)
      throw e
    }
  }
  console.warn(`demo-unhandled ${method} ${path}`)
  return json(404, { detail: 'not available in the demo' })
}

/** Replaces window.fetch for /api/ calls; everything else goes to the real fetch. */
export function installMockApi(): void {
  const real = window.fetch.bind(window)
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null
    const url = new URL(req?.url ?? String(input), window.location.origin)
    if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) return real(input, init)
    await new Promise((r) => setTimeout(r, 60))
    return answer(url, (init?.method ?? req?.method ?? 'GET').toUpperCase(), init)
  }
}

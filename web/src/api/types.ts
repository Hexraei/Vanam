// What the server answers. The older routes (login, status, imports) return plain dicts, so the
// generated schema.d.ts has no response for them and they are written by hand here. Home, notices
// and the import actions have response models: their types below come from schema.d.ts itself.
// client.typetest.ts checks the table of routes against schema.d.ts.
import type { components } from './schema'

export type Role = 'ranger' | 'range_officer' | 'protection' | 'admin'
export interface User { id: number; name: string; role: Role }

interface LoginBody { name: string; password: string }
export interface LoginOut { user: User; token: string }
export interface Status {
  /** True once any analysis in this project used the mock models. */
  mock: boolean
  /** True when the real models are configured but their weights are not on this computer. */
  models_missing?: boolean
  pending: number
  user: User & { ui_lang?: string | null }
  /** Not sent by the server yet; the sidebar shows the project's name when it is. */
  project_name?: string | null
}

export type StepName = 'copy' | 'frames' | 'analyse' | 'group'
export type StepState = 'pending' | 'running' | 'done' | 'skipped' | 'problem' | 'failed'
/** `done` and `total` (copy step) count files LOOKED AT, skipped and failed ones included. */
export interface ImportStep { name: StepName; state: StepState; done?: number; total?: number; problems?: number }
export interface ImportSummary {
  copied: number; already_had: number
  /** Files left out: not a photo or video, or a link that was not followed. */
  not_media: number
  problems: number
  /** Copied, but could not be opened for analysis. */
  not_processed: number
  partial: boolean
  new_events: number; events_in_review: number; events_not_fully_analysed: number
  /** Left out for rangers. */
  protection_events?: number
}
/** `error` is internal text that may hold paths: never show it, only look for known codes. */
interface ImportProblem { file: string; state: string; error: string }
export interface ImportJob {
  id: number
  /** 'cancelled' is what Stop leaves behind. */
  state: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  source: string
  camera: string | null
  label: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  error: string | null
  waiting: string | null
  batch_id: number | null
  steps: ImportStep[]
  summary: ImportSummary | null
  problems: ImportProblem[]
  can_retry: boolean
  // Not sent by /api/imports: filled in from GET /api/import/batches/{id} (see mergeStatus in
  // import/data.ts). While that is missing, the page says so or leaves the matter out.
  can_stop?: boolean
  stopping?: boolean
  needs_acknowledgement?: boolean
  second_copy?: SecondCopy
  recheck?: RecheckSummary | null
  /** A second copy or a re-check of this import that is running now. */
  activity?: 'backup' | 'recheck' | null
}
interface Card { path: string; label: string }
export interface CardsOut {
  import_enabled: boolean
  cards: Card[]
}
export interface ImportBody { source: string; camera?: string | null; label?: string | null }

// Review and grid triage

/** How a species label is shown. `common` and `scientific` are null for a label the project does not know. */
export interface LabelView { key: string; common: string | null; scientific: string | null; raw: string }
export type Priority = 'protection' | 'uncertain' | 'normal' | 'low'
export type QueueState = 'pending' | 'skipped' | 'needs_label' | 'decided' | 'second_review' | 'model_empty'
export type EventChip =
  | 'no_images_yet' | 'time_unknown_chip' | 'clock_fallback' | 'partly_analysed' | 'second_review_chip'
export type QueueSort = 'default' | 'careful_first'
export interface QueueRow {
  event_id: number; priority: Priority; start_utc: string | null; camera: string | null
  top: LabelView | null; chips: EventChip[]; thumb_frame_id: number | null
  /** Distinct photos of the event; absent from older servers. */
  photo_count?: number
  /** How the model's answer reads against the project's limits; null when there is no suggestion. */
  confidence_band?: 'confident' | 'careful' | null
}
/** `bbox` is [left, top, width, height] in fractions of the photo. */
export interface Box { detection_id: number; category: string; conf: number; bbox: number[] }
export interface Frame { id: number; t_offset_s: number | null; boxes: Box[] }
/** The classifier behind a suggestion. `name` and `version` are null when the run did not record them. */

export interface SuggestionModel { name: string | null; version: string | null; is_mock: boolean; cached?: boolean }
export interface Suggestion { id: number; rank: number; score: number; label: LabelView; model?: SuggestionModel | null }
export type StandingAction = 'accept' | 'correct' | 'reject' | 'skip' | 'mark_empty' | 'restore_from_archive'
export interface EventDetail {
  id: number; priority: Priority; camera: string | null
  start_utc: string | null; end_utc: string | null
  chips: EventChip[]
  /** True while the event has no photo to judge: only Set aside is possible. */
  blind: boolean
  mode: 'review' | 'second_review'
  frames: Frame[]; suggestions: Suggestion[]
  standing: { id: number; action: StandingAction; labels: string[]; note?: string | null } | null
  next_event_id: number | null
  /** False: this role cannot open every photo of the event, so a decision would be refused. */
  can_decide?: boolean
  /** True: every photo's best box got the same top species. Null: fewer than two photos were classified. */
  frames_agree?: boolean | null
  /** The event's place among those waiting in the same list; null once decided. */
  visit_number?: number | null
  visit_total?: number | null
  /** True while the empty-frame rule marks the event empty and nobody has acted on it. */
  model_empty?: boolean
  /** True while a ranger's "there is an animal" on a rule-empty event stands. */
  put_back?: boolean
}
export type DecisionKind = 'confirm' | 'cant_tell' | 'empty' | 'skip'
export interface DecisionBody {
  kind: DecisionKind; labels: string[]; wrong_ids: number[]
  counts?: Record<string, number>; detection_id?: number
  /** The decision this one replaces (null: none). The server refuses when it is another one by now. */
  expected_action_id: number | null
  note?: string
}
export type TriageKind = 'empty' | 'species'
interface TriageSummary { empty: number; species: Array<{ raw: string; count: number; label: LabelView }> }
export interface TriageSaved { event_id: number; action_id: number }
interface TriageRefused { event_id: number; error: string }

// From the generated schema

type Schemas = components['schemas']
export type HomeOut = Schemas['HomeOut']
export type CameraPoint = Schemas['CameraPoint']
export type Notice = Schemas['Notice']
export type QueueCounts = Schemas['QueueCounts']
export type HistoryItem = Schemas['HistoryItem']
export type HistoryOut = Schemas['HistoryOut']
/** A folder a second copy may go to. `kind` is always 'folder' for now. */
export type BackupTarget = Schemas['SourceOut']
export type SecondCopy = Schemas['SecondCopy']
type RecheckSummary = Schemas['RecheckSummary']
type StartedOut = Schemas['StartedOut']
/** One import as the batch route sees it: progress, second copy, re-check, what is needed next. */
export type ImportStatus = Schemas['ImportStatus']

// Model checks
export type ModelRole = 'detector' | 'classifier'
export interface ModelName { id: number; name: string; version: string }
export interface ModelInUse {
  role: ModelRole
  /** 'registered': switched on in the registry; the rest is what vanam.toml names. */
  kind: 'mock' | 'stock' | 'package' | 'registered' | 'unknown'
  candidate: ModelName | null
  previous: ModelName | null
  activated_at: string | null
  activated_by: string | null
  /** Stock models only: whether a place for the weights is set. */
  weights_configured: boolean | null
  last_run: { name: string; version: string | null; is_mock: boolean; at: string | null } | null
}
export interface ComparisonResult {
  events: number; matched: number; ci95: [number, number]
  labelled_events: number; labelled_events_missed: number
}
export interface ModelComparison {
  id: number; at: string | null; test_set: string
  passed: boolean; withdrawn: boolean; trusted: boolean
  baseline: ModelName | null
  targets: { min_match: number; max_drop: number }
  baseline_result: ComparisonResult
  candidate_result: ComparisonResult
  per_label: Array<{ label: string; found: number; missed: number; extra: number }>
}
export interface CandidateModel extends ModelName {
  role: ModelRole; active: boolean; licence_reviewed: boolean; registered_at: string | null
  evaluation: ModelComparison | null
  /** Why it cannot be activated now; empty when an admin may try. */
  blockers: string[]
}
export type Calibration = { state: 'none' | 'unreadable' } | {
  state: 'ok'; limit: number; model: string; version: string; approved_by: string; approved_at: string | null
  sample_size: number; sample_misses: number; ci95: [number, number] | null
}
export interface TimingRecord {
  at: string | null; is_mock: boolean; images: number; crops: number; platform: string
  load_seconds: number; detect_seconds: number; classify_seconds: number
  detect_errors: number; classify_errors: number; detector: string; classifier: string
}
export interface ModelChecksOut {
  in_use: ModelInUse[]
  test_events: number
  candidates: CandidateModel[]
  calibration: Calibration
  benchmarks: TimingRecord[]
  benchmarks_unreadable: number
  /** null: not set in vanam.toml. Shown as "Not configured", never filled in. */
  settings: {
    event_gap_seconds: number | null; split_buffer_hours: number | null
    split_test_frozen: number | null; split_calibration: number | null
    classify_min_conf: number | null; archive_empty_max_conf: number | null
    placeholders_accepted: boolean
  }
}
interface ActiveModelOut { role: ModelRole; active_candidate_id: number }

// Visits (src/vanam/web/api/visits.py)
interface VisitsJob {
  id: number; state: ImportJob['state']
  /** The step that is running or failed. */
  step: StepName | null
  waiting: boolean
}
export interface VisitsBatch {
  id: number; label: string | null; camera: string | null; started_at: string; status: string
  files: number
  /** Only the visits this role may see. */
  visits: number
  videos_waiting: number
  needs_prepare: boolean
  /** Why "Prepare visits" cannot start now; null when it can. */
  blocked: 'running' | 'copy_unfinished' | 'nothing_to_prepare' | 'settings_missing' | null
  job: VisitsJob | null
}
export interface VisitsBatchesOut {
  /** `missing` names settings of vanam.toml that have no value; there is no default for them. */
  settings: { missing: string[]; country: string; admin1: string | null }
  video: { ready: boolean; reason: 'ffmpeg_missing' | 'interval_missing' | null }
  batches: VisitsBatch[]
}
type DetectionCategory = 'animal' | 'person' | 'vehicle'
/** x, y, width and height as parts (0 to 1) of the picture. */
export type Bbox = [number, number, number, number]
export interface VisitSuggestion {
  id: number; score: number; rule: string
  label: { key: string; common: string | null; scientific: string | null; raw: string }
}
/** `viewable: false`: this role may not open the photo (yet). Asking for it would be a 404. */
interface VisitFrame { frame_id: number; viewable: boolean; label_score: number | null }
export interface VisitRow {
  event_id: number; number: number; camera: string | null
  start_local: string | null; time_unknown: boolean; time_estimated: boolean
  review_state: string; photos: number; videos: number
  /** Photos and pictures from videos no model has looked at; an unread video counts as one. */
  unchecked: number
  animal: boolean; no_animal: boolean; uncertain: boolean
  suggestions: VisitSuggestion[]
  /** The first few only. */
  frames: VisitFrame[]
  best: { frame_id: number; viewable: boolean; category: DetectionCategory; score: number; bbox: Bbox | null } | null
  /** Left out for rangers. */
  has_person?: boolean; has_vehicle?: boolean
}
export type VisitsShow = 'all' | 'detected' | 'suggested'
export interface VisitsOut {
  batch_id: number
  /** Visits that match `show`; the summary is always over all of them. */
  total: number
  summary: {
    visits: number; files: number; animal: number; no_animal: number; unchecked: number; suggested: number
    person?: number; vehicle?: number
  }
  gap_seconds: number | null
  models: { detector: string | null; classifier: string | null; mock: boolean }
  rows: VisitRow[]
}
interface VisitDetail {
  event_id: number
  frames: Array<{
    frame_id: number; viewable: boolean; t_offset_s: number | null
    boxes: Array<{ category: DetectionCategory; score: number; bbox: Bbox }>
  }>
}
// Archive (D-090 to D-095)
export interface ArchiveRow {
  event_id: number; start_utc: string | null; camera: string | null; chips: string[]
  thumb_frame_id: number | null; frame_ids: number[]
}
interface CandidatesOut {
  total: number; rows: ArchiveRow[]
  /** Left out: events whose photos are not all analysed. */
  not_fully_analysed: number
  /** Left out for rangers: no real model has checked the photos yet, so they cannot be opened. */
  photos_not_checked: number
}
export interface ArchivedRow extends ArchiveRow {
  archive_id: number | null; archived_at: string | null; archived_by: string | null
  /** False when `vanam archive --apply` archived it; then an officer has to restore it. */
  manual: boolean
  can_restore: boolean
}
interface ArchiveSettings {
  /** Null: not configured. There is no default. */
  audit_sample_photos: number | null
  miss_rate_limit: number | null
}
interface ArchivePolicy extends ArchiveSettings { state: 'off' }
export type AuditResult = 'empty_confirmed' | 'animal_found' | 'person_found' | 'vehicle_found'
export interface AuditSample {
  id: number; drawn_at: string; population: number; drawn: number; answered: number; mock: boolean
  /** Null until every drawn photo has an answer. */
  counts: Record<AuditResult, number> | null
  found: number | null
  interval: { low: number; high: number } | null
  /** Null: no limit configured, or not finished. True only when the whole interval is within it. */
  limit_shown_met: boolean | null
}
export interface AuditItem { id: number; frame_id: number; event_id: number | null; archived_by_you: boolean }
export interface AuditOut extends ArchiveSettings {
  not_drawn_yet: number; samples: AuditSample[]; todo: AuditItem[]
}
export interface ArchiveRef { event_id: number; archive_id: number }
interface PageQuery { limit?: number; offset?: number }

// Reports
export type ReportKind = 'range' | 'camtrap'
/** One line of the range report. `count` is a number of detection events. */
export interface ReportRow { camera: string; section: string; label: string; source: string; count: number }
interface ReportCommon { checklist: string[]; valid: boolean }
export interface RangeSummary extends ReportCommon {
  kind: 'range'
  rows: ReportRow[]
  archived: number; restored: number; gap_seconds: number
  models: Array<{ run: number; models: string; mock: boolean }>
}
export interface CamtrapSummary extends ReportCommon {
  kind: 'camtrap'
  /** Rows in each table. */
  tables: { deployments: number; media: number; observations: number }
  validation_errors: string[]
}
export type ReportSummary = RangeSummary | CamtrapSummary
export interface ReportFile { name: string; size: number }
interface SavedFields { id: string; created_at: string; by: string; files: ReportFile[] }
export type SavedReport = ReportSummary & SavedFields
export interface ReportListItem extends SavedFields { kind: ReportKind; valid: boolean; checklist_count: number }

// The routes the app calls

export interface GetRoutes {
  '/api/archive/candidates': { query: PageQuery; res: CandidatesOut }
  '/api/archive/events': { query: PageQuery; res: { total: number; rows: ArchivedRow[] } }
  '/api/archive/policy': { res: ArchivePolicy }
  '/api/archive/audit': { res: AuditOut }
  '/api/status': { res: Status }
  '/api/imports/cards': { res: CardsOut }
  '/api/imports': { res: { jobs: ImportJob[] } }
  '/api/imports/{job_id}': { params: { job_id: number }; res: ImportJob }
  '/api/queue': {
    query: { state?: QueueState; camera?: string | null; limit?: number; offset?: number; sort?: QueueSort }; res: QueueRow[]
  }
  '/api/queue/cameras': { res: string[] }
  '/api/queue/counts': { query: { camera?: string | null }; res: QueueCounts }
  '/api/events/{event_id}/history': { params: { event_id: number }; res: HistoryOut }
  '/api/events/{event_id}': {
    params: { event_id: number }; query: { mode?: EventDetail['mode']; camera?: string | null }; res: EventDetail
  }
  '/api/species': { query: { q?: string; limit?: number }; res: LabelView[] }
  '/api/triage': { res: TriageSummary }
  '/api/triage/events': {
    query: { kind: TriageKind; label?: string | null; limit?: number }; res: { total: number; rows: QueueRow[] }
  }
  '/api/home': { query: { week?: string | null }; res: HomeOut }
  '/api/notices': { res: Notice[] }
  '/api/model-checks': { res: ModelChecksOut }
  '/api/import/backup-targets': { res: BackupTarget[] }
  '/api/import/batches/{batch_id}': { params: { batch_id: number }; res: ImportStatus }
  '/api/visits/batches': { res: VisitsBatchesOut }
  '/api/visits': { query: { batch_id: number; limit?: number; offset?: number; show?: VisitsShow }; res: VisitsOut }
  '/api/visits/{event_id}': { params: { event_id: number }; res: VisitDetail }
  '/api/reports': { res: { reports: ReportListItem[] } }
  '/api/reports/preview': { query: { kind?: ReportKind }; res: ReportSummary }
  '/api/reports/{report_id}': { params: { report_id: string }; res: SavedReport }
}
export interface PostRoutes {
  '/api/archive/events': { body: { event_ids: number[] }; res: { archived: ArchiveRef[] } }
  '/api/archive/restore': {
    body: { items: ArchiveRef[] }
    res: { restored: number[]; refused: { event_id: number; error: string }[] }
  }
  '/api/archive/audit': { res: AuditOut }
  '/api/archive/audit/{decision_id}/result': {
    params: { decision_id: number }; body: { result: AuditResult }; res: AuditOut
  }
  '/api/visits/batches/{batch_id}/prepare': { params: { batch_id: number }; res: { job_id: number } }
  '/api/login': { body: LoginBody; res: LoginOut }
  '/api/logout': { res: undefined }
  '/api/imports': { body: ImportBody; res: { job: ImportJob; created: boolean } }
  '/api/imports/{job_id}/retry': { params: { job_id: number }; res: ImportJob }
  '/api/events/{event_id}/decision': {
    params: { event_id: number }; query: { camera?: string | null }; body: DecisionBody
    res: { action_id: number; next_event_id: number | null }
  }
  '/api/events/{event_id}/put-back': { params: { event_id: number }; res: { event_id: number } }
  '/api/events/{event_id}/put-back/undo': { params: { event_id: number }; res: { event_id: number } }
  '/api/events/{event_id}/undo': { params: { event_id: number }; body: { action_id: number }; res: { action_id: number } }
  '/api/events/{event_id}/second-review': {
    params: { event_id: number }; body: { labels: string[] }; res: { agrees: boolean; next_event_id: number | null }
  }
  '/api/triage/decide': {
    body: { kind: TriageKind; label?: string; event_ids: number[] }
    res: { saved: TriageSaved[]; refused: TriageRefused[] }
  }
  '/api/triage/undo': { body: { actions: TriageSaved[] }; res: { undone: number[]; refused: TriageRefused[] } }
  '/api/import/stop': { res: StartedOut }
  '/api/import/batches/{batch_id}/recheck': { params: { batch_id: number }; res: StartedOut }
  '/api/import/batches/{batch_id}/backup': { params: { batch_id: number }; body: { backup_id: string }; res: StartedOut }
  '/api/import/batches/{batch_id}/acknowledge': { params: { batch_id: number }; body: { reason: string }; res: ImportStatus }
  '/api/model-checks/candidates/{candidate_id}/activate': {
    params: { candidate_id: number }; body: { evaluation_id: number }; res: ActiveModelOut
  }
  '/api/model-checks/rollback': { body: { role: ModelRole; active_candidate_id: number }; res: ActiveModelOut }
  '/api/reports': { body: { kind: ReportKind }; res: SavedReport }
}
/** GET routes that answer with a file, not JSON. */
export interface FileRoutes {
  '/api/reports/{report_id}/files/{name}': { params: { report_id: string; name: string } }
}

// Typed fixtures for the import tests: what main's import routes answer.
import type { BackupTarget, CardsOut, ImportJob, ImportStep, ImportSummary, StepName, StepState } from '../api/types'

export const CARD = { path: 'D:\\cards\\CARD_A', label: 'CARD_A' }
export const CARD_B = { path: 'D:\\cards\\CARD_B', label: 'CARD_B' }
export const CARDS: CardsOut = { import_enabled: true, cards: [CARD, CARD_B] }
export const DISK: BackupTarget = { id: 'bk-1', label: 'Backup disk', display_path: 'F:\\', kind: 'removable' }

const NAMES: StepName[] = ['copy', 'frames', 'analyse', 'group']
/** Steps by state, in order; `copy` adds its counts. */
export const steps = (states: StepState[], copy: Partial<ImportStep> = {}): ImportStep[] =>
  NAMES.map((name, i) => ({ name, state: states[i] ?? 'pending', ...(name === 'copy' ? copy : {}) }))
export const summary = (over: Partial<ImportSummary> = {}): ImportSummary => ({
  copied: 0, already_had: 0, not_media: 0, problems: 0, not_processed: 0, partial: false,
  new_events: 0, events_in_review: 0, events_not_fully_analysed: 0, ...over,
})
export const QUEUED: ImportJob = {
  id: 5, state: 'queued', source: CARD.path, camera: 'C01', label: 'visit 3',
  created_at: '2027-01-02T10:00:00+00:00', started_at: null, finished_at: null, error: null,
  waiting: null, batch_id: null, steps: steps([]), summary: null, problems: [], can_retry: false,
}
export const job = (over: Partial<ImportJob>): ImportJob => ({ ...QUEUED, ...over })
export const RUNNING = job({
  state: 'running', started_at: '2027-01-02T10:00:01+00:00', batch_id: 15,
  steps: steps(['running'], { done: 30, total: 120 }),
})
export const COMPLETE = job({
  state: 'done', started_at: '2027-01-02T10:00:01+00:00', finished_at: '2027-01-02T10:09:00+00:00', batch_id: 15,
  steps: steps(['done', 'skipped', 'done', 'done'], { done: 120, total: 120, problems: 0 }),
  summary: summary({ copied: 120, new_events: 9 }),
})
export const PARTIAL = job({
  id: 6, state: 'done', finished_at: '2027-01-02T10:09:00+00:00', batch_id: 16,
  steps: steps(['problem', 'skipped', 'done', 'done'], { done: 10, total: 10, problems: 2 }),
  summary: summary({ copied: 8, problems: 2, partial: true }), can_retry: true,
  problems: [
    { file: 'DCIM/100/IMG_0007.JPG', state: 'hash_mismatch', error: '' },
    { file: 'DCIM/100/IMG_0008.JPG', state: 'source_unreadable', error: 'source_unreadable (PermissionError)' },
  ],
})
export const FAILED = job({
  id: 7, state: 'failed', finished_at: '2027-01-02T10:09:00+00:00', can_retry: true,
  error: 'The card or folder D:\\secret\\card is not available.', steps: steps(['failed']),
})

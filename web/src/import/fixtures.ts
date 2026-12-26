// Typed fixtures for the import tests (shapes come from the generated schema).
import type { components } from '../api/schema'

type S = components['schemas']

export const NONE: S['ImportStatus'] = {
  batch_id: null, status: 'none', kind: null, phase: null, stopping: false, counts_by_state: {},
  done: 0, total: 0, scanning: false, found_so_far: 0, current_file: null, problems: [],
  problems_total: 0, second_copy: { verified: 0, total: 0, target_label: null, skipped_reason: null },
  cross_camera: [], time_quality: { counts: {} }, needs_acknowledgement: false, recheck: null,
  empty: false, source_label: null, camera: null, started_at: null, finished_at: null,
  last_error_code: null,
}
export const status = (over: Partial<S['ImportStatus']>): S['ImportStatus'] => ({ ...NONE, ...over })

export const SD: S['SourceOut'] = { id: 'src-1', label: 'CARD_A', display_path: 'E:\\', kind: 'removable' }
export const FOLDER: S['SourceOut'] = { id: 'src-2', label: 'Copied cards', display_path: 'D:\\cards', kind: 'folder' }
export const DISK: S['SourceOut'] = { id: 'bk-1', label: 'Backup disk', display_path: 'F:\\', kind: 'removable' }

export const OPTIONS: S['ImportOptions'] = {
  cameras: [{ code: 'C01', name: 'Waterhole' }, { code: 'C02', name: null }],
  sources: [SD, FOLDER], backup_targets: [DISK],
  settings: { timezone: 'Asia/Kolkata', session_idle_minutes: 30, session_max_hours: null, project_name: 'Demo Reserve',
    roots_configured: true, project_folder: 'D:\\vanam\\demo', visit_gap_minutes: null, video_handling: null, species_list: null },
  running: false, can_start: true, can_acknowledge: false,
}
export const options = (over: Partial<S['ImportOptions']> = {}): S['ImportOptions'] => ({ ...OPTIONS, ...over })

export const RUNNING = status({
  batch_id: 5, status: 'running', kind: 'import', phase: 'copying', done: 30, total: 120,
  counts_by_state: { copied_verified: 30, pending: 90 }, current_file: 'IMG_0031.JPG',
  source_label: 'visit 3', source_id: 'src-1', camera: 'C01', started_at: '2027-01-02T10:00:00Z',
})
export const COMPLETE = status({
  batch_id: 5, status: 'complete', kind: 'import', phase: 'done', done: 120, total: 120,
  counts_by_state: { copied_verified: 120 }, source_label: 'CARD_A', camera: 'C01',
  second_copy: { verified: 120, total: 120, target_label: 'Backup disk', skipped_reason: null },
  started_at: '2027-01-02T10:00:00Z', finished_at: '2027-01-02T10:09:00Z',
})
export const PARTIAL = status({
  batch_id: 6, status: 'partial', kind: 'import', phase: 'done', done: 8, total: 10,
  counts_by_state: { copied_verified: 8, hash_mismatch: 1, skipped_type: 1 },
  problems: [
    { state: 'hash_mismatch', code: 'hash_mismatch', relpath: 'DCIM/100/IMG_0007.JPG' },
    { state: 'skipped_type', code: 'link_not_followed', relpath: 'DCIM/100/LINK.JPG' },
  ],
  problems_total: 2, needs_acknowledgement: true, source_label: 'CARD_A', camera: 'C01', source_id: 'src-1',
})
export const batchRow = (over: Partial<S['BatchRow']> = {}): S['BatchRow'] => ({
  id: 5, status: 'complete', camera: 'C01', label: null, source_label: 'CARD_A',
  counts_by_state: { copied_verified: 120 }, done: 120, total: 120,
  second_copy: { verified: 0, total: 120, target_label: null, skipped_reason: null },
  needs_acknowledgement: false, started_at: '2027-01-02T10:00:00Z', finished_at: '2027-01-02T10:09:00Z',
  ...over,
})
export const NO_BATCHES: S['BatchesOut'] = { items: [], has_more: false }

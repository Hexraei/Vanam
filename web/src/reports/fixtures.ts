import type { CamtrapSummary, RangeSummary, ReportListItem, SavedReport } from '../api/types'

export const RANGE_ID = 'range-20261226T101112-123456'
export const CAMTRAP_ID = 'camtrap-20261225T101112-123456'
export const NOTE = 'import 2 (card 2) is partial and not acknowledged: 1 event(s) with its photos are left out.'

const row = (section: string, label: string, source: string, count: number, camera = 'C1') =>
  ({ camera, section, label, source, count })
export const RANGE: RangeSummary = {
  kind: 'range', valid: true, checklist: [NOTE], archived: 4, restored: 1, gap_seconds: 300,
  rows: [
    row('detection events by label', 'Sambar', 'human', 3),
    row('detection events by label', 'Gaur', 'machine', 2),
    row('detection events by label', 'Sambar', 'machine', 1, 'C2'),
    row('events marked empty', '-', 'human', 5), row('events marked empty', '-', 'human', 6, 'C2'),
    row('person/vehicle events', 'person', '-', 7), row('person/vehicle events', 'vehicle', '-', 8),
  ],
  models: [{ run: 1, models: 'detector Stock 1.0', mock: false }],
}
export const CAMTRAP: CamtrapSummary = {
  kind: 'camtrap', valid: true, checklist: [NOTE], validation_errors: [],
  tables: { deployments: 1, media: 9, observations: 5 },
}
const files = (...names: string[]) => names.map((name) => ({ name, size: 2048 }))
export const SAVED_RANGE: SavedReport = {
  ...RANGE, id: RANGE_ID, created_at: '2026-12-26T10:11:12+00:00', by: 'Oviya',
  files: files('range_report.html', 'range_report.csv'),
}
export const SAVED_CAMTRAP: SavedReport = {
  ...CAMTRAP, id: CAMTRAP_ID, created_at: '2026-12-25T10:11:12+00:00', by: 'Oviya',
  files: files('datapackage.json', 'deployments.csv', 'media.csv', 'observations.csv'),
}
export const listItem = ({ id, kind, created_at, by, files: f, valid, checklist }: SavedReport): ReportListItem =>
  ({ id, kind, created_at, by, files: f, valid, checklist_count: checklist.length })

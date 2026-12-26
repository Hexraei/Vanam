import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ArchivedRow, ArchiveRow, AuditOut, AuditSample, Role } from '../api/types'
import en from '../i18n/en.json'
import { t } from '../i18n'
import { SESSION, apiError, currentPath, json, mockBackend, refusal, renderApp, type Handler } from '../test/harness'
import { highPercent, lowPercent } from './data'

afterEach(() => vi.unstubAllGlobals())

const PAGE = '?limit=60&offset=0'
const row = (id: number, frames = [id * 10]): ArchiveRow => ({
  event_id: id, start_utc: '2026-02-01T09:27:00+00:00', camera: 'C1', chips: [], thumb_frame_id: frames[0], frame_ids: frames,
})
const archived = (id: number, over: Partial<ArchivedRow> = {}): ArchivedRow => ({
  ...row(id), archive_id: id + 100, archived_at: '2026-02-02T09:00:00+00:00', archived_by: 'Asha', manual: true,
  can_restore: true, ...over,
})
const sample = (over: Partial<AuditSample> = {}): AuditSample => ({
  id: 1, drawn_at: '2026-02-03T09:00:00+00:00', population: 412, drawn: 2, answered: 0, mock: false, counts: null,
  found: null, interval: null, limit_shown_met: null, ...over,
})
const item = (id: number) => ({ id, frame_id: id * 10, event_id: id, archived_by_you: false })
const audit = (over: Partial<AuditOut> = {}): AuditOut => ({
  audit_sample_photos: 50, miss_rate_limit: null, not_drawn_yet: 410, samples: [], todo: [], ...over,
})
const candidates = (rows: ArchiveRow[], over = {}) =>
  ({ total: rows.length, rows, not_fully_analysed: 0, photos_not_checked: 0, ...over })

function setup(path: string, routes: Record<string, Handler>, role: Role = 'range_officer', mock = false) {
  const b = mockBackend({
    'GET /api/status': () => json(200, { ...SESSION, mock, user: { ...SESSION.user, role } }),
    [`GET /api/archive/candidates${PAGE}`]: () => json(200, candidates([row(1), row(2, [20, 21])])),
    ...routes,
  })
  renderApp([path])
  return b
}
const bodies = (b: ReturnType<typeof setup>, url: string) => b.fetch.mock.calls
  .filter((c) => c[0] === url && c[1]?.method === 'POST').map((c) => JSON.parse(String(c[1]?.body ?? 'null')))
const box = (id: number) => screen.findByRole('checkbox', { name: t('archive.select', { id }) })
/** jsdom loads no pictures: say that one arrived. */
function loadPhotos() {
  document.querySelectorAll('.archive img[src^="/api/frames/"]').forEach((i) => fireEvent.load(i))
}

describe('possible empties', () => {
  it('an event can be selected only after its photo has loaded', async () => {
    setup('/archive', {})
    expect(await box(1)).toBeDisabled()
    fireEvent.error(document.querySelector('img[src="/api/frames/10/thumb"]')!)
    loadPhotos()
    expect(await box(1)).toBeDisabled()
    expect(screen.getByText(t('archive.photo_failed'))).toBeInTheDocument()
    expect(await box(2)).toBeEnabled()
  })

  it('archives the selection, and U undoes exactly that', async () => {
    const b = setup('/archive', {
      'POST /api/archive/events': () => json(200, { archived: [{ event_id: 2, archive_id: 77 }] }),
      'POST /api/archive/restore': () => json(200, { restored: [2], refused: [] }),
    })
    const button = await screen.findByRole('button', { name: t('archive.archive_button') })
    expect(button).toBeDisabled()
    await box(2)
    loadPhotos()
    await userEvent.click(await box(2))
    await userEvent.click(button)
    expect(await screen.findByText('1 detection event archived.')).toBeInTheDocument()
    expect(bodies(b, '/api/archive/events')).toEqual([{ event_ids: [2] }])
    fireEvent.keyDown(document.body, { key: 'u', ctrlKey: true })
    fireEvent.keyDown(document.body, { key: 'u' })
    expect(await screen.findByText('Undone. 1 detection event is back in review.')).toBeInTheDocument()
    expect(bodies(b, '/api/archive/restore')).toEqual([{ items: [{ event_id: 2, archive_id: 77 }] }])
    fireEvent.keyDown(document.body, { key: 'u' })
    expect(bodies(b, '/api/archive/restore')).toHaveLength(1)
  })

  it('when something changed: says nothing was archived and drops the ticks', async () => {
    setup('/archive', { 'POST /api/archive/events': () => apiError(409, 'candidates_changed') })
    await box(1)
    loadPhotos()
    await userEvent.click(await box(1))
    await userEvent.click(screen.getByRole('button', { name: t('archive.archive_button') }))
    expect(await screen.findByRole('alert')).toHaveTextContent(t('archive.err_changed'))
    expect(await box(1)).not.toBeChecked()
    expect(screen.queryByRole('button', { name: new RegExp(t('archive.undo')) })).toBeNull()
  })

  it('the full view shows every photo and keeps the selection', async () => {
    setup('/archive', {})
    await userEvent.click(await screen.findByRole('button', { name: t('archive.open_full', { id: 2 }) }))
    expect(screen.getByRole('heading', { name: t('archive.event', { id: 2 }) })).toHaveFocus()
    expect(screen.getAllByRole('img').map((i) => i.getAttribute('src'))).toEqual(['/api/frames/20', '/api/frames/21'])
    const select = screen.getByRole('button', { name: t('archive.full_select') })
    expect(select).toBeDisabled()
    loadPhotos()
    await userEvent.click(select)
    await userEvent.click(screen.getByRole('button', { name: t('archive.full_back') }))
    expect(await box(2)).toBeChecked()
  })

  it('protection can look but not archive; rangers get no audit link', async () => {
    setup('/archive', {}, 'protection')
    expect(await screen.findByText(t('archive.read_only'))).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(screen.queryByRole('button', { name: t('archive.archive_button') })).toBeNull()
    expect(screen.queryByRole('link', { name: new RegExp(t('archive.audit_link')) })).toBeNull()
  })

  it('says what was left out, that the archive proves nothing, and what a mock run means', async () => {
    setup('/archive', { [`GET /api/archive/candidates${PAGE}`]: () => json(200,
      candidates([], { not_fully_analysed: 1, photos_not_checked: 3 })) }, 'ranger', true)
    expect(await screen.findByText(t('archive.none'))).toBeInTheDocument()
    expect(screen.getByText(en['archive.left_out_partly_one'].replace('{n}', '1'))).toBeInTheDocument()
    expect(screen.getByText(en['archive.left_out_unchecked_other'].replace('{n}', '3'))).toBeInTheDocument()
    expect(screen.getByText(t('archive.manual_hint'))).toHaveTextContent('does not say that an event is empty')
    expect(screen.getByText(t('archive.mock_note'))).toBeInTheDocument()
  })

  it('a failed load offers another try', async () => {
    let ok = false
    setup('/archive', { [`GET /api/archive/candidates${PAGE}`]: () =>
      (ok ? json(200, candidates([row(1)])) : refusal(400, 'x')) })
    const again = await screen.findByRole('button', { name: t('archive.retry') }, { timeout: 5000 })
    ok = true
    await userEvent.click(again)
    expect(await box(1)).toBeInTheDocument()
  })
})

describe('archive list', () => {
  const list = (rows: ArchivedRow[]) => ({ [`GET /api/archive/events${PAGE}`]: () => json(200, { total: rows.length, rows }) })

  it('says who archived, and restores with the archive action it shows', async () => {
    const b = setup('/archive/list', {
      ...list([archived(5), archived(6, { manual: false, archived_by: null, can_restore: false })]),
      'POST /api/archive/restore': () => json(200, { restored: [5], refused: [] }),
    }, 'ranger')
    expect(await screen.findByText(/^Archived by Asha/)).toBeInTheDocument()
    expect(screen.getByText(t('archive.restore_officer'))).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Restore/ })).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: t('archive.restore_label', { id: 5 }) }))
    expect(await screen.findByText(t('archive.restored', { id: 5 }))).toBeInTheDocument()
    expect(bodies(b, '/api/archive/restore')).toEqual([{ items: [{ event_id: 5, archive_id: 105 }] }])
  })

  it('a refused restore is not reported as done', async () => {
    setup('/archive/list', { ...list([archived(5)]),
      'POST /api/archive/restore': () => json(200, { restored: [], refused: [{ event_id: 5, error: 'x' }] }) })
    await userEvent.click(await screen.findByRole('button', { name: t('archive.restore_label', { id: 5 }) }))
    expect(await screen.findByText(t('archive.restore_refused', { id: 5 }))).toBeInTheDocument()
  })
})

describe('random audit', () => {
  const at = '/archive/audit'
  const get = (a: AuditOut) => ({ 'GET /api/archive/audit': () => json(200, a) })
  const pressed = (name: RegExp) => screen.getByRole('button', { name }).getAttribute('aria-pressed')

  it('a ranger is told who runs it and no audit data is asked for', async () => {
    const b = setup(at, {}, 'ranger')
    expect(await screen.findByText(t('archive.audit_role'))).toBeInTheDocument()
    expect(b.paths()).not.toContain('/api/archive/audit')
  })

  it('an unset sample size is named and nothing can be drawn', async () => {
    setup(at, get(audit({ audit_sample_photos: null })))
    expect(await screen.findByText(t('archive.draw_size_unset'))).toHaveTextContent('not configured')
    expect(screen.getByRole('button', { name: t('archive.draw_button') })).toBeDisabled()
  })

  it('keys choose, U clears, and nothing is saved before Save', async () => {
    const start = audit({ samples: [sample()], todo: [item(1), item(2)] })
    const after = audit({ samples: [sample({ answered: 1 })], todo: [item(2)] })
    let now = start
    const b = setup(at, {
      'GET /api/archive/audit': () => json(200, now),
      'POST /api/archive/audit/1/result': () => { now = after; return json(200, after) },
    })
    await screen.findByRole('heading', { name: t('archive.audit_question') })
    fireEvent.keyDown(document.body, { key: 'e' })
    expect(pressed(/Nothing visible/)).toBe('false') // the photo is not on screen yet
    loadPhotos()
    fireEvent.keyDown(document.body, { key: 'e' })
    expect(pressed(/Nothing visible/)).toBe('true')
    expect(screen.getByRole('button', { name: t('archive.audit_save_keep') })).toHaveFocus()
    fireEvent.keyDown(document.body, { key: 'u' })
    expect(pressed(/Nothing visible/)).toBe('false')
    fireEvent.keyDown(document.body, { key: 'r' })
    expect(screen.getByRole('button', { name: t('archive.audit_save_restore') })).toBeDisabled()
    fireEvent.keyDown(document.body, { key: 'p' })
    expect(bodies(b, '/api/archive/audit/1/result')).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: t('archive.audit_save_restore') }))
    expect(await screen.findByText(t('archive.audit_restored_people'))).toBeInTheDocument()
    expect(document.querySelector('.archive-hare')).toBeNull() // no hare next to a person
    expect(bodies(b, '/api/archive/audit/1/result')).toEqual([{ result: 'person_found' }])
    await userEvent.click(screen.getByRole('button', { name: t('archive.audit_next') }))
    expect(await screen.findByAltText(t('archive.audit_alt'))).toHaveAttribute('src', '/api/frames/20')
  })

  it('"decide later" moves on without saving anything', async () => {
    const b = setup(at, get(audit({ samples: [sample()], todo: [item(1), item(2)] })))
    const later = () => screen.findByRole('button', { name: t('archive.audit_later') })
    const src = () => screen.getByAltText(t('archive.audit_alt')).getAttribute('src')
    await userEvent.click(await later())
    expect(src()).toBe('/api/frames/20')
    await userEvent.click(await later())
    expect(src()).toBe('/api/frames/10')
    expect(b.fetch.mock.calls.filter((c) => c[1]?.method === 'POST')).toEqual([])
  })

  it('an unfinished sample shows progress and no rate', async () => {
    setup(at, get(audit({ samples: [sample({ answered: 1 })], todo: [item(2)] })))
    expect(await screen.findByText('1 of 2 photos answered. A result is shown when all are answered.')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/interval|%/)
  })

  const done = (over: Partial<AuditSample>) =>
    sample({ drawn: 50, answered: 50, found: 0, interval: { low: 0, high: 0.07112 }, ...over })

  it('a finished sample shows the interval, rounded outwards, and its scope', async () => {
    setup(at, get(audit({ samples: [done({})] })))
    expect(await screen.findByText(/^Exact 95% interval .*: 0% to 7\.2%\.$/)).toBeInTheDocument()
    expect(screen.getByText(t('archive.result_scope'))).toBeInTheDocument()
    expect(screen.getByText(t('archive.result_no_limit'))).toBeInTheDocument()
  })

  it.each([[false, 'archive.result_limit_not'], [true, 'archive.result_limit_met']] as const)(
    'limit shown met: %s', async (met, key) => {
      setup(at, get(audit({ miss_rate_limit: 0.005, samples: [done({ limit_shown_met: met, mock: !met })] })))
      expect(await screen.findByText(t(key, { limit: '0.5' }))).toBeInTheDocument()
      expect(screen.queryAllByText(t('archive.result_mock'))).toHaveLength(met ? 0 : 1)
    })
})

describe('policy page', () => {
  it('is off, shows open values as not configured, and has no control', async () => {
    setup('/archive/policy', { 'GET /api/archive/policy': () =>
      json(200, { state: 'off', audit_sample_photos: null, miss_rate_limit: null }) }, 'admin')
    expect(await screen.findByText(t('archive.off'))).toBeInTheDocument()
    expect(screen.getAllByText(t('archive.policy_unset'))).toHaveLength(2)
    expect(screen.getAllByText(t('archive.policy_later'))).toHaveLength(2)
    const main = within(screen.getByRole('main'))
    for (const role of ['button', 'checkbox', 'radio', 'switch', 'textbox', 'combobox']) {
      expect(main.queryAllByRole(role), role).toEqual([])
    }
  })

  it('an unknown archive address leads to the archive', async () => {
    setup('/archive/nope', {})
    await waitFor(() => expect(currentPath()).toBe('/archive'))
  })
})

describe('wording', () => {
  const copy = Object.entries(en).filter(([k]) => k.startsWith('archive.'))
  it('speaks of detection events, never visits, and claims nothing', () => {
    expect(copy.length).toBeGreaterThan(50)
    for (const [k, v] of copy) expect(v, k).not.toMatch(/\bvisits?\b|confirmed empty|probabilit/i)
  })
  it('rounds an interval outwards', () => {
    expect([lowPercent(0.0119), highPercent(0.0111), lowPercent(0), highPercent(1)]).toEqual(['1.1', '1.2', '0', '100'])
  })
})

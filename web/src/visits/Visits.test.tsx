import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Role, VisitRow, VisitsBatch, VisitsBatchesOut, VisitsOut } from '../api/types'
import { t } from '../i18n'
import { SESSION, SIGNED_OUT, apiError, json, mockBackend, renderApp, type Handler } from '../test/harness'
import { POLL_MS } from './data'
import { cornersPath } from './Photo'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

const batch = (over: Partial<VisitsBatch> = {}): VisitsBatch => ({
  id: 4, label: 'CARD_A', camera: 'C01', started_at: '2026-03-02T04:00:00Z', status: 'complete', files: 8, visits: 2,
  videos_waiting: 0, needs_prepare: false, blocked: 'nothing_to_prepare', job: null, ...over,
})
const READY = batch({ visits: 0, needs_prepare: true, blocked: null })
const info = (batches: VisitsBatch[], over: Partial<VisitsBatchesOut> = {}): VisitsBatchesOut => ({
  settings: { missing: [], country: 'IND', admin1: 'TN' }, video: { ready: true, reason: null }, batches, ...over,
})
const visit = (over: Partial<VisitRow> = {}): VisitRow => ({
  event_id: 40, number: 1, camera: 'C01', start_local: '2026-03-02T06:12:13+05:30', time_unknown: false,
  time_estimated: false, review_state: 'pending', photos: 3, videos: 0, unchecked: 0, animal: true, no_animal: false,
  uncertain: false,
  suggestions: [{ id: 1, score: 1.234, rule: 'fuse_v1', label: { key: 'chital', common: 'chital', scientific: 'Axis axis', raw: 'x' } }],
  frames: [{ frame_id: 1, viewable: true, label_score: 0.8 }, { frame_id: 2, viewable: true, label_score: null }],
  best: { frame_id: 1, viewable: true, category: 'animal', score: 0.913, bbox: [0.1, 0.2, 0.5, 0.5] }, ...over,
})
const SECOND = visit({ event_id: 41, number: 2, photos: 1, animal: false, no_animal: true, suggestions: [], best: null,
  frames: [{ frame_id: 5, viewable: false, label_score: null }] })
const list = (rows: VisitRow[], over: Partial<VisitsOut> = {}): VisitsOut => ({
  batch_id: 4, total: rows.length,
  summary: { visits: 2, files: 4, animal: 1, no_animal: 1, unchecked: 0, suggested: 1 },
  gap_seconds: 30, models: { detector: 'megadetector v6', classifier: 'speciesnet 4', mock: false }, rows, ...over,
})
const EMPTY = list([], { summary: { visits: 0, files: 0, animal: 0, no_animal: 0, unchecked: 0, suggested: 0 } })
const url = (show: string, offset = 0, id = 4) => `GET /api/visits?batch_id=${id}&show=${show}&limit=50&offset=${offset}`
const DETAIL = { event_id: 40, frames: [1, 2, 3].map((id) => ({ frame_id: id, viewable: true, t_offset_s: null, boxes: [] })) }
const PREPARE = 'POST /api/visits/batches/4/prepare'

function backend(batches: VisitsBatchesOut | Handler, rows: VisitsOut = list([visit(), SECOND]), role: Role = 'range_officer',
  extra: Record<string, Handler> = {}) {
  return mockBackend({
    'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role } }),
    'GET /api/visits/batches': typeof batches === 'function' ? batches : () => json(200, batches),
    [url('all')]: () => json(200, rows), [url('detected')]: () => json(200, { ...rows, rows: rows.rows.filter((r) => r.best) }),
    [url('suggested')]: () => json(200, { ...rows, rows: rows.rows.filter((r) => r.suggestions.length) }),
    'GET /api/visits/40': () => json(200, DETAIL), ...extra,
  })
}
const visitRow = (n: string) => screen.findByRole('button', { name: new RegExp(`^${t('visits.number', { n })}`) })
const srcs = (el: HTMLElement) => [...el.querySelectorAll('.visit-photo img')].map((i) => i.getAttribute('src'))

describe('the list of visits', () => {
  it('names each visit with its time, files and findings, and the gap that made it', async () => {
    backend(info([batch()]))
    const { container } = renderApp(['/visits'])
    expect(await screen.findByRole('heading', { name: '2 visits from 4 files' })).toBeInTheDocument()
    expect(screen.getByText(/A gap of more than 30 seconds starts a new visit/)).toBeInTheDocument()
    const first = await visitRow('01')
    expect(first).toHaveAccessibleName(/06:12:13.*3 photos/)
    expect(first).toHaveAccessibleDescription(/3 frames.*Animal detected/)
    expect(await visitRow('02')).toHaveAccessibleDescription(/No animal detected\. Still needs review/)
    expect(container.querySelector('[style]')).toBeNull()
  })

  it('leaves the gap out when the server does not know it', async () => {
    backend(info([batch()]), list([visit()], { gap_seconds: null }))
    renderApp(['/visits'])
    await visitRow('01')
    expect(document.body.textContent).not.toMatch(/starts a new visit/)
  })

  it('opens one visit at a time, with all its photos, from the keyboard', async () => {
    backend(info([batch()]), undefined, undefined, { 'GET /api/visits/41': () => json(200, { event_id: 41, frames: [] }) })
    renderApp(['/visits'])
    const first = await visitRow('01')
    expect(srcs(first)).toEqual(['/api/frames/1/thumb', '/api/frames/2/thumb'])
    first.focus()
    await userEvent.keyboard('{Enter}')
    expect(first).toHaveAttribute('aria-expanded', 'true')
    await vi.waitFor(() => expect(srcs(first)).toHaveLength(3))
    expect(screen.getByText(t('visits.close_hint'))).toBeInTheDocument()
    await userEvent.click(await visitRow('02'))
    expect(first).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(await visitRow('02'))
    expect(await visitRow('02')).toHaveAttribute('aria-expanded', 'false')
  })

  it('never asks for a photo the role may not open, and does not say why', async () => {
    const b = backend(info([batch()]), undefined, 'ranger')
    renderApp(['/visits'])
    const second = await visitRow('02')
    expect(within(second).getByRole('img', { name: t('visits.photo_hidden') })).toBeInTheDocument()
    expect(second.innerHTML).not.toContain('/api/frames/')
    expect(second.textContent).not.toMatch(/person|vehicle/i)
    expect(screen.getByText(t('visits.ranger_note'))).toBeInTheDocument()
    expect(b.paths().some((p) => p.includes('/frames/'))).toBe(false)
  })

  it('a photo that fails to load becomes a tile that says so', async () => {
    backend(info([batch()]))
    renderApp(['/visits'])
    const first = await visitRow('01')
    fireEvent.error(within(first).getByAltText('Photo 1 of visit 01'))
    expect(within(first).getByRole('img', { name: t('visits.photo_failed') })).toBeInTheDocument()
  })

  it('marks unknown and estimated times and files nobody checked', async () => {
    backend(info([batch()]), list([
      visit({ start_local: null, time_unknown: true }),
      visit({ event_id: 41, number: 2, time_estimated: true, animal: false, unchecked: 1, videos: 1, photos: 0 })]))
    renderApp(['/visits'])
    expect(await visitRow('01')).toHaveAccessibleName(/Time unknown/)
    const second = await visitRow('02')
    expect(second).toHaveAccessibleName(/Estimated time/)
    expect(second).toHaveAccessibleDescription(/1 picture or video not checked/)
    expect(second.textContent).not.toMatch(/No animal detected/)
  })

  it('loads further pages after the ones shown', async () => {
    backend(info([batch()]), list([visit()], { total: 2 }), undefined, { [url('all', 1)]: () => json(200, list([SECOND], { total: 2 })) })
    renderApp(['/visits'])
    expect(await screen.findByText('1 of 2 listed')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: t('visits.more') }))
    expect(await visitRow('02')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('visits.more') })).toBeNull()
  })

  it('switches to another import', async () => {
    backend(info([batch(), batch({ id: 3, label: null, camera: null })]), undefined, undefined,
      { [url('all', 0, 3)]: () => json(200, { ...EMPTY, batch_id: 3 }) })
    renderApp(['/visits'])
    await visitRow('01')
    await userEvent.selectOptions(screen.getByLabelText(t('visits.import_label')), '3')
    expect(await screen.findByText(t('visits.none_listed'))).toBeInTheDocument()
  })
})

describe('detections and species', () => {
  it('shows model scores as such, then species, then the way to review; the heading takes the focus', async () => {
    backend(info([batch()]))
    const { container } = renderApp(['/visits'])
    await visitRow('01')
    await userEvent.click(screen.getByRole('link', { name: t('visits.detections_title') }))
    const heading = await screen.findByRole('heading', { name: t('visits.detections_title') })
    await waitFor(() => expect(heading).toHaveFocus())
    expect(await screen.findByText('0.91')).toBeInTheDocument()
    expect(screen.getByText(/megadetector v6.*not a probability of being correct/)).toBeInTheDocument()
    expect(screen.getByText('1 visit has no detected animal. It still needs review.')).toBeInTheDocument()
    expect(screen.getByText('IND, TN')).toBeInTheDocument()
    const photo = screen.getByAltText('Visit 01 / Animal')
    Object.defineProperties(photo, { naturalWidth: { value: 100 }, naturalHeight: { value: 50 } })
    fireEvent.load(photo)
    expect(container.querySelector('svg')).toHaveAttribute('viewBox', '0 0 100 50')

    await userEvent.click(screen.getByRole('link', { name: t('visits.species_title') }))
    const name = await screen.findByRole('heading', { name: 'Chital 1.23' })
    expect(name).toBeInTheDocument()
    expect(screen.getByText(/can be above 1/)).toBeInTheDocument()
    expect(screen.getByText('0.80')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: t('visits.start_review') })).toHaveAttribute('href', '/review')
    await userEvent.click(screen.getByRole('link', { name: t('visits.back') }))
    const back = await screen.findByRole('heading', { name: t('visits.detections_title') })
    await waitFor(() => expect(back).toHaveFocus())
  })

  it('gives counts of visits with people only when the server sends them', async () => {
    const base = list([visit()])
    backend(info([batch()]), { ...base, summary: { ...base.summary, person: 1, vehicle: 0 } })
    const a = renderApp(['/visits?view=detections'])
    expect(await screen.findByText(/with a person: 1/)).toBeInTheDocument()
    a.unmount()
    backend(info([batch()]), base, 'ranger')
    renderApp(['/visits?view=detections'])
    expect(await screen.findByText('Visits with an animal: 1')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/person:|vehicle:/)
  })

  it('draws four corners inside the box, also for a very thin one', () => {
    expect(cornersPath([0, 0, 1, 1], 120, 120)).toBe('M0 10L0 0L10 0M110 0L120 0L120 10M120 110L120 120L110 120M10 120L0 120L0 110')
    expect(cornersPath([0, 0, 1, 0.01], 100, 100)).not.toMatch(/NaN|-/)
  })
})

describe('preparing an import', () => {
  it('starts the job, follows its steps and then shows the visits', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let now = info([READY])
    let rows = EMPTY
    const b = backend(() => json(200, now), EMPTY, 'ranger', {
      [url('all')]: () => json(200, rows),
      [PREPARE]: () => { now = info([batch({ ...READY, blocked: 'running', job: { id: 9, state: 'queued', step: null, waiting: false } })]); return json(202, { job_id: 9 }) },
    })
    renderApp(['/visits'])
    fireEvent.click(await screen.findByRole('button', { name: t('visits.prepare') }))
    expect(await screen.findByText(t('visits.running_queued'))).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('visits.prepare') })).toBeNull()
    now = info([batch({ ...READY, blocked: 'running', job: { id: 9, state: 'running', step: 'analyse', waiting: false } })])
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS + 50))
    expect(await screen.findByText(t('visits.running_step', { step: t('import.step_analyse') }))).toBeInTheDocument()
    now = info([batch()])
    rows = list([visit(), SECOND])
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS + 50))
    expect(await visitRow('01')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(200))
    const seen = b.paths().filter((p) => p === '/api/visits/batches').length
    await act(() => vi.advanceTimersByTimeAsync(5 * POLL_MS))
    expect(b.paths().filter((p) => p === '/api/visits/batches')).toHaveLength(seen) // polling has stopped
  })

  it('shows the visits when the job is already done by the time the page asks again', async () => {
    let now = info([READY])
    let rows = EMPTY
    backend(() => json(200, now), EMPTY, 'ranger', {
      [url('all')]: () => json(200, rows),
      [PREPARE]: () => { now = info([batch()]); rows = list([visit(), SECOND]); return json(202, { job_id: 9 }) },
    })
    renderApp(['/visits'])
    fireEvent.click(await screen.findByRole('button', { name: t('visits.prepare') }))
    expect(await visitRow('01')).toBeInTheDocument()
  })

  it('names the settings that have no value and offers no button', async () => {
    backend(info([batch({ ...READY, blocked: 'settings_missing' })],
      { settings: { missing: ['events.event_gap_seconds'], country: 'IND', admin1: null } }), EMPTY)
    renderApp(['/visits'])
    expect(await screen.findByText('events.event_gap_seconds')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: t('visits.settings_title') })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('visits.prepare') })).toBeNull()
  })

  it('protection staff are told who can prepare', async () => {
    backend(info([READY]), EMPTY, 'protection')
    renderApp(['/visits'])
    expect(await screen.findByText(t('visits.prepare_role'))).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('visits.prepare') })).toBeNull()
  })

  it.each([['analyse', 'visits.failed_analyse'], ['group', 'visits.failed_group'], [null, 'visits.failed_other']] as const)(
    'a job that failed at %s says what to do and can start again', async (step, key) => {
      backend(info([batch({ ...READY, job: { id: 9, state: 'failed', step, waiting: false } })]), EMPTY)
      renderApp(['/visits'])
      expect(await screen.findByRole('alert')).toHaveTextContent(t(key))
      expect(screen.getByRole('button', { name: t('visits.prepare') })).toBeEnabled()
    })

  it.each([['ffmpeg_missing', /ffmpeg is not installed/], ['interval_missing', /frame_interval_seconds has no value/]] as const)(
    'videos that could not be read are reported beside the visits (%s)', async (reason, text) => {
      backend(info([batch({ videos_waiting: 2 })], { video: { ready: false, reason } }))
      renderApp(['/visits'])
      expect(await screen.findByText(text)).toHaveTextContent('2 videos were not checked')
      expect(await visitRow('01')).toBeInTheDocument()
    })

  it('sends an unfinished copy back to Import', async () => {
    backend(info([batch({ status: 'partial', blocked: 'copy_unfinished', needs_prepare: true, visits: 0 })]), EMPTY)
    renderApp(['/visits'])
    expect(await screen.findByRole('link', { name: t('visits.copy_link') })).toHaveAttribute('href', '/import')
  })

  it('a refusal is explained in plain words, never with the server text', async () => {
    backend(info([READY]), EMPTY, 'ranger', { [PREPARE]: () => apiError(409, 'running', 'C:\\secret') })
    renderApp(['/visits'])
    await userEvent.click(await screen.findByRole('button', { name: t('visits.prepare') }))
    expect(await screen.findByText(t('visits.err_running'))).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('secret')
  })
})

describe('other states', () => {
  it('no imports, an unknown import and an import without new files', async () => {
    backend(info([]))
    const a = renderApp(['/visits'])
    expect(await screen.findByText(t('visits.no_imports'))).toBeInTheDocument()
    a.unmount()
    backend(info([batch()]))
    const c = renderApp(['/visits?import=99'])
    expect(await screen.findByText(t('visits.unknown_import'))).toBeInTheDocument()
    c.unmount()
    backend(info([batch({ files: 0, visits: 0 })]), EMPTY)
    renderApp(['/visits'])
    expect(await screen.findByText(t('visits.no_files'))).toBeInTheDocument()
  })

  it('a failed request offers another try', async () => {
    let answer: Handler = () => apiError(403, 'x')
    backend((init) => answer(init))
    renderApp(['/visits'])
    const again = await screen.findByRole('button', { name: t('visits.retry_load') })
    answer = () => json(200, info([batch()]))
    await userEvent.click(again)
    expect(await visitRow('01')).toBeInTheDocument()
  })

  it('a session that ends while a job is followed leads to the sign-in page and ends the polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let answer: Handler = () => json(200, info([batch({ ...READY, blocked: 'running' })]))
    const b = backend((init) => answer(init), EMPTY)
    renderApp(['/visits'])
    expect(await screen.findByText(t('visits.running_queued'))).toBeInTheDocument()
    answer = SIGNED_OUT
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS + 50))
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
    const seen = b.paths().length
    await act(() => vi.advanceTimersByTimeAsync(5 * POLL_MS))
    expect(b.paths()).toHaveLength(seen)
  })
})

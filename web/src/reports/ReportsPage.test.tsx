import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReportListItem, Role } from '../api/types'
import { t } from '../i18n'
import { SESSION, TOKEN, currentPath, json, mockBackend, refusal, renderApp, settled, type Handler } from '../test/harness'
import { safeFileName } from './data'
import { CAMTRAP, CAMTRAP_ID, NOTE, RANGE, RANGE_ID, SAVED_CAMTRAP, SAVED_RANGE, listItem } from './fixtures'

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

const PREVIEW = 'GET /api/reports/preview?kind=range'
const MOCK = 'refusing to export: analysis used MOCK model runs [1] (fake outputs).'
function backend(extra: Record<string, Handler> = {}, role: Role = 'range_officer', list: ReportListItem[] = []) {
  return mockBackend({
    'GET /api/status': () => json(200, { ...SESSION, mock: false, user: { ...SESSION.user, role } }),
    [PREVIEW]: () => json(200, RANGE),
    'GET /api/reports/preview?kind=camtrap': () => json(200, CAMTRAP),
    'GET /api/reports': () => json(200, { reports: list }),
    [`GET /api/reports/${RANGE_ID}`]: () => json(200, SAVED_RANGE),
    [`GET /api/reports/${CAMTRAP_ID}`]: () => json(200, SAVED_CAMTRAP),
    ...extra,
  })
}
const total = (name: string) => screen.getAllByText(name).find((e) => e.tagName === 'DT')!.nextElementSibling

describe('who may use reports', () => {
  it.each(['ranger', 'protection'] as const)('a %s is told why not, and nothing is requested', async (role) => {
    const b = backend({}, role)
    renderApp(['/reports'])
    expect(await screen.findByText(t('reports.role_note'))).toBeInTheDocument()
    await settled(b)
    expect(b.paths().filter((p) => p.startsWith('/api/reports'))).toEqual([])
  })
  it.each(['range_officer', 'admin'] as const)('a %s sees the preview', async (role) => {
    backend({}, role)
    renderApp(['/reports'])
    expect(await screen.findByRole('button', { name: t('reports.save_range') })).toBeEnabled()
  })
})

describe('range report preview', () => {
  it('shows counts as detection events, per camera and by who decided the label', async () => {
    backend()
    const { container } = renderApp(['/reports'])
    const table = await screen.findByRole('table', { name: t('reports.labels_title') })
    const rows = within(table).getAllByRole('row').slice(1).map((r) => r.textContent)
    expect(rows).toEqual([
      `SambarCamera C1${t('reports.source_human')}3`,
      `GaurCamera C1${t('reports.source_machine')}2`,
      `SambarCamera C2${t('reports.source_machine')}1`,
    ])
    expect(total(t('reports.total_empty'))).toHaveTextContent('11')
    expect(total(t('reports.total_labels'))).toHaveTextContent('2')
    expect(total(t('reports.total_archived'))).toHaveTextContent('4')
    expect(total(t('reports.total_restored'))).toHaveTextContent('1')
    expect(screen.getByText(/at most 300 seconds.*not a headcount/)).toBeInTheDocument()
    expect(screen.getByText(t('reports.period_note'))).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/animals|population|accura|saving/i)
    expect(container.querySelector('[style]')).toBeNull()
  })

  it('names the unacknowledged partial import in the checklist', async () => {
    backend()
    renderApp(['/reports'])
    const box = await screen.findByRole('region', { name: t('reports.checklist_title') })
    expect(within(box).getByText(NOTE)).toBeInTheDocument()
  })

  it('shows a section it does not know under the name the server gave it', async () => {
    backend({ [PREVIEW]: () => json(200, { ...RANGE, rows: [{ camera: 'C1', section: 'new thing', label: 'x', source: '-', count: 1 }] }) })
    renderApp(['/reports'])
    expect(await screen.findByText('new thing x')).toBeInTheDocument()
  })

  it('with mock runs only it shows the honesty banner, no numbers and no way to save', async () => {
    backend({ [PREVIEW]: () => refusal(409, MOCK) }, 'admin', [listItem(SAVED_RANGE)])
    renderApp(['/reports'])
    expect(await screen.findByText(t('reports.mock_title'))).toBeInTheDocument()
    expect(screen.getByText(t('reports.err_mock'))).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.queryByRole('button', { name: t('reports.save_range') })).toBeNull()
    expect(await screen.findByRole('link', { name: /^Open the Range report/ })).toBeInTheDocument()
  })

  it.each([
    [409, "no grouping run; run 'vanam group' first", 'reports.err_nothing_yet'],
    [409, 'no analysis has been run; nothing to report', 'reports.err_nothing_yet'],
    [409, 'the reports folder is a link', 'reports.err_link'],
    [403, 'your role cannot use reports', 'reports.role_note'],
    [409, 'something new', 'reports.err_unexpected'],
  ] as const)('%s "%s" gets a plain sentence', async (status, detail, key) => {
    backend({ [PREVIEW]: () => refusal(status, detail) })
    renderApp(['/reports'])
    expect(await screen.findByRole('alert')).toHaveTextContent(t(key))
  })

  it('saves, then opens the saved report with focus on its heading', async () => {
    const user = userEvent.setup()
    const b = backend({ 'POST /api/reports': () => json(201, SAVED_RANGE) })
    renderApp(['/reports'])
    await user.click(await screen.findByRole('button', { name: t('reports.save_range') }))
    const heading = await screen.findByRole('heading', { name: t('reports.range_ready') })
    await waitFor(() => expect(heading).toHaveFocus())
    expect(currentPath()).toBe(`/reports/saved/${RANGE_ID}`)
    const post = b.fetch.mock.calls.find((c) => (c[1] as RequestInit).method === 'POST')!
    expect(JSON.parse(String((post[1] as RequestInit).body))).toEqual({ kind: 'range' })
  })

  it('says so when saving fails, and stays', async () => {
    const user = userEvent.setup()
    backend({ 'POST /api/reports': () => refusal(500, 'something went wrong') })
    renderApp(['/reports'])
    await user.click(await screen.findByRole('button', { name: t('reports.save_range') }))
    expect(await screen.findByRole('alert')).toHaveTextContent(t('reports.err_unexpected'))
    expect(currentPath()).toBe('/reports')
  })
})

describe('saved reports', () => {
  it('lists them with who made them, notes and validity', async () => {
    backend({}, 'admin', [listItem(SAVED_RANGE), { ...listItem(SAVED_CAMTRAP), valid: false }])
    renderApp(['/reports'])
    const items = within(await screen.findByRole('region', { name: t('reports.saved_title') }))
    const [first, second] = await items.findAllByRole('listitem')
    expect(first).toHaveTextContent('Range report')
    expect(first).toHaveTextContent('by Oviya · 1 checklist note')
    expect(first).not.toHaveTextContent(t('reports.not_valid'))
    expect(second).toHaveTextContent(t('reports.not_valid'))
  })

  it('says when there is none', async () => {
    backend()
    renderApp(['/reports'])
    expect(await screen.findByText(t('reports.saved_empty'))).toBeInTheDocument()
  })

  it('a bad id is refused without asking the server; a gone one is explained', async () => {
    const b = backend()
    const a = renderApp(['/reports/saved/..%2Fx'])
    expect(await screen.findByRole('alert')).toHaveTextContent(t('reports.err_not_found'))
    await settled(b)
    expect(b.paths().filter((p) => p.startsWith('/api/reports'))).toEqual([])
    a.unmount()
    backend({ [`GET /api/reports/${RANGE_ID}`]: () => refusal(404, 'no such report') })
    renderApp([`/reports/saved/${RANGE_ID}`])
    expect(await screen.findByRole('alert')).toHaveTextContent(t('reports.err_not_found'))
  })

  it('downloads a file with the session token, under a cleaned name', async () => {
    const user = userEvent.setup()
    const url = `GET /api/reports/${RANGE_ID}/files/range_report.csv`
    const b = backend({
      [url]: () => new Response('a,b', { headers: { 'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="../..\\evil name.csv"' } }),
    })
    const make = vi.fn<(b: Blob) => string>(() => 'blob:x')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: make, revokeObjectURL: vi.fn() }))
    const saved: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(this.download)
    })
    renderApp([`/reports/saved/${RANGE_ID}`])
    await user.click(await screen.findByRole('button', { name: 'Download range_report.csv' }))
    await waitFor(() => expect(saved).toEqual(['evil_name.csv']))
    expect(make.mock.calls[0][0].size).toBe(3)
    const call = b.fetch.mock.calls.find((c) => String(c[0]).endsWith('.csv'))!
    expect(new Headers((call[1] as RequestInit).headers).get('X-Vanam-Token')).toBe(TOKEN)
  })

  it('says when a download fails', async () => {
    const user = userEvent.setup()
    backend({ [`GET /api/reports/${RANGE_ID}/files/range_report.csv`]: () => refusal(404, 'no such file in this report') })
    renderApp([`/reports/saved/${RANGE_ID}`])
    await user.click(await screen.findByRole('button', { name: 'Download range_report.csv' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
  })
})

describe('Camtrap DP', () => {
  it('previews the four files and the check, then creates the package', async () => {
    const user = userEvent.setup()
    backend({ 'POST /api/reports': () => json(201, SAVED_CAMTRAP) })
    renderApp(['/reports/camtrap'])
    expect(await screen.findByText(t('reports.checks_passed'))).toBeInTheDocument()
    expect(screen.getByText('9 media references')).toBeInTheDocument()
    expect(screen.getByText('1 deployment')).toBeInTheDocument()
    expect(screen.getByText(NOTE)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: t('reports.create_package') }))
    const camtrapHeading = await screen.findByRole('heading', { name: t('reports.camtrap_ready') })
    await waitFor(() => expect(camtrapHeading).toHaveFocus())
    expect(screen.getAllByRole('button', { name: /^Download / })).toHaveLength(4)
  })

  it('never says a package that fails the check has passed', async () => {
    backend({ 'GET /api/reports/preview?kind=camtrap': () =>
      json(200, { ...CAMTRAP, valid: false, validation_errors: ['Missing latitude'] }) })
    renderApp(['/reports/camtrap'])
    expect(await screen.findByText('Missing latitude')).toBeInTheDocument()
    expect(screen.getByText(t('reports.invalid_title'))).toBeInTheDocument()
    expect(screen.queryByText(t('reports.checks_passed'))).toBeNull()
  })
})

describe('safeFileName', () => {
  it.each([
    ['report.csv', 'report.csv'], ['../../x.csv', 'x.csv'], ['C:\\a\\b.csv', 'b.csv'], ['.hidden', 'hidden'],
    ['a\u202Egnp.csv', 'a_gnp.csv'], ['a:b?.csv', 'a_b_.csv'], ['..', 'fallback'], [null, 'fallback'], ['x/', 'fallback'],
  ])('%s becomes %s', (raw, want) => expect(safeFileName(raw, 'fallback')).toBe(want))
})

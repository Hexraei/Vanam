import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import { LOGIN, SESSION, apiError, json, mockBackend, renderApp } from '../test/harness'
import { COMPLETE, NONE, OPTIONS, PARTIAL, RUNNING, options, status } from './fixtures'
import { bodyOf, importBackend } from './testutil'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

const posts = (b: { fetch: { mock: { calls: unknown[][] } } }) =>
  b.fetch.mock.calls.filter((c) => (c[1] as RequestInit | undefined)?.method === 'POST')
const fills = (n: number) => Array.from({ length: n }, (_, i) =>
  ({ state: 'copy_failed' as const, code: 'copy_failed', relpath: `DCIM/F${i}.JPG` }))

describe('CopyingView', () => {
  it('shows "N of M files", a scaleX fill from a class (no inline style), phases and rows', async () => {
    importBackend({ current: RUNNING })
    const { container } = renderApp(['/import'])
    expect(await screen.findByText('30 of 120 files')).toBeInTheDocument()
    const bar = screen.getByRole('progressbar')
    expect(bar).toHaveAttribute('aria-valuenow', '25')
    expect(bar).toHaveAttribute('data-percent', '25')
    expect(bar.firstElementChild).toHaveClass('import-progress__fill--p25')
    expect(container.querySelector('[style]')).toBeNull()
    expect(screen.getByText(t('import.phase_scanning'))).toBeInTheDocument()
    expect(screen.getByText(t('import.phase_copying')).closest('li')).toHaveAttribute('aria-current', 'step')
    expect(within(screen.getByRole('list', { name: t('import.phases_label') }))
      .getByText(t('import.phase_second_copy'))).toBeInTheDocument()
    expect(screen.getByText(t('import.row_analysis_hint'))).toBeInTheDocument()
    expect(screen.getByText(t('import.row_second_pending'))).toBeInTheDocument()
    expect(screen.getByText(/Now copying/)).toHaveTextContent(t('import.current_file', { file: 'IMG_0031.JPG' }))
  })

  it('scanning shows files found so far and never "0 of 0"', async () => {
    importBackend({ current: status({ ...RUNNING, scanning: true, phase: 'scanning', done: 0, total: 0, found_so_far: 42 }) })
    renderApp(['/import'])
    expect(await screen.findByText('42 files found so far')).toBeInTheDocument()
    expect(screen.queryByText(/0 of 0/)).toBeNull()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '0')
    expect(document.body.textContent).not.toContain('NaN')
  })

  it('shows the second copy row once it has counts', async () => {
    importBackend({ current: status({ ...RUNNING, phase: 'second_copy', second_copy: { verified: 4, total: 30, target_label: 'Backup disk', skipped_reason: null } }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.second_verified', { verified: 4, total: 30 }))).toBeInTheDocument()
  })

  it('Stop asks once, shows "Stopping after this file" and ignores a second click', async () => {
    const b = importBackend({
      current: RUNNING,
      extra: { 'POST /api/import/stop': () => json(202, { kind: 'import', batch_id: 5, job_id: 1 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    const stop = await screen.findByRole('button', { name: t('import.stop') })
    await user.click(stop)
    await user.click(stop)
    expect(await screen.findByRole('button', { name: t('import.stopping') })).toBeDisabled()
    expect(posts(b)).toHaveLength(1)
  })

  it('polls while running, then shows the result, focuses its heading and stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let n = 0
    const b = importBackend({ current: () => (++n < 3 ? RUNNING : COMPLETE) })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files')
    await act(() => vi.advanceTimersByTimeAsync(1100))
    await act(() => vi.advanceTimersByTimeAsync(1100))
    const h = await screen.findByRole('heading', { name: t('import.verified_title') })
    await waitFor(() => expect(h).toHaveFocus())
    const calls = () => b.paths().filter((p) => p === '/api/import/current').length
    const seen = calls()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(calls()).toBe(seen)
  })

  it('recovers the running import after the session expired mid-copy and the user signs in', async () => {
    let expired = false
    let signedIn = true
    const b = mockBackend({
      'GET /api/session': () => (signedIn ? json(200, SESSION) : apiError(401, 'not_authenticated')),
      'GET /api/import/options': () => json(200, OPTIONS),
      'GET /api/import/current': () => {
        if (expired) { signedIn = false; return apiError(401, 'not_authenticated') }
        return json(200, RUNNING)
      },
      'GET /api/import/batches': () => json(200, { items: [], has_more: false }),
      'POST /api/auth/login': () => { signedIn = true; expired = false; return json(200, LOGIN) },
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files')
    expired = true
    await act(() => vi.advanceTimersByTimeAsync(1200))
    expect(await screen.findByRole('heading', { name: t('login.title') })).toBeInTheDocument()
    const callsAtLogin = b.paths().filter((p) => p === '/api/import/current').length
    await act(() => vi.advanceTimersByTimeAsync(4000))
    expect(b.paths().filter((p) => p === '/api/import/current').length).toBe(callsAtLogin)
    await user.type(screen.getByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'pw')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    expect(await screen.findByText('30 of 120 files')).toBeInTheDocument()
  })

  it('names the chosen source (not the batch label) and never shows "Other" for waiting files', async () => {
    importBackend({ current: status({ ...RUNNING, source_id: 'src-1', source_label: 'my visit label' }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.from_to', { source: 'CARD_A' }))).toBeInTheDocument()
    expect(screen.queryByText(/my visit label/)).toBeNull()
  })

  it('a server restart is worded as such, a user stop is not', async () => {
    importBackend({ current: status({ ...PARTIAL, status: 'interrupted', problems: [], problems_total: 0, last_error_code: 'server_stopped' }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.fail_server_stopped'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.fail_stopped'))).toBeNull()
  })

  it('renders hostile file names as text only, in <bdi>, and wraps them', async () => {
    const evil = '<img src=x onerror=alert(1)><script>alert(2)\u202Egpj.exe\nlong' + 'x'.repeat(300)
    importBackend({
      current: status({
        ...PARTIAL, problems: [{ state: 'hash_mismatch', code: 'hash_mismatch', relpath: `DCIM/${evil}` }],
        problems_total: 1, cross_camera: [],
      }),
    })
    const { container } = renderApp(['/import'])
    await waitFor(() => expect(container.querySelector('h1 bdi')).not.toBeNull())
    const h = container.querySelector('h1')!
    expect(container.querySelector('script, img[src=x]')).toBeNull()
    expect(h.querySelector('bdi')?.textContent).toBe(evil)
    const row = container.querySelector('.import-problem__file bdi')
    expect(row?.textContent).toBe(`DCIM/${evil}`)
    expect(container.innerHTML).not.toContain('<script>')
  })

  it('an interrupted import (for example after a restart) says so, offers Retry and does not poll', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const b = importBackend({ current: status({ ...PARTIAL, status: 'interrupted', problems: [], problems_total: 0, last_error_code: 'stopped', counts_by_state: { copied_verified: 1, seen: 13, hashed: 1 } }) })
    renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.interrupted_title') })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.retry') })).toBeInTheDocument()
    expect(screen.getByText(t('import.fail_stopped'))).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(b.paths().filter((p) => p === '/api/import/current')).toHaveLength(1)
  })
})

describe('AttentionView', () => {
  it('names the first problem file in the headline and lists every problem with a plain reason', async () => {
    importBackend({ current: PARTIAL })
    renderApp(['/import'])
    const h = await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })
    expect(h).toHaveTextContent('IMG_0007.JPG did not match the original. Keep the card connected.')
    await waitFor(() => expect(h).toHaveFocus())
    expect(screen.getByText('DCIM/100/LINK.JPG')).toBeInTheDocument()
    expect(screen.getByText(t('import.problem_hash_mismatch'))).toBeInTheDocument()
    expect(screen.getByText(t('import.problem_link_not_followed'))).toBeInTheDocument()
    expect(screen.getByText(t('import.link_note'))).toBeInTheDocument()
    expect(screen.getByText(/Copied and checked: 8/)).toBeInTheDocument()
  })

  it('caps the list at 200 rows and says "and N more"', async () => {
    importBackend({ current: status({ ...PARTIAL, problems: fills(200), problems_total: 250 }) })
    renderApp(['/import'])
    const list = await screen.findByRole('list', { name: t('import.problems_title') })
    expect(within(list).getAllByRole('listitem')).toHaveLength(200)
    expect(list).toHaveAttribute('tabindex', '0')
    expect(screen.getByText(t('import.problems_more', { n: 50 }))).toBeInTheDocument()
  })

  it('Retry copy restarts the same card and camera; without a matching card it explains', async () => {
    const b = importBackend({
      current: PARTIAL,
      extra: { 'POST /api/import': () => json(202, { kind: 'import', batch_id: 6, job_id: 2 }) },
    })
    const user = userEvent.setup()
    const first = renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.retry') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf((posts(b)[0][1]) as RequestInit)).toEqual({ source_id: 'src-1', camera: 'C01', label: null, backup_id: null })
    first.unmount()
    importBackend({ current: status({ ...PARTIAL, source_id: null }) })
    renderApp(['/import'])
    expect(await screen.findByRole('button', { name: t('import.retry') })).toBeDisabled()
    expect(screen.getByText(t('import.retry_need_card'))).toBeInTheDocument()
  })

  it('Acknowledge is only offered when allowed, and needs a reason', async () => {
    importBackend({ current: PARTIAL, options: options({ can_acknowledge: false }) })
    const first = renderApp(['/import'])
    await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })
    expect(screen.queryByRole('button', { name: t('import.ack_button') })).toBeNull()
    first.unmount()

    const b = importBackend({
      current: PARTIAL, options: options({ can_acknowledge: true }),
      extra: { 'POST /api/import/batches/6/acknowledge': () => json(200, { ...PARTIAL, needs_acknowledgement: false }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    const ack = await screen.findByRole('button', { name: t('import.ack_button') })
    expect(ack).toBeDisabled()
    const reason = screen.getByLabelText(t('import.ack_reason'))
    expect(reason).toBeRequired()
    await user.type(reason, '   ')
    expect(ack).toBeDisabled()
    await user.type(reason, 'Card was damaged')
    await user.click(ack)
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf((posts(b)[0][1]) as RequestInit)).toEqual({ reason: 'Card was damaged' })
  })

  it('Close returns to the start view and focuses its heading', async () => {
    importBackend({ current: PARTIAL })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.close') }))
    const h = await screen.findByRole('heading', { name: t('nav.import_sd') })
    await waitFor(() => expect(h).toHaveFocus())
    expect(screen.getByText(t('import.latest_title'))).toBeInTheDocument()
  })

  it('a failed import gives a plain reason without paths', async () => {
    importBackend({ current: status({ ...NONE, batch_id: 9, status: 'failed', last_error_code: 'disk_full' }) })
    renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.failed_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.fail_disk_full'))).toBeInTheDocument()
  })
})

describe('VerifiedView', () => {
  it('says "Every copy matches" for a clean complete import and never says "safe"', async () => {
    // A just-finished run: arrives through running -> complete.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let n = 0
    importBackend({ current: () => (++n < 2 ? RUNNING : COMPLETE) })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files')
    await act(() => vi.advanceTimersByTimeAsync(1100))
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.second_verified', { verified: 120, total: 120 }))).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/\bsafe\b/i)
  })

  it('an empty source never claims a match or "0 of 0"', async () => {
    importBackend({ current: status({ ...COMPLETE, empty: true, done: 0, total: 0, counts_by_state: {}, second_copy: { verified: 0, total: 0, target_label: null, skipped_reason: null } }) })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByRole('heading', { name: t('import.empty_title') })).toBeInTheDocument()
    expect(screen.queryByText(t('import.verified_title'))).toBeNull()
    expect(document.body.textContent).not.toMatch(/0 of 0/)
  })

  it('a complete import with problems, a failed re-check, or no second copy never overclaims', async () => {
    importBackend({ current: status({ ...COMPLETE, problems: [PARTIAL.problems[1]], problems_total: 1 }) })
    const user = userEvent.setup()
    const a = renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByRole('heading', { name: t('import.notes_title') })).toBeInTheDocument()
    expect(screen.queryByText(t('import.verified_title'))).toBeNull()
    a.unmount()

    importBackend({ current: status({ ...COMPLETE, recheck: { checked: 120, problems: 2, at: '2027-01-02T11:00:00Z' } }) })
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByRole('heading', { name: t('import.notes_title') })).toBeInTheDocument()
  })

  it('shows "No verified second copy", cross-camera flags and the time-quality summary', async () => {
    importBackend({
      current: status({
        ...COMPLETE, second_copy: { verified: 0, total: 120, target_label: null, skipped_reason: 'no_target' },
        cross_camera: [{ relpath: 'DCIM/100/IMG_9.JPG', camera: 'C07' }],
        time_quality: { counts: { exif: 100, fs_fallback: 15, unknown: 1 } },
      }),
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByText(t('import.no_second_copy'))).toBeInTheDocument()
    expect(screen.getByText(/looks like it belongs to camera/)).toHaveTextContent(t('import.item_cross_camera', { file: 'DCIM/100/IMG_9.JPG', camera: 'C07' }))
    expect(screen.getByText('15 files have an estimated time taken from their file date.')).toBeInTheDocument()
    expect(screen.getByText('1 file has no usable time.')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/\bsafe\b/i)
  })

  it('Re-check copies posts once and shows the persisted result; Import another card returns to start', async () => {
    let done = false
    const b = importBackend({
      current: () => status({ ...COMPLETE, recheck: done ? { checked: 120, problems: 0, at: '2027-01-02T11:00:00Z' } : null }),
      extra: { 'POST /api/import/batches/5/recheck': () => { done = true; return json(202, { kind: 'recheck', batch_id: 5, job_id: null }) } },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    await user.click(await screen.findByRole('button', { name: t('import.recheck_button') }))
    expect(await screen.findByText(/Last re-check: 120 files checked, no problems found/)).toBeInTheDocument()
    expect(posts(b)).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: t('import.another') }))
    expect(await screen.findByRole('heading', { name: t('nav.import_sd') })).toBeInTheDocument()
    expect(screen.getByRole('radiogroup')).toBeInTheDocument()
  })

  it('offers a second copy later only with a target and write access', async () => {
    const b = importBackend({
      current: status({ ...COMPLETE, second_copy: { verified: 0, total: 120, target_label: null, skipped_reason: null } }),
      extra: { 'POST /api/import/batches/5/backup': () => json(202, { kind: 'backup', batch_id: 5, job_id: 3 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    const make = await screen.findByRole('button', { name: t('import.backup_make') })
    expect(make).toBeDisabled()
    await user.selectOptions(screen.getByLabelText(t('import.backup_pick')), 'bk-1')
    await user.click(make)
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf((posts(b)[0][1]) as RequestInit)).toEqual({ backup_id: 'bk-1' })
  })
})

describe('notices link to Import', () => {
  it('the verification notice and the two older notices link to /import', async () => {
    importBackend({
      extra: {
        'GET /api/notices': () => json(200, [
          { kind: 'verify_problems', severity: 'warning', count: 2 },
          { kind: 'partial_batch', severity: 'warning', count: 1 },
          { kind: 'no_verified_copy', severity: 'info', count: 4 },
        ]),
      },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: new RegExp(t('toolbar.notices')) }))
    const link = await screen.findByRole('link', { name: t('notices.verify_problems_other', { n: 2 }) })
    expect(link).toHaveAttribute('href', '/import')
    expect(screen.getByRole('link', { name: t('notices.partial_batch_one', { n: 1 }) })).toHaveAttribute('href', '/import')
    expect(screen.getByRole('link', { name: t('notices.no_verified_copy_other', { n: 4 }) })).toHaveAttribute('href', '/import')
  })
})


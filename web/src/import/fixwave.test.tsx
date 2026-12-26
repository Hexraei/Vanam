import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import { apiError, json, renderApp } from '../test/harness'
import { describeProblem, type ImportStatus } from './data'
import { everyCopyMatches } from './VerifiedView'
import { COMPLETE, NONE, PARTIAL, RUNNING, batchRow, options, status } from './fixtures'
import { bodyOf, importBackend } from './testutil'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

const posts = (b: { fetch: { mock: { calls: unknown[][] } } }) =>
  b.fetch.mock.calls.filter((c) => (c[1] as RequestInit | undefined)?.method === 'POST')
const withStop = (s: ImportStatus, can_stop: boolean) => ({ ...s, can_stop }) as ImportStatus
const EMPTY = status({
  ...COMPLETE, batch_id: 7, empty: true, done: 0, total: 0, counts_by_state: {},
  second_copy: { verified: 0, total: 0, target_label: null, skipped_reason: null },
})

describe('W1 history opens any batch', () => {
  const older = status({ ...PARTIAL, batch_id: 3 })
  const base = {
    current: COMPLETE,
    batches: { items: [batchRow({ id: 3, status: 'partial', needs_acknowledgement: true })], has_more: false },
  }

  it('an Open link on a history row shows that batch with its actions', async () => {
    const b = importBackend({
      ...base, options: options({ can_acknowledge: true }),
      extra: { 'GET /api/import/batches/3': () => json(200, older) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('link', { name: /Open the import from/ }))
    expect(await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.ack_button') })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.retry') })).toBeEnabled()
    expect(b.paths()).toContain('/api/import/batches/3')
  })

  it('Retry is off without a card id, and while another task runs', async () => {
    importBackend({
      ...base, options: options({ running: true }),
      extra: { 'GET /api/import/batches/3': () => json(200, older) },
    })
    const a = renderApp(['/import/batches/3'])
    expect(await screen.findByRole('button', { name: t('import.retry') })).toBeDisabled()
    expect(screen.getByText(t('import.retry_busy'))).toBeInTheDocument()
    a.unmount()
    importBackend({ ...base, extra: { 'GET /api/import/batches/3': () => json(200, status({ ...older, source_id: null })) } })
    renderApp(['/import/batches/3'])
    expect(await screen.findByRole('button', { name: t('import.retry') })).toBeDisabled()
  })

  it('a clean batch shows the verified view with re-check and a second copy selector', async () => {
    importBackend({
      current: NONE, options: options(),
      extra: { 'GET /api/import/batches/5': () => json(200, status({ ...COMPLETE, second_copy: { verified: 0, total: 120, target_label: null, skipped_reason: null } })) },
    })
    renderApp(['/import/batches/5'])
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.recheck_button') })).toBeInTheDocument()
    expect(screen.getByLabelText(t('import.backup_pick'))).toBeInTheDocument()
  })

  it('polls only while that batch runs', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let n = 0
    const b = importBackend({
      current: NONE,
      extra: { 'GET /api/import/batches/5': () => json(200, ++n < 3 ? RUNNING : COMPLETE) },
    })
    renderApp(['/import/batches/5'])
    await screen.findByText('30 of 120 files')
    await act(() => vi.advanceTimersByTimeAsync(2300))
    await screen.findByRole('heading', { name: t('import.verified_title') })
    const calls = () => b.paths().filter((p) => p === '/api/import/batches/5').length
    const seen = calls()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(calls()).toBe(seen)
  })

  it('an unknown or malformed id says not found', async () => {
    importBackend({ current: NONE, extra: { 'GET /api/import/batches/99': () => apiError(404, 'not_found') } })
    renderApp(['/import/batches/99'])
    expect(await screen.findByText(t('import.batch_bad_id'))).toBeInTheDocument()
  })
  it('a malformed id never calls the API', async () => {
    const b = importBackend({ current: NONE })
    renderApp(['/import/batches/abc'])
    expect(await screen.findByText(t('import.batch_bad_id'))).toBeInTheDocument()
    expect(b.paths().some((p) => p.includes('/batches/'))).toBe(false)
  })
})

async function startFirstSource(user: ReturnType<typeof userEvent.setup>, backup?: string) {
  await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
  if (backup) await user.selectOptions(screen.getByLabelText(t('import.backup_label')), backup)
  await user.click(screen.getByRole('button', { name: t('import.start_button') }))
}

describe('W2 camera conflict', () => {
  it('is a plain sentence, never "unexpected problem"', async () => {
    importBackend({
      extra: { 'POST /api/import': () => apiError(409, 'camera_conflict') },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await startFirstSource(user)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      t('import.err_camera_conflict'))
    expect(document.body.textContent).not.toContain('unexpected problem')
  })
})

describe('W3 a very fast import still opens its result', () => {
  it('none -> complete with no running state shows the empty result and focuses its heading', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let started = false
    let polls = 0
    importBackend({
      current: () => (started && ++polls >= 2 ? EMPTY : NONE),
      extra: { 'POST /api/import': () => { started = true; return json(202, { kind: 'import', batch_id: 7, job_id: 1 }) } },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await startFirstSource(user)
    await act(() => vi.advanceTimersByTimeAsync(2500))
    const h = await screen.findByRole('heading', { name: t('import.empty_title') })
    await waitFor(() => expect(h).toHaveFocus())
    expect(screen.getByText(t('import.empty_body'))).toBeInTheDocument()
  })

  it('a quick non-empty import (complete on the first poll after Start) opens too', async () => {
    let started = false
    importBackend({
      current: () => (started ? status({ ...COMPLETE, batch_id: 8 }) : status({ ...COMPLETE, batch_id: 5 })),
      extra: { 'POST /api/import': () => { started = true; return json(202, { kind: 'import', batch_id: 8, job_id: 1 }) } },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    await user.click(await screen.findByRole('button', { name: t('import.another') }))
    await startFirstSource(user)
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
  })
})

describe('W4 second copy on the attention screen', () => {
  const sc = (reason: string | null) => ({ verified: 0, total: 10, target_label: null, skipped_reason: reason })

  it('shows the line and a plain reason for each code', async () => {
    const codes: Array<[string, string]> = [
      ['target_gone', 'import.second_reason_target_gone'], ['project_busy', 'import.second_reason_project_busy'],
      ['target_overlaps', 'import.second_reason_target_overlaps'], ['target_link', 'import.second_reason_target_link'],
      ['target_full', 'import.second_reason_target_full'], ['stopped', 'import.second_reason_stopped'],
      ['something_new', 'import.second_reason_unknown'],
    ]
    for (const [code, key] of codes) {
      importBackend({ current: status({ ...PARTIAL, second_copy: sc(code) }) })
      const r = renderApp(['/import'])
      expect(await screen.findByText(t(key as Parameters<typeof t>[0]))).toBeInTheDocument()
      expect(screen.getByText(t('import.no_second_copy'))).toBeInTheDocument()
      r.unmount()
    }
  })

  it('"not requested" gives no reason and no selector, and Retry sends no backup', async () => {
    const b = importBackend({
      current: status({ ...PARTIAL, second_copy: sc('not_requested') }),
      extra: { 'POST /api/import': () => json(202, { kind: 'import', batch_id: 6, job_id: 2 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.retry') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(screen.queryByLabelText(t('import.backup_pick'))).toBeNull()
    expect(bodyOf(posts(b)[0][1] as RequestInit)).toMatchObject({ backup_id: null })
  })

  it('Retry re-sends the second copy chosen at Start', async () => {
    let started = false
    const b = importBackend({
      current: () => (started ? status({ ...PARTIAL, second_copy: sc('stopped') }) : NONE),
      extra: { 'POST /api/import': () => { started = true; return json(202, { kind: 'import', batch_id: 6, job_id: 2 }) } },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await startFirstSource(user, 'bk-1')
    await user.click(await screen.findByRole('button', { name: t('import.retry') }))
    await waitFor(() => expect(posts(b)).toHaveLength(2))
    expect(bodyOf(posts(b)[1][1] as RequestInit)).toMatchObject({ backup_id: 'bk-1' })
    expect(screen.queryByLabelText(t('import.backup_pick'))).toBeNull()
  })

  it('when the choice is unknown the selector is shown and its pick is sent', async () => {
    const b = importBackend({
      current: status({ ...PARTIAL, second_copy: sc('target_gone') }),
      extra: { 'POST /api/import': () => json(202, { kind: 'import', batch_id: 6, job_id: 2 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.selectOptions(await screen.findByLabelText(t('import.backup_pick')), 'bk-1')
    await user.click(screen.getByRole('button', { name: t('import.retry') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf(posts(b)[0][1] as RequestInit)).toMatchObject({ backup_id: 'bk-1' })
  })
})

describe('W5 Stop only where it works', () => {
  it('can_stop true shows Stop; false shows the neutral line', async () => {
    importBackend({ current: withStop(RUNNING, true) })
    const a = renderApp(['/import'])
    expect(await screen.findByRole('button', { name: t('import.stop') })).toBeInTheDocument()
    a.unmount()
    importBackend({ current: withStop(status({ ...RUNNING, phase: 'copying' }), false) })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files')
    expect(screen.queryByRole('button', { name: t('import.stop') })).toBeNull()
    expect(screen.getByText(t('import.stop_unavailable'))).toBeInTheDocument()
  })

  it.each([
    ['second copy', status({ ...RUNNING, phase: 'second_copy' })],
    ['re-check', status({ ...RUNNING, kind: 'recheck', phase: 'checking' })],
    ['backup', status({ ...RUNNING, kind: 'backup', phase: 'second_copy' })],
  ])('without the field, %s has no Stop', async (_n, s) => {
    importBackend({ current: s })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files')
    expect(screen.queryByRole('button', { name: t('import.stop') })).toBeNull()
    expect(screen.getByText(t('import.stop_unavailable'))).toBeInTheDocument()
  })

  it('without the field, scanning and copying imports keep Stop', async () => {
    importBackend({ current: status({ ...RUNNING, phase: 'scanning' }) })
    renderApp(['/import'])
    expect(await screen.findByRole('button', { name: t('import.stop') })).toBeInTheDocument()
  })

  it.each(['nothing_running', 'not_stoppable'])('a 409 %s refetches and shows no error', async (code) => {
    const b = importBackend({
      current: withStop(RUNNING, true),
      extra: { 'POST /api/import/stop': () => apiError(409, code) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    const before = b.paths().filter((p) => p === '/api/import/current').length
    await user.click(await screen.findByRole('button', { name: t('import.stop') }))
    await waitFor(() => expect(b.paths().filter((p) => p === '/api/import/current').length).toBeGreaterThan(before))
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('W6 duplicates', () => {
  it('"Already in the project" is not "copied and checked"; the body counts both', async () => {
    importBackend({
      current: status({ ...COMPLETE, done: 12, total: 12, counts_by_state: { copied_verified: 9, duplicate: 3 } }),
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByText('9 files copied and checked, 3 already in the project.')).toBeInTheDocument()
    // Duplicates were only size-checked and nothing re-checked them: the title does not claim a match.
    expect(screen.queryByRole('heading', { name: t('import.verified_title') })).toBeNull()
    expect(screen.getByRole('heading', { name: t('import.done_title') })).toBeInTheDocument()
  })

  it('the attention counts label duplicates as already in the project', async () => {
    importBackend({ current: status({ ...PARTIAL, counts_by_state: { copied_verified: 2, duplicate: 4, hash_mismatch: 1 } }) })
    renderApp(['/import'])
    expect(await screen.findByText('Already in the project: 4')).toBeInTheDocument()
    expect(screen.getByText('Copied and checked: 2')).toBeInTheDocument()
  })

  it('without duplicates the body is unchanged', async () => {
    importBackend({ current: COMPLETE })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByText('120 files were copied and checked against the original.')).toBeInTheDocument()
  })
})

describe('W7 running without a batch id', () => {
  it('shows scanning, not the previous result', async () => {
    importBackend({
      current: status({ ...NONE, status: 'running', kind: 'import', phase: 'scanning', scanning: true, batch_id: null }),
    })
    renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.copying_title') })).toBeInTheDocument()
    expect(screen.getAllByText(t('import.scanning')).length).toBeGreaterThan(0)
    expect(screen.queryByRole('heading', { name: t('import.verified_title') })).toBeNull()
  })
})

describe('M8 an acknowledged batch no longer takes over the page', () => {
  it('opens the start view with the latest card', async () => {
    importBackend({ current: status({ ...PARTIAL, needs_acknowledgement: false }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.latest_title'))).toBeInTheDocument()
  })
})

describe('round 2: N1 follow our own batch', () => {
  const b1partial = status({ ...PARTIAL, batch_id: 1, source_id: 'src-1' })
  const b2complete = status({ ...COMPLETE, batch_id: 2 })

  it('batch 1 stopped, batch 2 complete, batch 1 resumed and partial: shows batch 1, never batch 2', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let phase: 'idle' | 'running' | 'ended' = 'idle'
    let polls = 0
    importBackend({
      current: () => {
        if (phase === 'idle') return b2complete
        if (phase === 'running') { if (++polls >= 2) phase = 'ended'; return status({ ...RUNNING, batch_id: 1 }) }
        return b2complete // /current falls back to the newest batch
      },
      extra: {
        'POST /api/import': () => { phase = 'running'; return json(202, { kind: 'import', batch_id: 1, job_id: 3 }) },
        'GET /api/import/batches/1': () => json(200, phase === 'ended' ? b1partial : status({ ...RUNNING, batch_id: 1 })),
      },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    await user.click(await screen.findByRole('button', { name: t('import.another') }))
    await startFirstSource(user)
    await act(() => vi.advanceTimersByTimeAsync(4000))
    expect(await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: t('import.verified_title') })).toBeNull()
  })

  it('a start answered before the first poll sees it running still ends on our batch', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let started = false
    importBackend({
      current: () => b2complete,
      extra: {
        'POST /api/import': () => { started = true; return json(202, { kind: 'import', batch_id: 1, job_id: 3 }) },
        'GET /api/import/batches/1': () => json(200, started ? b1partial : status({ ...RUNNING, batch_id: 1 })),
      },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    await user.click(await screen.findByRole('button', { name: t('import.another') }))
    await startFirstSource(user)
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })).toBeInTheDocument()
  })

  it('while an import is starting nothing says it cannot be stopped (N9)', async () => {
    importBackend({
      current: NONE,
      extra: {
        'POST /api/import': () => json(202, { kind: 'import', batch_id: 1, job_id: 3 }),
        'GET /api/import/batches/1': () => json(200, status({ ...RUNNING, batch_id: 1 })),
      },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await startFirstSource(user)
    await screen.findByRole('progressbar')
    expect(screen.queryByText(t('import.stop_unavailable'))).toBeNull()
  })
})

describe('round 2: N2 camera on Retry', () => {
  it('sends the camera only when the card is still listed under the same id', async () => {
    const b = importBackend({
      current: PARTIAL, options: options({ sources: [] }),
      extra: { 'POST /api/import': () => json(202, { kind: 'import', batch_id: 6, job_id: 2 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.retry') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf(posts(b)[0][1] as RequestInit)).toMatchObject({ source_id: 'src-1', camera: null })
  })
})

describe('round 2: N4 title, N5 codes, N7 acknowledged retry', () => {
  it('withholds "Every copy matches" for duplicates without a re-check, problem-ish counts, and keeps it when re-checked', () => {
    const dup = status({ ...COMPLETE, counts_by_state: { copied_verified: 9, duplicate: 3 } })
    expect(everyCopyMatches(dup)).toBe(false)
    expect(everyCopyMatches(status({ ...dup, recheck: { at: '2027-01-02T10:00:00Z', checked: 12, problems: 0 } }))).toBe(true)
    expect(everyCopyMatches(status({ ...COMPLETE, counts_by_state: { copied_verified: 9, original_missing: 1 } }))).toBe(false)
    expect(everyCopyMatches(status({ ...COMPLETE, counts_by_state: { copied_verified: 9, copy_failed: 1 } }))).toBe(false)
    expect(everyCopyMatches(COMPLETE)).toBe(true)
  })

  it('has its own plain sentence for each problem code; a lost original never says "disk space"', () => {
    for (const code of ['original_missing', 'original_changed', 'disk_full', 'folder_unreadable', 'not_a_regular_file']) {
      expect(describeProblem(code, 'copy_failed')).toBe(`import.problem_${code}`)
    }
    expect(describeProblem('mystery', 'source_changed')).toBe('import.problem_source_changed')
    expect(t(describeProblem('original_missing'))).not.toMatch(/disk|space|room/i)
    expect(t(describeProblem('original_changed'))).not.toMatch(/disk|space|room/i)
    expect(t(describeProblem('not_a_regular_file'))).not.toMatch(/link or shortcut/i)
  })

  it('shows the lost-original sentence and headline on screen', async () => {
    importBackend({ current: status({ ...PARTIAL, problems: [{ state: 'copy_failed', code: 'original_missing', relpath: 'DCIM/A.JPG' }], problems_total: 1 }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.problem_original_missing'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.problem_copy_failed'))).toBeNull()
  })

  it('an acknowledged batch says Retry starts a new import', async () => {
    importBackend({ current: status({ ...PARTIAL, needs_acknowledgement: false }), batches: { items: [], has_more: false } })
    renderApp(['/import/batches/6'].slice(0, 0).concat(['/import']))
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByText(t('import.retry_hint_new'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.retry_hint'))).toBeNull()
  })

  it('the camera conflict text offers Assign later and Retry', () => {
    expect(t('import.err_camera_conflict')).toMatch(/Assign later/)
    expect(t('import.err_camera_conflict')).toMatch(/Retry copy/)
  })
})

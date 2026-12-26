import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ImportJob } from '../api/types'
import { t } from '../i18n'
import { LOGIN, SESSION, SIGNED_OUT, apiError, json, refusal, renderApp } from '../test/harness'
import { CARDS, COMPLETE, DISK, FAILED, PARTIAL, QUEUED, RUNNING, job, steps, summary } from './fixtures'
import { bodyOf, importBackend, posts } from './testutil'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const row = (name: string) => screen.getByText(name).closest('li')!

describe('an import that is going on', () => {
  it('shows files looked at (never "copied"), a class-driven bar and the four steps', async () => {
    importBackend({ jobs: [RUNNING] })
    const { container } = renderApp(['/import'])
    expect(await screen.findByText('30 of 120 files looked at')).toBeInTheDocument()
    expect(screen.getByText(t('import.progress_hint'))).toBeInTheDocument()
    expect(document.querySelector('.import-count')?.textContent).not.toMatch(/copied|checked/i)
    const bar = screen.getByRole('progressbar')
    expect(bar).toHaveAttribute('aria-valuenow', '25')
    expect(bar.firstElementChild).toHaveClass('import-progress__fill--p25')
    expect(container.querySelector('[style]')).toBeNull()
    expect(row(t('import.step_copy'))).toHaveAttribute('aria-current', 'step')
    expect(row(t('import.step_copy'))).toHaveTextContent(t('import.step_running'))
    expect(row(t('import.step_analyse'))).toHaveTextContent(t('import.step_pending'))
    expect(screen.getByText('CARD_A')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('D:\\cards')
  })

  it('before the files are counted it says scanning, never "0 of 0"', async () => {
    importBackend({ jobs: [job({ ...RUNNING, steps: steps(['running']) })] })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.scanning'))).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/0 of 0|NaN/)
  })

  it('after the copy step it says the later steps go on and offers no Stop', async () => {
    importBackend({ jobs: [job({ ...RUNNING, steps: steps(['problem', 'skipped', 'running'], { done: 120, total: 120, problems: 1 }) })] })
    renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.preparing_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.copy_ended'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.keep_connected'))).toBeNull()
    expect(row(t('import.step_copy'))).toHaveTextContent(t('import.step_problem'))
    expect(row(t('import.step_frames'))).toHaveTextContent(t('import.step_skipped'))
    expect(screen.queryByRole('button', { name: t('import.stop') })).toBeNull()
    expect(screen.getByText(t('import.stop_unavailable'))).toBeInTheDocument()
  })

  it('a queued import says it waits; the running one is shown first', async () => {
    importBackend({ jobs: [QUEUED] })
    const a = renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.queued_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.waiting'))).toBeInTheDocument()
    a.unmount()
    importBackend({ jobs: [job({ id: 8 }), RUNNING] })
    renderApp(['/import'])
    expect(await screen.findByText('30 of 120 files looked at')).toBeInTheDocument()
  })

  it('Stop asks once and ignores a second click', async () => {
    const b = importBackend({
      jobs: [RUNNING], extra: { 'POST /api/import/stop': () => json(202, { kind: 'import', batch_id: 15, job_id: 5 }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    const stop = await screen.findByRole('button', { name: t('import.stop') })
    await user.click(stop)
    await user.click(stop)
    expect(await screen.findByRole('button', { name: t('import.stopping') })).toBeDisabled()
    expect(posts(b)).toHaveLength(1)
  })

  it.each(['nothing_running', 'not_stoppable'])('a Stop that came too late (%s) shows no error', async (code) => {
    const b = importBackend({ jobs: [RUNNING], extra: { 'POST /api/import/stop': () => apiError(409, code) } })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.stop') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('polls that import, then shows its result, focuses the heading and stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let now = RUNNING
    const b = importBackend({ jobs: () => [now] })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files looked at')
    now = COMPLETE
    await tick(1100)
    const h = await screen.findByRole('heading', { name: t('import.verified_title') })
    await waitFor(() => expect(h).toHaveFocus())
    const calls = () => b.paths().filter((p) => p === '/api/imports/5').length
    const seen = calls()
    await tick(5000)
    expect(calls()).toBe(seen)
  })

  it('comes back after the session ended during the copy and the user signs in', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let alive = true
    importBackend({
      jobs: [RUNNING],
      extra: {
        'GET /api/status': () => (alive ? json(200, SESSION) : SIGNED_OUT()),
        'GET /api/imports/5': () => (alive ? json(200, RUNNING) : SIGNED_OUT()),
        'POST /api/login': () => { alive = true; return json(200, LOGIN) },
      },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files looked at')
    alive = false
    await tick(1200)
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
    await user.type(screen.getByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'pw')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    expect(await screen.findByText('30 of 120 files looked at')).toBeInTheDocument()
  })
})

describe('following the import that was started', () => {
  async function start(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    await user.click(screen.getByRole('button', { name: t('import.start_button') }))
  }

  it('a very fast import still opens its own result, not the newest one', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const mine = job({ id: 8, state: 'done', summary: summary(), steps: steps(['done', 'skipped', 'done', 'done']) })
    importBackend({
      jobs: [COMPLETE],
      extra: {
        'POST /api/imports': () => json(201, { job: job({ id: 8 }), created: true }),
        'GET /api/imports/8': () => json(200, mine),
      },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await start(user)
    await tick(1500)
    expect(await screen.findByRole('heading', { name: t('import.empty_title') })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: t('import.verified_title') })).toBeNull()
    expect(screen.queryByRole('button', { name: t('import.recheck_button') })).toBeNull()
  })

  it('"Import another card" goes to the start page and stays there', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let now = RUNNING
    importBackend({ jobs: () => [now] })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderApp(['/import'])
    await screen.findByText('30 of 120 files looked at')
    now = COMPLETE
    await tick(1100)
    await user.click(await screen.findByRole('button', { name: t('import.another') }))
    const h = await screen.findByRole('heading', { name: t('nav.import_sd') })
    await waitFor(() => expect(h).toHaveFocus())
    await tick(3000)
    expect(screen.getByRole('radiogroup')).toBeInTheDocument()
  })
})

describe('an import that needs attention', () => {
  it('opens by itself, names the first file and gives every problem a plain reason', async () => {
    importBackend({ jobs: [PARTIAL] })
    renderApp(['/import'])
    const h = await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })
    expect(h).toHaveTextContent('IMG_0007.JPG did not match the original. Keep the card connected.')
    await waitFor(() => expect(h).toHaveFocus())
    expect(screen.getByText(t('import.problem_hash_mismatch'))).toBeInTheDocument()
    expect(screen.getByText(t('import.problem_source_unreadable'))).toBeInTheDocument()
    expect(screen.getByText('Copied and checked: 8')).toBeInTheDocument()
    expect(screen.getByText('Not copied: 2')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('PermissionError')
  })

  it('does not open by itself once acknowledged', async () => {
    importBackend({ jobs: [{ ...PARTIAL, needs_acknowledgement: false }] })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.latest_title'))).toBeInTheDocument()
  })

  it('caps the list at 200 rows and says how many more there are', async () => {
    const problems = Array.from({ length: 200 }, (_, i) => ({ file: `DCIM/F${i}.JPG`, state: 'copy_failed', error: '' }))
    importBackend({ jobs: [job({ ...PARTIAL, problems, summary: summary({ problems: 250, partial: true }) })] })
    renderApp(['/import'])
    const list = await screen.findByRole('list', { name: t('import.problems_title') })
    expect(within(list).getAllByRole('listitem')).toHaveLength(200)
    expect(list).toHaveAttribute('tabindex', '0')
    expect(screen.getByText(t('import.problems_more', { n: 50 }))).toBeInTheDocument()
  })

  it('renders hostile file names as text only, in <bdi>', async () => {
    const evil = '<img src=x onerror=alert(1)><script>alert(2)\u202Egpj.exe\nlong' + 'x'.repeat(300)
    importBackend({ jobs: [job({ ...PARTIAL, problems: [{ file: `DCIM/${evil}`, state: 'hash_mismatch', error: '' }] })] })
    const { container } = renderApp(['/import'])
    await waitFor(() => expect(container.querySelector('h1 bdi')?.textContent).toBe(evil))
    expect(container.querySelector('script, img[src=x]')).toBeNull()
    expect(container.querySelector('.import-problem__file bdi')?.textContent).toBe(`DCIM/${evil}`)
  })

  it('Retry runs the same import again and follows it', async () => {
    let now: ImportJob = PARTIAL
    const again = job({ ...RUNNING, id: 6 })
    const b = importBackend({
      jobs: () => [now], extra: { 'POST /api/imports/6/retry': () => { now = again; return json(200, again) } },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.dblClick(await screen.findByRole('button', { name: t('import.retry') }))
    expect(await screen.findByText('30 of 120 files looked at')).toBeInTheDocument()
    expect(posts(b).map((p) => [p.path, p.init.body])).toEqual([['/api/imports/6/retry', undefined]])
  })

  it('a refused Retry explains itself; without can_retry there is no button', async () => {
    importBackend({ jobs: [PARTIAL], extra: { 'POST /api/imports/6/retry': () => refusal(400, 'this card is already being imported') } })
    const user = userEvent.setup()
    const a = renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.retry') }))
    expect(await screen.findByRole('alert')).toHaveTextContent(t('import.err_import_running'))
    a.unmount()
    importBackend({ jobs: [{ ...PARTIAL, can_retry: false }] })
    renderApp(['/import'])
    await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })
    expect(screen.queryByRole('button', { name: t('import.retry') })).toBeNull()
  })

  it('a failed import says which step failed, never the server text or a path', async () => {
    importBackend({ jobs: [FAILED] })
    const a = renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('import.failed_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.fail_copy'))).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('secret')
    a.unmount()
    importBackend({ jobs: [job({ ...FAILED, batch_id: 17, steps: steps(['done', 'skipped', 'failed'], { done: 9, total: 9 }) })] })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.fail_analyse'))).toBeInTheDocument()
    expect(screen.getByText(t('import.retry_hint_steps'))).toBeInTheDocument()
    expect(row(t('import.step_analyse'))).toHaveTextContent(t('import.step_failed'))
  })

  it('Acknowledge is for range officers and admins, and needs a reason', async () => {
    importBackend({ jobs: [PARTIAL], role: 'ranger' })
    const a = renderApp(['/import'])
    await screen.findByRole('heading', { name: /IMG_0007\.JPG/ })
    expect(screen.queryByRole('button', { name: t('import.ack_button') })).toBeNull()
    a.unmount()

    const b = importBackend({
      jobs: [PARTIAL], role: 'range_officer', extra: { 'POST /api/import/batches/16/acknowledge': () => json(200, {}) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    const ack = await screen.findByRole('button', { name: t('import.ack_button') })
    await user.type(screen.getByLabelText(t('import.ack_reason')), '   ')
    expect(ack).toBeDisabled()
    await user.type(screen.getByLabelText(t('import.ack_reason')), 'Card was damaged')
    await user.click(ack)
    expect(await screen.findByText(t('import.ack_done'))).toBeInTheDocument()
    expect(bodyOf(posts(b)[0].init)).toEqual({ reason: 'Card was damaged' })
  })

  it('Close returns to the start page and focuses its heading', async () => {
    importBackend({ jobs: [PARTIAL] })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.close') }))
    const h = await screen.findByRole('heading', { name: t('nav.import_sd') })
    await waitFor(() => expect(h).toHaveFocus())
    expect(screen.getByText(t('import.latest_title'))).toBeInTheDocument()
  })
})

describe('the result of one import', () => {
  const open = (j: ImportJob, extra: Parameters<typeof importBackend>[0] = {}) => {
    const b = importBackend({ jobs: [j], ...extra })
    return { b, ...renderApp([`/import/jobs/${j.id}`]) }
  }

  it('claims a match for a clean import, never "safe", and does not guess about a second copy', async () => {
    open(COMPLETE)
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
    expect(screen.getByText('120 files were copied and checked against the original.')).toBeInTheDocument()
    expect(screen.getByText(t('import.second_unknown'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.no_second_copy'))).toBeNull()
    expect(document.body.textContent).not.toMatch(/\bsafe\b/i)
  })

  it('files already in the project are counted apart and hold back the claim', async () => {
    open(job({ ...COMPLETE, summary: summary({ copied: 9, already_had: 3 }) }))
    expect(await screen.findByRole('heading', { name: t('import.done_title') })).toBeInTheDocument()
    expect(screen.getByText('9 files copied and checked, 3 already in the project.')).toBeInTheDocument()
  })

  it('a file that could not be opened for analysis is listed, with Retry', async () => {
    open(job({
      ...COMPLETE, can_retry: true, summary: summary({ copied: 9, not_processed: 1 }),
      problems: [{ file: 'DCIM/IMG_9001.JPG', state: 'not_analysed', error: 'the file could not be decoded' }],
    }))
    expect(await screen.findByRole('heading', { name: t('import.notes_title') })).toBeInTheDocument()
    expect(screen.getByText(t('import.problem_not_analysed'))).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.retry') })).toBeInTheDocument()
  })

  it('files left out are counted', async () => {
    open(job({ ...COMPLETE, summary: summary({ copied: 9, not_media: 4 }) }))
    expect(await screen.findByText('Left out (not a photo or video, or a link): 4')).toBeInTheDocument()
  })

  it('shows a known second copy, or why there is none', async () => {
    const sc = { verified: 120, total: 120, target_label: 'Backup disk', skipped_reason: null }
    const a = open({ ...COMPLETE, second_copy: sc })
    expect(await screen.findByText(t('import.second_verified', { verified: 120, total: 120 }))).toBeInTheDocument()
    a.unmount()
    open({ ...COMPLETE, second_copy: { ...sc, verified: 0, skipped_reason: 'target_gone' } })
    expect(await screen.findByText(t('import.no_second_copy'))).toBeInTheDocument()
    expect(screen.getByText(t('import.second_reason_target_gone'))).toBeInTheDocument()
  })

  it('makes a second copy only on a disk the server offers', async () => {
    const a = open(COMPLETE)
    await screen.findByRole('heading', { name: t('import.verified_title') })
    expect(screen.queryByLabelText(t('import.backup_pick'))).toBeNull()
    a.unmount()
    const { b } = open(COMPLETE, {
      cards: { ...CARDS, backup_targets: [DISK] },
      extra: { 'POST /api/import/batches/15/backup': () => json(202, { kind: 'backup', batch_id: 15, job_id: 9 }) },
    })
    const user = userEvent.setup()
    await user.selectOptions(await screen.findByLabelText(t('import.backup_pick')), 'bk-1')
    await user.click(screen.getByRole('button', { name: t('import.backup_make') }))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(bodyOf(posts(b)[0].init)).toEqual({ backup_id: 'bk-1' })
  })

  it('Re-check posts once, follows the task and shows its result', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let now: ImportJob = COMPLETE
    const { b } = open(COMPLETE, {
      jobs: () => [now],
      extra: { 'POST /api/import/batches/15/recheck': () => { now = { ...COMPLETE, activity: 'recheck' }; return json(202, { kind: 'recheck', batch_id: 15, job_id: null }) } },
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await user.click(await screen.findByRole('button', { name: t('import.recheck_button') }))
    expect(await screen.findByText(t('import.recheck_running'))).toBeInTheDocument()
    expect(screen.getByRole('button', { name: t('import.recheck_button') })).toBeDisabled()
    now = { ...COMPLETE, recheck: { checked: 120, problems: 2, at: '2027-01-02T11:00:00+00:00' } }
    await tick(1100)
    expect(await screen.findByText(/Last re-check: 120 files checked, 2 with problems/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: t('import.notes_title') })).toBeInTheDocument()
    expect(posts(b)).toHaveLength(1)
  })

  it('an unknown id says not found; a malformed one never reaches the API', async () => {
    importBackend()
    const a = renderApp(['/import/jobs/6'])
    expect(await screen.findByText(t('import.batch_bad_id'))).toBeInTheDocument()
    a.unmount()
    const b = importBackend()
    renderApp(['/import/jobs/abc'])
    expect(await screen.findByText(t('import.batch_bad_id'))).toBeInTheDocument()
    expect(b.paths().some((p) => p.startsWith('/api/import'))).toBe(false)
  })
})

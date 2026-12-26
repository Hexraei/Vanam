import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import { ApiError } from '../api/client'
import type { ImportJob } from '../api/types'
import { t } from '../i18n'
import { createQueryClient } from '../queryClient'
import { SIGNED_OUT, json, mockBackend } from '../test/harness'
import {
  canAcknowledge, canImport, canStop, describeApiError, describeFailure, describeProblem, headlineFor,
  mergeStatus, needsAcknowledgement, outcomeOf, percent, problemsTotal, stateLabel, useAcknowledge, useBackup, useJob,
  useRecheck, useRetryImport, useStartImport, useStopImport,
} from './data'
import { COMPLETE, FAILED, PARTIAL, QUEUED, RUNNING, job, statusFor, steps, summary } from './fixtures'
import { everyCopyMatches } from './VerifiedView'

const wrapper = (qc: QueryClient) => ({ children }: { children: ReactNode }) =>
  <QueryClientProvider client={qc}>{children}</QueryClientProvider>

describe('percent', () => {
  it.each([[0, 0, 0], [5, 0, 0], [Number.NaN, 4, 0], [1, Number.NaN, 0], [3, 9, 33], [12, 9, 100], [-2, 9, 0], [9, 9, 100]])(
    '%s of %s is %s', (done, total, want) => expect(percent(done, total)).toBe(want))
})

describe('roles', () => {
  it('match the server: protection cannot import, only range officers and admins acknowledge', () => {
    expect((['ranger', 'range_officer', 'protection', 'admin'] as const).map((r) => [canImport(r), canAcknowledge(r)]))
      .toEqual([[true, false], [true, true], [false, false], [true, true]])
  })
})

describe('what a job says', () => {
  it('is complete only with a summary that says nothing was left behind', () => {
    expect([QUEUED, RUNNING, COMPLETE, PARTIAL, FAILED].map(outcomeOf))
      .toEqual(['queued', 'running', 'complete', 'partial', 'failed'])
    expect(outcomeOf(job({ ...COMPLETE, summary: null }))).toBe('partial')
  })

  it('claims "every copy matches" only when nothing speaks against it', () => {
    const withSummary = (over: Parameters<typeof summary>[0]) => job({ ...COMPLETE, summary: summary(over) })
    const recheck = { at: '2027-01-02T11:00:00+00:00', checked: 12, problems: 0 }
    expect(everyCopyMatches(COMPLETE)).toBe(true)
    expect(everyCopyMatches(withSummary({ copied: 5, not_media: 2 }))).toBe(true)
    expect(everyCopyMatches(withSummary({}))).toBe(false) // empty
    expect(everyCopyMatches(withSummary({ copied: 9, not_processed: 1 }))).toBe(false)
    expect(everyCopyMatches(withSummary({ copied: 9, problems: 1 }))).toBe(false)
    expect(everyCopyMatches(PARTIAL)).toBe(false)
    expect(everyCopyMatches(job({ ...COMPLETE, summary: null }))).toBe(false)
    const dup = withSummary({ copied: 9, already_had: 3 })
    expect(everyCopyMatches(dup)).toBe(false)
    expect(everyCopyMatches({ ...dup, recheck })).toBe(true)
    expect(everyCopyMatches({ ...COMPLETE, recheck: { ...recheck, problems: 1 } })).toBe(false)
  })

  it('treats an unknown acknowledgement as missing, and believes the server when it says', () => {
    expect(needsAcknowledgement(PARTIAL)).toBe(true)
    expect(needsAcknowledgement({ ...PARTIAL, needs_acknowledgement: false })).toBe(false)
    expect(needsAcknowledgement(COMPLETE)).toBe(false)
  })

  it('offers Stop only when the server says the import can be stopped', () => {
    expect(canStop(RUNNING)).toBe(true)
    expect(canStop({ ...RUNNING, can_stop: false })).toBe(false)
    expect(canStop(job({ ...RUNNING, can_stop: undefined }))).toBe(false)
    expect(canStop(QUEUED)).toBe(false)
  })

  it('takes what /api/imports lacks from the batch status', () => {
    const sc = { verified: 3, total: 4, target_label: 'Backup', skipped_reason: null }
    const s = { ...statusFor(COMPLETE), second_copy: sc, needs_acknowledgement: true, can_stop: false }
    expect(mergeStatus(COMPLETE, s)).toMatchObject({
      second_copy: sc, needs_acknowledgement: true, can_stop: false, stopping: false, recheck: null, activity: null,
    })
    expect(mergeStatus(COMPLETE, { ...s, status: 'running', kind: 'backup' }).activity).toBe('backup')
    expect(mergeStatus(COMPLETE, { ...s, status: 'running', kind: 'recheck' }).activity).toBe('recheck')
    expect(mergeStatus(RUNNING, { ...s, status: 'running', kind: 'import', stopping: true }))
      .toMatchObject({ activity: null, stopping: true })
  })

  it('counts problems from the summary when the list was cut', () => {
    expect(problemsTotal(PARTIAL)).toBe(2)
    expect(problemsTotal(job({ ...PARTIAL, summary: summary({ problems: 250, not_processed: 3, partial: true }) }))).toBe(253)
    expect(problemsTotal(job({ ...PARTIAL, summary: null }))).toBe(2)
  })
})

describe('plain sentences', () => {
  it('describeProblem prefers a known code, then the state, then a generic line', () => {
    expect(describeProblem('copy_failed', 'original_missing (FileNotFoundError)')).toBe('import.problem_original_missing')
    expect(describeProblem('copy_failed', 'disk_full')).toBe('import.problem_disk_full')
    expect(describeProblem('source_unreadable', 'folder_unreadable (PermissionError)')).toBe('import.problem_folder_unreadable')
    expect(describeProblem('source_unreadable', 'file no longer present on source')).toBe('import.problem_file_missing')
    expect(describeProblem('copy_failed', 'cannot open D:\\secret')).toBe('import.problem_copy_failed')
    expect(describeProblem('not_analysed', 'the file could not be decoded')).toBe('import.problem_not_analysed')
    expect(describeProblem('brand_new')).toBe('import.problem_unknown')
  })

  it('a lost original never says "disk space"', () => {
    for (const k of ['import.problem_original_missing', 'import.problem_original_changed'] as const) {
      expect(t(k)).not.toMatch(/disk|space|room/i)
    }
  })

  it('every problem state of the server has a headline and a label', () => {
    for (const s of ['copy_failed', 'hash_mismatch', 'source_changed', 'source_unreadable', 'not_analysed']) {
      expect(headlineFor(s)).toBe(`import.headline_${s}`)
      expect(stateLabel(s)).toBe(`import.state_${s}`)
    }
    expect(headlineFor('zzz')).toBe('import.headline_other')
    expect(stateLabel('zzz')).toBe('import.state_other')
  })

  it('a failure is explained by the step that failed', () => {
    expect(describeFailure(FAILED)).toBe('import.fail_copy')
    expect(describeFailure(job({ ...FAILED, steps: steps(['done', 'skipped', 'failed']) }))).toBe('import.fail_analyse')
    expect(describeFailure(job({ ...FAILED, steps: steps(['done', 'done', 'done', 'failed']) }))).toBe('import.fail_group')
    expect(describeFailure(job({ ...FAILED, steps: steps(['running']) }))).toBe('import.fail_unexpected')
  })

  it('API errors become plain messages, never the server text', () => {
    expect(describeApiError(new ApiError(403, 'outside_allowed_roots', 'secret'))).toBe('import.err_outside_allowed_roots')
    expect(describeApiError(new ApiError(403, 'http_error', 'secret'))).toBe('import.err_forbidden')
    expect(describeApiError(new ApiError(404, 'http_error', 'secret'))).toBe('import.err_not_found')
    expect(describeApiError(new ApiError(0, 'network_error', 'x'))).toBe('import.err_network')
    expect(describeApiError(new Error('boom'))).toBe('import.err_unexpected')
  })
})

describe('useJob polling', () => {
  beforeEach(() => { vi.useFakeTimers({ toFake: ['setInterval', 'setTimeout', 'clearInterval', 'clearTimeout'] }) })
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
  const start = async (answer: () => Response) => {
    // A job with a batch also asks the batch route, as the real page does; calls() counts the job route.
    let last = QUEUED
    const b = mockBackend({
      'GET /api/imports/5': () => { const r = answer(); void r.clone().json().then((j: ImportJob) => { last = j }); return r },
      'GET /api/import/batches/15': () => json(200, statusFor(last)),
    })
    const { result } = renderHook(() => useJob(5), { wrapper: wrapper(createQueryClient()) })
    await act(() => vi.advanceTimersByTimeAsync(10))
    return { result, calls: () => b.paths().filter((p) => p === '/api/imports/5').length }
  }

  it('asks every second while queued or running and stops at the end', async () => {
    const answers = [QUEUED, RUNNING, COMPLETE]
    const { result, calls } = await start(() => json(200, answers.shift() ?? COMPLETE))
    expect(result.current.data?.state).toBe('queued')
    await act(() => vi.advanceTimersByTimeAsync(1000))
    await act(() => vi.advanceTimersByTimeAsync(1000))
    expect(result.current.data?.state).toBe('done')
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(calls()).toBe(3)
  })

  it.each([['done', COMPLETE], ['partial', PARTIAL], ['failed', FAILED]])('never polls a %s import', async (_n, j) => {
    const { calls } = await start(() => json(200, j))
    await act(() => vi.advanceTimersByTimeAsync(6000))
    expect(calls()).toBe(1)
  })

  it('goes on while a re-check of a finished import runs', async () => {
    const { calls } = await start(() => json(200, { ...COMPLETE, activity: 'recheck' }))
    await act(() => vi.advanceTimersByTimeAsync(2100))
    expect(calls()).toBe(3)
  })

  it('stops when the session is over and does not start again on focus', async () => {
    let n = 0
    const { calls } = await start(() => (++n === 1 ? json(200, RUNNING) : SIGNED_OUT()))
    await act(() => vi.advanceTimersByTimeAsync(7000))
    act(() => { window.dispatchEvent(new Event('focus')) })
    await act(() => vi.advanceTimersByTimeAsync(10))
    expect(calls()).toBe(2)
  })
})

describe('writes', () => {
  afterEach(() => vi.unstubAllGlobals())
  const started = { kind: 'import', batch_id: 15, job_id: 2 }
  async function send<V>(route: string, use: () => { mutateAsync(v: V): Promise<unknown> }, value: V) {
    const b = mockBackend({ [`POST ${route}`]: () => json(202, route.endsWith('retry') ? QUEUED : route === '/api/imports' ? { job: QUEUED, created: true } : started) })
    const { result } = renderHook(use, { wrapper: wrapper(createQueryClient()) })
    await act(async () => { await result.current.mutateAsync(value) })
    const body = (b.fetch.mock.calls[0][1] as RequestInit).body
    return { paths: b.paths(), body: body === undefined ? undefined : JSON.parse(String(body)) as unknown }
  }

  it('each one posts to its own route with the agreed body', async () => {
    const start = { source: 'D:\\c', camera: null, label: null }
    expect(await send('/api/imports', useStartImport, start)).toEqual({ paths: ['/api/imports'], body: start })
    expect(await send('/api/imports/6/retry', useRetryImport, 6)).toEqual({ paths: ['/api/imports/6/retry'], body: undefined })
    expect(await send('/api/import/stop', useStopImport, undefined)).toEqual({ paths: ['/api/import/stop'], body: undefined })
    expect(await send('/api/import/batches/15/recheck', useRecheck, 15))
      .toEqual({ paths: ['/api/import/batches/15/recheck'], body: undefined })
    expect(await send('/api/import/batches/15/backup', useBackup, { batchId: 15, backupId: 'bk-1' }))
      .toEqual({ paths: ['/api/import/batches/15/backup'], body: { backup_id: 'bk-1' } })
    expect(await send('/api/import/batches/16/acknowledge', useAcknowledge, { batchId: 16, reason: 'Bad card' }))
      .toEqual({ paths: ['/api/import/batches/16/acknowledge'], body: { reason: 'Bad card' } })
  })
})

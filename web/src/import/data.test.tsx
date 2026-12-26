import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import { createQueryClient } from '../queryClient'
import { t } from '../i18n'
import { ApiError } from '../api/client'
import { COMPLETE, PARTIAL, RUNNING, NONE, status } from './fixtures'
import { json, apiError, mockBackend } from '../test/harness'
import {
  describeApiError, describeFailure, describeProblem, headlineFor, percent, stateLabel,
  useAcknowledge, useBackup, useImportCurrent, useRecheck, useStartImport, useStopImport,
} from './data'

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) =>
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
}

describe('percent', () => {
  it('is 0 for total 0 and never NaN', () => {
    expect(percent(0, 0)).toBe(0)
    expect(percent(5, 0)).toBe(0)
    expect(percent(Number.NaN, 4)).toBe(0)
    expect(percent(1, Number.NaN)).toBe(0)
  })
  it('rounds and clamps', () => {
    expect(percent(3, 9)).toBe(33)
    expect(percent(12, 9)).toBe(100)
    expect(percent(-2, 9)).toBe(0)
    expect(percent(9, 9)).toBe(100)
  })
})

describe('plain sentences', () => {
  it('describeProblem maps known codes, falls back to the state, then to a generic line', () => {
    expect(describeProblem('hash_mismatch')).toBe('import.problem_hash_mismatch')
    expect(describeProblem('link_not_followed', 'skipped_type')).toBe('import.problem_link_not_followed')
    expect(describeProblem('odd_code', 'copy_failed')).toBe('import.problem_copy_failed')
    expect(describeProblem('odd_code')).toBe('import.problem_unknown')
  })
  it('names every problem state in a headline', () => {
    for (const s of ['copy_failed', 'hash_mismatch', 'source_changed', 'source_unreadable', 'skipped_type'] as const) {
      expect(t(headlineFor(s), { file: 'A.JPG' })).toContain('A.JPG')
    }
  })
  it('maps API errors and failures without leaking server text', () => {
    expect(describeApiError(new ApiError(409, 'import_running', 'secret path C:\\x'))).toBe('import.err_import_running')
    expect(describeApiError(new ApiError(409, 'project_busy', 'x'))).toBe('import.err_project_busy')
    expect(describeApiError(new ApiError(500, 'import_failed', 'x'))).toBe('import.err_import_failed')
    expect(describeApiError(new ApiError(0, 'network_error', 'x'))).toBe('import.err_network')
    expect(describeApiError(new Error('boom'))).toBe('import.err_unexpected')
    expect(describeFailure('stopped')).toBe('import.fail_stopped')
    expect(describeFailure('server_stopped')).toBe('import.fail_server_stopped')
    expect(describeFailure('unexpected')).toBe('import.fail_unexpected')
    expect(describeFailure(null)).toBe('import.fail_unexpected')
    expect(stateLabel('hash_mismatch')).toBe('import.state_hash_mismatch')
    expect(stateLabel('zzz')).toBe('import.state_other')
  })
})

describe('useImportCurrent polling', () => {
  beforeEach(() => { vi.useFakeTimers({ toFake: ['setInterval', 'setTimeout', 'clearInterval', 'clearTimeout'] }) })
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

  const calls = (b: ReturnType<typeof mockBackend>) =>
    b.paths().filter((p) => p === '/api/import/current').length

  it('polls every second while running and stops at a terminal state', async () => {
    let n = 0
    const b = mockBackend({
      'GET /api/import/current': () => json(200, ++n < 3 ? RUNNING : COMPLETE),
      'GET /api/import/batches': () => json(200, { items: [], has_more: false }),
      'GET /api/import/options': () => json(200, { }),
    })
    const { result } = renderHook(() => useImportCurrent(), { wrapper: wrapper(createQueryClient()) })
    await act(() => vi.advanceTimersByTimeAsync(10))
    expect(result.current.data?.status).toBe('running')
    await act(() => vi.advanceTimersByTimeAsync(1000))
    await act(() => vi.advanceTimersByTimeAsync(1000))
    expect(result.current.data?.status).toBe('complete')
    const seen = calls(b)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(calls(b)).toBe(seen)
  })

  it.each(['none', 'complete', 'partial', 'interrupted', 'failed'] as const)(
    'never polls for %s', async (s) => {
      const body = s === 'none' ? NONE : s === 'partial' ? PARTIAL : status({ ...COMPLETE, status: s })
      const b = mockBackend({ 'GET /api/import/current': () => json(200, body) })
      renderHook(() => useImportCurrent(), { wrapper: wrapper(createQueryClient()) })
      await act(() => vi.advanceTimersByTimeAsync(6000))
      expect(calls(b)).toBe(1)
    })

  it('stops polling after a 401 and does not refetch on focus', async () => {
    let n = 0
    const b = mockBackend({
      'GET /api/import/current': () => (++n === 1 ? json(200, RUNNING) : apiError(401, 'not_authenticated')),
    })
    renderHook(() => useImportCurrent(), { wrapper: wrapper(createQueryClient()) })
    await act(() => vi.advanceTimersByTimeAsync(1100))
    await act(() => vi.advanceTimersByTimeAsync(6000))
    expect(calls(b)).toBe(2)
    act(() => { window.dispatchEvent(new Event('focus')) })
    await act(() => vi.advanceTimersByTimeAsync(10))
    expect(calls(b)).toBe(2)
  })
})

describe('mutations invalidate the right keys', () => {
  afterEach(() => vi.unstubAllGlobals())

  function setup() {
    const qc = createQueryClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')
    const keys = () => spy.mock.calls.map((c) => JSON.stringify(c[0]?.queryKey))
    return { qc, keys }
  }
  const started = { kind: 'import', batch_id: 5, job_id: 2 }

  it('start invalidates the import queries, the session and notices', async () => {
    const b = mockBackend({ 'POST /api/import': () => json(202, started) })
    const { qc, keys } = setup()
    const { result } = renderHook(() => useStartImport(), { wrapper: wrapper(qc) })
    await act(() => result.current.mutateAsync({ source_id: 's', camera: null, label: null, backup_id: null }))
    expect(JSON.parse(String(b.fetch.mock.calls[0][1]?.body))).toEqual(
      { source_id: 's', camera: null, label: null, backup_id: null })
    expect(keys()).toEqual(expect.arrayContaining(['["import"]', '["session"]', '["notices"]']))
  })

  it('stop refreshes the current status', async () => {
    mockBackend({ 'POST /api/import/stop': () => json(202, started) })
    const { qc, keys } = setup()
    const { result } = renderHook(() => useStopImport(), { wrapper: wrapper(qc) })
    await act(() => result.current.mutateAsync())
    await waitFor(() => expect(keys()).toContain('["import","current"]'))
  })

  it.each([
    ['recheck', '/api/import/batches/5/recheck'],
    ['backup', '/api/import/batches/5/backup'],
  ])('%s posts to the batch route', async (which, path) => {
    const b = mockBackend({ [`POST ${path}`]: () => json(202, started) })
    const { qc, keys } = setup()
    const r1 = renderHook(() => useRecheck(), { wrapper: wrapper(qc) })
    const r2 = renderHook(() => useBackup(), { wrapper: wrapper(qc) })
    await act(() => which === 'recheck' ? r1.result.current.mutateAsync(5)
      : r2.result.current.mutateAsync({ batchId: 5, backupId: 'bk-1' }))
    expect(b.paths()).toEqual([path])
    expect(keys()).toContain('["import"]')
  })

  it('acknowledge sends the reason and invalidates', async () => {
    const b = mockBackend({ 'POST /api/import/batches/6/acknowledge': () => json(200, PARTIAL) })
    const { qc, keys } = setup()
    const { result } = renderHook(() => useAcknowledge(), { wrapper: wrapper(qc) })
    await act(() => result.current.mutateAsync({ batchId: 6, reason: 'Card was bad' }))
    expect(JSON.parse(String(b.fetch.mock.calls[0][1]?.body))).toEqual({ reason: 'Card was bad' })
    expect(keys()).toContain('["import"]')
  })
})

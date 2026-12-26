import { describe, expect, it } from 'vitest'
import { ApiError } from './api/client'
import { createQueryClient } from './queryClient'

describe('query client defaults', () => {
  const q = createQueryClient().getDefaultOptions().queries!
  const retry = q.retry as (n: number, e: unknown) => boolean

  it('does not refetch on window focus', () => expect(q.refetchOnWindowFocus).toBe(false))

  it.each([400, 401, 403, 404, 422])('never retries %s', (status) => {
    expect(retry(0, new ApiError(status, 'x', 'x'))).toBe(false)
  })

  it('retries other errors at most once', () => {
    expect(retry(0, new ApiError(500, 'x', 'x'))).toBe(true)
    expect(retry(1, new ApiError(500, 'x', 'x'))).toBe(false)
    expect(retry(0, new ApiError(0, 'network_error', 'x'))).toBe(true)
  })
})

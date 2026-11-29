import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ImportJob, Session } from '../api/types'
import { renderWith } from '../test/render'
import { Cards } from './Cards'

const officer: Session = { user: { id: 3, name: 'oviya', role: 'range_officer' }, csrf: 'c'.repeat(32) }

function job(over: Partial<ImportJob> = {}): ImportJob {
  return {
    id: 1, state: 'done', source: '/media/oviya/CARD1', camera: null, label: null,
    created_at: '2026-11-29T08:00:00Z', started_at: '2026-11-29T08:00:01Z',
    finished_at: '2026-11-29T08:02:00Z', error: null, waiting: null, batch_id: 5,
    steps: [{ name: 'copy', state: 'done' }, { name: 'frames', state: 'skipped' },
            { name: 'analyse', state: 'done' }, { name: 'group', state: 'done' }],
    summary: { copied: 34, already_had: 2, not_media: 0, problems: 0, partial: false,
               new_events: 3, protection_events: 1, events_in_review: 3,
               events_not_fully_analysed: 0 },
    problems: [], can_retry: false, ...over,
  }
}

function stubApi(jobs: ImportJob[]) {
  const posts: { path: string, body: unknown }[] = []
  const fetchMock = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://localhost')
    const json = (b: unknown, status = 200) =>
      new Response(JSON.stringify(b), { status, headers: { 'Content-Type': 'application/json' } })
    if (url.pathname === '/api/imports/cards') return json({ cards: [] })
    if (url.pathname === '/api/imports' && init?.method === 'POST') {
      posts.push({ path: url.pathname, body: JSON.parse(String(init.body)) })
      return json({ job: job({ id: 9 }), created: true }, 201)
    }
    const retryMatch = /^\/api\/imports\/(\d+)\/retry$/.exec(url.pathname)
    if (retryMatch && init?.method === 'POST') {
      posts.push({ path: url.pathname, body: null })
      return json(job({ id: Number(retryMatch[1]), state: 'queued' }))
    }
    return json({ jobs })
  })
  vi.stubGlobal('fetch', fetchMock)
  return posts
}

afterEach(() => vi.unstubAllGlobals())

describe('Cards', () => {
  it('lists imports with their steps and plain-language summary', async () => {
    stubApi([job()])
    renderWith(<Cards />, { session: officer })
    expect(await screen.findByText('CARD1')).toBeTruthy()
    expect(await screen.findByText('34 new photos copied and checked')).toBeTruthy()
    expect(screen.getByText('3 new events formed')).toBeTruthy()
    expect(screen.getByText(/only the protection team can see them/)).toBeTruthy()
    expect(screen.getByText(/Copy photos/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull()
  })

  it('shows the error and a working Retry for a failed import', async () => {
    const posts = stubApi([job({ state: 'failed', error: 'Card removed mid-copy.',
                                 can_retry: true, summary: null })])
    renderWith(<Cards />, { session: officer })
    expect(await screen.findByText('Card removed mid-copy.')).toBeTruthy()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(posts.some((p) => p.path === '/api/imports/1/retry')).toBe(true))
  })

  it('submits a typed path as a new import', async () => {
    const posts = stubApi([])
    renderWith(<Cards />, { session: officer })
    await userEvent.type(screen.getByLabelText('Card or folder path'), '/media/oviya/CARD2')
    await userEvent.type(screen.getByLabelText('Camera (optional)'), 'CAM-01')
    await userEvent.click(screen.getByRole('button', { name: 'Import and prepare' }))
    await waitFor(() => expect(posts.some((p) => p.path === '/api/imports')).toBe(true))
    expect(posts.find((p) => p.path === '/api/imports')?.body)
      .toEqual({ source: '/media/oviya/CARD2', camera: 'CAM-01' })
  })
})

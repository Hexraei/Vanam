import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { QueueRow, QueueState, TriageSummary } from '../api/types'
import { renderWith } from '../test/render'
import { Queue } from './Queue'

function row(over: Partial<QueueRow> & { event_id: number }): QueueRow {
  return { priority: 'normal', start_utc: null, camera: 'CAM1', top: null, chips: [],
           thumb_frame_id: null, ...over }
}

/** Serve GET /api/queue by its state parameter; a missing state answers with no rows. */
function stubQueue(byState: Partial<Record<QueueState, QueueRow[]>>, pendingAll?: QueueRow[],
                   extra: { triage?: TriageSummary, cameras?: string[] } = {}) {
  const fetchMock = vi.fn(async (input: string) => {
    const url = new URL(input, 'http://localhost')
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } })
    if (url.pathname === '/api/triage') return json(extra.triage ?? { empty: 0, species: [] })
    if (url.pathname === '/api/queue/cameras') return json(extra.cameras ?? [])
    const state = url.searchParams.get('state') as QueueState
    const camera = url.searchParams.get('camera')
    let rows = byState[state] ?? []
    if (state === 'pending' && !camera && pendingAll) rows = pendingAll
    return new Response(JSON.stringify(rows), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('Queue', () => {
  it('groups rows protection first', async () => {
    stubQueue({ pending: [
      row({ event_id: 1, priority: 'normal' }),
      row({ event_id: 2, priority: 'protection' }),
      row({ event_id: 3, priority: 'uncertain' }),
      row({ event_id: 4, priority: 'low' }),
    ] })
    renderWith(<Queue />, { path: '/review' })
    await screen.findAllByRole('link', { name: /CAM1/ })
    const hrefs = screen.getAllByRole('link', { name: /CAM1/ }).map((a) => a.getAttribute('href'))
    expect(hrefs).toEqual(['/review/2', '/review/3', '/review/1', '/review/4'])
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual(['Protection', 'Unsure', 'Normal', 'Low'])
  })

  it('empty queue shows All done and no Start button', async () => {
    stubQueue({})
    renderWith(<Queue />, { path: '/review' })
    expect(await screen.findByText('All done')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Start' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Start' })).toBeNull()
  })

  it('Start links to the first row of the current tab', async () => {
    stubQueue({ pending: [row({ event_id: 7, priority: 'normal' })],
                skipped: [row({ event_id: 9, priority: 'normal' })] })
    renderWith(<Queue />, { path: '/review' })
    expect(await screen.findByRole('link', { name: 'Start' })).toHaveAttribute('href', '/review/7')
  })

  it('Second review tab hidden when empty', async () => {
    stubQueue({ pending: [row({ event_id: 1 })], second_review: [] })
    renderWith(<Queue />, { path: '/review' })
    await screen.findByRole('link', { name: 'Start' })
    expect(screen.getByRole('tab', { name: 'To review' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Skipped' })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Second review' })).toBeNull()
  })

  it('Second review tab shown when it has rows, linking with mode', async () => {
    stubQueue({ pending: [], second_review: [row({ event_id: 5 })] })
    renderWith(<Queue />, { path: '/review' })
    const tab = await screen.findByRole('tab', { name: 'Second review' })
    tab.click()
    const list = await screen.findByRole('link', { name: /CAM1/ })
    expect(list).toHaveAttribute('href', '/review/5?mode=second_review')
    expect(within(list).getByText('CAM1')).toBeInTheDocument()
  })

  it('offers grid triage for likely-empty events and species bursts', async () => {
    stubQueue({ pending: [row({ event_id: 1 })] }, undefined, { triage: { empty: 12, species: [
      { raw: 'axis axis', count: 5, label: { key: 'axis axis', common: 'Spotted deer', scientific: 'Axis axis', raw: 'axis axis' } },
    ] } })
    renderWith(<Queue />, { path: '/review' })
    const empty = await screen.findByRole('link', { name: /no animal found.*12/i })
    expect(empty).toHaveAttribute('href', '/triage?kind=empty')
    expect(screen.getByRole('link', { name: /spotted deer.*5/i }))
      .toHaveAttribute('href', '/triage?kind=species&label=axis+axis')
  })

  it('no grid section when nothing qualifies', async () => {
    stubQueue({ pending: [row({ event_id: 1 })] })
    renderWith(<Queue />, { path: '/review' })
    await screen.findAllByRole('link', { name: /CAM1/ })
    expect(screen.queryByRole('link', { name: /no animal found/i })).toBeNull()
  })

  it('loads the queue a page at a time', async () => {
    const many = Array.from({ length: 200 }, (_, i) => row({ event_id: i + 1 }))
    const fetchMock = stubQueue({ pending: many })
    renderWith(<Queue />, { path: '/review' })
    await userEvent.click(await screen.findByRole('button', { name: /show more/i }))
    await waitFor(() => expect(fetchMock.mock.calls.map(([u]) => String(u)))
      .toContain('/api/queue?state=pending&limit=400'))
    expect(fetchMock.mock.calls.map(([u]) => String(u))).toContain('/api/queue?state=pending&limit=200')
  })

  it('camera menu comes from the server, not the loaded page', async () => {
    stubQueue({ pending: [row({ event_id: 1 })] }, undefined, { cameras: ['CAM1', 'CAM9'] })
    renderWith(<Queue />, { path: '/review' })
    expect(await screen.findByRole('option', { name: 'CAM9' })).toBeInTheDocument()
  })
})

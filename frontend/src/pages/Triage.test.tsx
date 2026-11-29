import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { QueueRow } from '../api/types'
import { renderWith } from '../test/render'
import { Triage } from './Triage'

const row = (id: number): QueueRow => ({
  event_id: id, priority: 'normal', start_utc: '2026-01-02T01:00:00+00:00', camera: 'C1',
  chips: [], thumb_frame_id: id * 10, top: null,
})

type Call = { url: string, method: string, body: unknown }

function stubApi(rows: QueueRow[], decide: unknown = null) {
  const calls: Call[] = []
  const json = (b: unknown) => new Response(JSON.stringify(b), {
    status: 200, headers: { 'Content-Type': 'application/json' } })
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url: String(url), method, body: init?.body ? JSON.parse(String(init.body)) : null })
    if (String(url).startsWith('/api/triage/events')) return json({ total: rows.length + 40, rows })
    if (String(url) === '/api/triage/decide') {
      const ids = (JSON.parse(String(init?.body)) as { event_ids: number[] }).event_ids
      return json(decide ?? { saved: ids.map((e) => ({ event_id: e, action_id: e + 100 })), refused: [] })
    }
    if (String(url) === '/api/triage/undo') return json({ undone: [1], refused: [] })
    return json({})
  }))
  return calls
}

const posts = (calls: Call[]) => calls.filter((c) => c.method === 'POST')

afterEach(() => vi.unstubAllGlobals())

describe('Triage grid', () => {
  it('shows a tile per event and nothing is pulled out at first', async () => {
    stubApi([row(1), row(2), row(3)])
    renderWith(<Triage />, { path: '/triage?kind=empty' })
    const tiles = await screen.findAllByRole('button', { pressed: false })
    expect(tiles).toHaveLength(3)
    expect(screen.getByRole('button', { name: /mark 3 empty/i })).toBeEnabled()
    expect(screen.getByText(/3 of 43/)).toBeInTheDocument()
  })

  it('Space pulls the focused tile out of the batch; Enter saves the rest', async () => {
    const calls = stubApi([row(1), row(2), row(3)])
    renderWith(<Triage />, { path: '/triage?kind=empty' })
    await screen.findAllByRole('button', { pressed: false })
    await userEvent.keyboard('{ArrowRight}{ }')
    expect(screen.getAllByRole('button', { pressed: true })).toHaveLength(1)
    expect(screen.getByRole('button', { name: /mark 2 empty/i })).toBeInTheDocument()
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(posts(calls)).toHaveLength(1))
    expect(posts(calls)[0].body).toEqual({ kind: 'empty', event_ids: [1, 3] })
  })

  it('a batch can be undone with U', async () => {
    const calls = stubApi([row(1)])
    renderWith(<Triage />, { path: '/triage?kind=empty' })
    await screen.findAllByRole('button', { pressed: false })
    await userEvent.keyboard('{Enter}')
    expect(await screen.findByText(/saved 1/i)).toBeInTheDocument()
    await userEvent.keyboard('u')
    await waitFor(() => expect(posts(calls)).toHaveLength(2))
    expect(posts(calls)[1]).toMatchObject(
      { url: '/api/triage/undo', body: { actions: [{ event_id: 1, action_id: 101 }] } })
  })

  it('species burst confirms the burst label', async () => {
    const calls = stubApi([row(4), row(5)])
    renderWith(<Triage />, { path: '/triage?kind=species&label=axis%20axis' })
    await screen.findAllByRole('button', { pressed: false })
    await userEvent.click(screen.getByRole('button', { name: /confirm 2 as/i }))
    await waitFor(() => expect(posts(calls)).toHaveLength(1))
    expect(posts(calls)[0].body).toEqual({ kind: 'species', label: 'axis axis', event_ids: [4, 5] })
    expect(calls[0].url).toBe('/api/triage/events?kind=species&limit=60&label=axis+axis')
  })

  it('reports events the server left unchanged', async () => {
    stubApi([row(1), row(2)], { saved: [{ event_id: 1, action_id: 9 }],
                                refused: [{ event_id: 2, error: 'no longer fits this grid' }] })
    renderWith(<Triage />, { path: '/triage?kind=empty' })
    await screen.findAllByRole('button', { pressed: false })
    await userEvent.keyboard('{Enter}')
    expect(await screen.findByText(/1 changed meanwhile/i)).toBeInTheDocument()
  })

  it('Z enlarges the focused tile and Escape closes it', async () => {
    stubApi([row(1), row(2)])
    renderWith(<Triage />, { path: '/triage?kind=empty' })
    await screen.findAllByRole('button', { pressed: false })
    await userEvent.keyboard('z')
    expect(screen.getByRole('dialog').querySelector('img')?.getAttribute('src')).toBe('/api/frames/10')
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

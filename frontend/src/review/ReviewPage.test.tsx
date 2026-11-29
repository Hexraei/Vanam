import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventDetail } from '../api/types'
import { renderWith } from '../test/render'
import { ReviewPage } from './ReviewPage'

function detail(over: Partial<EventDetail> = {}): EventDetail {
  return {
    id: 5, priority: 'normal', camera: 'CAM-01', start_utc: '2026-03-01T18:00:00+00:00',
    end_utc: null, review_state: 'pending', chips: [], blind: false, mode: 'review',
    frames: [{ id: 50, t_offset_s: null, boxes: [] }],
    suggestions: [
      { id: 11, rank: 1, score: 0.8234,
        label: { key: 'deer', common: 'Deer', scientific: null, raw: 'deer' } },
      { id: 12, rank: 2, score: 0.41,
        label: { key: 'sus scrofa', common: 'Wild boar', scientific: 'Sus scrofa', raw: 'sus scrofa' } },
    ],
    standing: null, next_event_id: 6, ...over,
  }
}

type Handler = (url: URL, init?: RequestInit) => Response | Promise<Response>
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function stub(handler: Handler) {
  const fn = vi.fn((input: string, init?: RequestInit) =>
    handler(new URL(input, 'http://localhost'), init))
  vi.stubGlobal('fetch', fn)
  return fn
}

function renderReview(path = '/review/5') {
  return renderWith(<p>fallback</p>, {
    path,
    routes: <>
      <Route path="/review/:id" element={<ReviewPage />} />
      <Route path="/review" element={<p>queue page</p>} />
    </>,
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('ReviewPage', () => {
  it('no suggestion is pre-ticked', async () => {
    stub(() => json(detail()))
    renderReview()
    const boxes = await screen.findAllByRole('checkbox')
    expect(boxes).toHaveLength(2)
    for (const b of boxes) expect(b).not.toBeChecked()
  })

  it('double Enter while saving sends one request', async () => {
    let release: (r: Response) => void = () => undefined
    const fetchMock = stub((_url, init) => {
      if (init?.method === 'POST') return new Promise<Response>((r) => { release = r })
      return json(detail())
    })
    renderReview()
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('1')
    expect(screen.getAllByRole('checkbox')[0]).toBeChecked()
    await userEvent.keyboard('{Enter}{Enter}')
    const posts = () => fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')
    expect(posts()).toHaveLength(1)
    expect(JSON.parse(String(posts()[0][1]?.body))).toEqual(
      { kind: 'confirm', labels: ['deer'], wrong_ids: [], expected_action_id: null })
    expect(screen.getByRole('button', { name: /confirm/i })).toBeDisabled()
    await act(async () => release(json({ action_id: 1, next_event_id: 6 })))
  })

  it('blind event enables only Skip', async () => {
    stub(() => json(detail({ blind: true, frames: [], suggestions: [], chips: ['no_images_yet'] })))
    renderReview()
    expect(await screen.findByText('No images yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /skip/i })).toBeEnabled()
    for (const name of [/confirm/i, /wrong/i, /empty/i]) {
      expect(screen.getByRole('button', { name })).toBeDisabled()
    }
  })

  it('score tooltip says "model score, not a probability"', async () => {
    stub(() => json(detail()))
    renderReview()
    const score = await screen.findByText('0.82')
    expect(score).toHaveAttribute('title', 'model score, not a probability')
  })

  it('restricted 404 shows queue, not an error page', async () => {
    stub(() => json({ detail: 'event not found' }, 404))
    renderReview()
    expect(await screen.findByText('queue page')).toBeInTheDocument()
  })
})

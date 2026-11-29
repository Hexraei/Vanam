import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, useLocation } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventDetail, LabelView } from '../api/types'
import { renderWith } from '../test/render'
import { ReviewPage } from './ReviewPage'
import { UndoToast } from './UndoToast'
import { clearUndo } from './undoStore'

const deer: LabelView = { key: 'deer', common: 'Deer', scientific: null, raw: 'deer' }
const SPECIES: LabelView[] = [
  { key: 'axis axis', common: 'chital', scientific: 'axis axis', raw: 'axis axis' },
  { key: 'rusa unicolor', common: 'sambar', scientific: 'rusa unicolor', raw: 'rusa unicolor' },
]

function detail(id: number, over: Partial<EventDetail> = {}): EventDetail {
  return {
    id, priority: 'normal', camera: 'CAM-01', start_utc: null, end_utc: null,
    review_state: 'pending', chips: [], blind: false, mode: 'review',
    frames: [{ id: id * 10, t_offset_s: null,
               boxes: [{ detection_id: 70, category: 'animal', conf: 0.9, bbox: [0.1, 0.1, 0.3, 0.3] }] }],
    suggestions: [{ id: 11, rank: 1, score: 0.5, label: deer }],
    standing: null, next_event_id: id + 1, ...over,
  }
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** Serves event details, species search and the write routes; records every call. */
function stubApi(details: Record<number, EventDetail>) {
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://localhost')
    const m = url.pathname.match(/^\/api\/events\/(\d+)(\/[\w-]+)?$/)
    if (url.pathname === '/api/species') {
      const q = (url.searchParams.get('q') ?? '').toLowerCase()
      return json(SPECIES.filter((s) => `${s.common} ${s.scientific}`.includes(q)))
    }
    if (m && init?.method === 'POST') {
      const id = Number(m[1])
      if (m[2] === '/undo') return json({ action_id: 9 })
      return json({ action_id: 1, agrees: true, next_event_id: details[id]?.next_event_id ?? null })
    }
    if (m) return details[Number(m[1])] ? json(details[Number(m[1])]) : json({ detail: 'x' }, 404)
    return json({})
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

const posts = (fn: ReturnType<typeof stubApi>) => fn.mock.calls
  .filter(([, init]) => init?.method === 'POST')
  .map(([url, init]) => ({ url: String(url), body: init?.body ? JSON.parse(String(init.body)) : null }))

function Where() {
  const loc = useLocation()
  return <span data-testid="where">{loc.pathname}{loc.search}</span>
}

function renderAt(path: string) {
  const page = <><ReviewPage /><UndoToast /><Where /></>
  return renderWith(<p>fallback</p>, {
    path,
    routes: <>
      <Route path="/review/:id" element={page} />
      <Route path="/review" element={<><p>queue page</p><UndoToast /><Where /></>} />
    </>,
  })
}

afterEach(() => { vi.unstubAllGlobals(); clearUndo() })

describe('review flow', () => {
  it("Wrong opens What is it? with Can't tell", async () => {
    const fetchMock = stubApi({ 5: detail(5) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('r')
    expect(await screen.findByRole('combobox', { name: 'What is it?' })).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: "Can't tell" }))
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0].body).toEqual({ kind: 'cant_tell', labels: [], wrong_ids: [11], expected_action_id: null })
  })

  it("Can't tell is not offered when adding a species", async () => {
    stubApi({ 5: detail(5) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('/')
    expect(await screen.findByRole('combobox', { name: 'Add species' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: "Can't tell" })).toBeNull()
  })

  it('box click limits picker to one label', async () => {
    const fetchMock = stubApi({ 5: detail(5) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('1')
    await userEvent.click(screen.getByRole('button', { name: 'animal' }))
    expect(screen.getAllByRole('checkbox')[0]).not.toBeChecked()
    for (const q of ['chital', 'sambar']) {
      await userEvent.keyboard('/')
      await userEvent.type(await screen.findByRole('combobox'), q)
      await screen.findByRole('option', { name: new RegExp(q) })
      await userEvent.keyboard('{Enter}')
    }
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0].body).toEqual(
      { kind: 'confirm', labels: ['rusa unicolor'], wrong_ids: [], detection_id: 70,
        expected_action_id: null })
  })

  it('picked species carries an optional count', async () => {
    const fetchMock = stubApi({ 5: detail(5) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('/')
    await userEvent.type(await screen.findByRole('combobox'), 'chital')
    await screen.findByRole('option', { name: /chital/ })
    await userEvent.type(screen.getByRole('spinbutton'), '3')
    await userEvent.click(screen.getByRole('option', { name: /chital/ }))
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0].body).toEqual(
      { kind: 'confirm', labels: ['axis axis'], wrong_ids: [], counts: { 'axis axis': 3 },
        expected_action_id: null })
  })

  it('undo after advance returns to previous event', async () => {
    const fetchMock = stubApi({ 5: detail(5), 6: detail(6) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('1{Enter}')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/review/6'))
    expect(await screen.findByRole('status')).toHaveTextContent('Saved')
    await userEvent.keyboard('u')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/review/5'))
    expect(posts(fetchMock).map((p) => p.url)).toEqual(
      ['/api/events/5/decision', '/api/events/5/undo'])
    expect(posts(fetchMock)[1].body).toEqual({ action_id: 1 })
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('undo still works from All done', async () => {
    const fetchMock = stubApi({ 5: detail(5, { next_event_id: null }) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('s')
    expect(await screen.findByText('queue page')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: /undo/i }))
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/review/5'))
    expect(posts(fetchMock).map((p) => p.url)).toContain('/api/events/5/undo')
  })

  it('decision states the standing action it replaces', async () => {
    const fetchMock = stubApi({ 5: detail(5, { standing: { id: 33, action: 'accept', labels: ['deer'] } }) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('1{Enter}')
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0].body.expected_action_id).toBe(33)
  })

  it('camera filter is kept while advancing', async () => {
    const fetchMock = stubApi({ 5: detail(5), 6: detail(6) })
    renderAt('/review/5?camera=C2')
    await screen.findAllByRole('checkbox')
    expect(fetchMock.mock.calls.map(([u]) => String(u))).toContain('/api/events/5?camera=C2')
    await userEvent.keyboard('1{Enter}')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/review/6?camera=C2'))
    expect(posts(fetchMock)[0].url).toBe('/api/events/5/decision?camera=C2')
  })

  it('Escape after Wrong clears the mark', async () => {
    stubApi({ 5: detail(5) })
    renderAt('/review/5')
    await screen.findAllByRole('checkbox')
    await userEvent.keyboard('r')
    expect(screen.getAllByRole('checkbox')[0]).toBeDisabled()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('combobox')).toBeNull()
    expect(screen.getAllByRole('checkbox')[0]).toBeEnabled()
  })

  it('second review mode shows no suggestions', async () => {
    const fetchMock = stubApi({ 5: detail(5, { mode: 'second_review', suggestions: [],
                                                chips: ['second_review_chip'], next_event_id: null }) })
    renderAt('/review/5?mode=second_review')
    expect(await screen.findByText('Second review')).toBeInTheDocument()
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0)
    await userEvent.keyboard('{Enter}')
    await userEvent.type(await screen.findByRole('combobox'), 'chital')
    await screen.findByRole('option', { name: /chital/ })
    await userEvent.keyboard('{Enter}')
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1))
    expect(posts(fetchMock)[0]).toEqual(
      { url: '/api/events/5/second-review', body: { labels: ['axis axis'] } })
    await act(async () => undefined)
    expect(screen.queryByRole('status')).toBeNull()
  })
})

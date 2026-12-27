import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { EventDetail, LabelView, QueueRow } from '../api/types'
import { t } from '../i18n'
import { SESSION, currentPath, json, mockBackend, refusal, renderApp, type Handler } from '../test/harness'

afterEach(() => vi.unstubAllGlobals())

const label = (raw: string, common: string | null = raw): LabelView => ({ key: raw, common, scientific: null, raw })
const row = (id: number, over: Partial<QueueRow> = {}): QueueRow => ({
  event_id: id, priority: 'normal', start_utc: '2026-12-20T03:57:00Z', camera: 'CAM-01',
  top: label('chital', 'Spotted Deer'), chips: [], thumb_frame_id: id * 10, ...over })
const event = (id: number, over: Partial<EventDetail> = {}): EventDetail => ({
  id, priority: 'normal', camera: 'CAM-01', start_utc: '2026-12-20T03:57:00Z', end_utc: null, chips: [],
  blind: false, mode: 'review', next_event_id: null, standing: null,
  frames: [
    { id: id * 10, t_offset_s: null, boxes: [{ detection_id: 5, category: 'animal', conf: 0.99, bbox: [0.2, 0.2, 0.4, 0.4] }] },
    { id: id * 10 + 1, t_offset_s: null, boxes: [] }],
  suggestions: [{ id: 1, rank: 1, score: 0.98, label: label('chital', 'Spotted Deer') },
    { id: 2, rank: 2, score: 0.4, label: label('sambar', 'Sambar') }], ...over })

const COUNTS = { pending: 0, skipped: 0, needs_label: 0, decided: 0, second_review: 0, restricted_waiting: null }
const Q = (state: string, limit = 200) => `GET /api/queue?state=${state}&limit=${limit}`
const base = (rows: QueueRow[] = []): Record<string, Handler> => ({
  'GET /api/status': () => json(200, { ...SESSION, pending: rows.length }),
  [`${Q('pending')}&offset=0`]: () => json(200, rows),
  [`${Q('skipped')}&offset=0`]: () => json(200, []),
  [Q('second_review', 1)]: () => json(200, []),
  'GET /api/queue/cameras': () => json(200, ['CAM-01']),
  'GET /api/queue/counts': () => json(200, { ...COUNTS, pending: rows.length }),
  'GET /api/triage': () => json(200, { empty: 0, species: [] }),
})
const ev = (e: EventDetail, mode = 'review') => ({
  [`GET /api/events/${e.id}?mode=${mode}`]: () => json(200, e),
  [`GET /api/events/${e.id}/history`]: () => json(200, { items: [] }),
})
const bodyOf = (init: RequestInit | undefined) => JSON.parse(String(init?.body)) as unknown
const saved = (sent: unknown[], next: number | null = null): Handler => (init) => {
  sent.push(bodyOf(init))
  return json(200, { action_id: 70, next_event_id: next })
}
const decision = () => screen.findByRole('heading', { name: t('review.decision_title') })

describe('queue', () => {
  it('groups by priority, starts with the first row and links the grids', async () => {
    mockBackend({ ...base([row(1, { priority: 'low' }), row(2, { priority: 'protection', top: null, chips: ['clock_fallback'] })]),
      'GET /api/triage': () => json(200, { empty: 4, species: [{ raw: 'chital & co', count: 2, label: label('chital & co', 'Spotted Deer') }] }) })
    renderApp(['/review'])
    expect(await screen.findByRole('link', { name: t('review.start') })).toHaveAttribute('href', '/review/2')
    const groups = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(groups.indexOf(t('review.prio_protection'))).toBeLessThan(groups.indexOf(t('review.prio_low')))
    expect(screen.getByText(t('review.chip_clock_fallback'))).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: /Possible empties 4/ })).toHaveAttribute('href', '/review/grid?kind=empty')
    expect(screen.getByRole('link', { name: /Spotted Deer 2/ }))
      .toHaveAttribute('href', '/review/grid?kind=species&label=chital+%26+co')
    expect(screen.queryByRole('tab', { name: t('review.tab_second_review') })).toBeNull()
  })

  it('switches lists with the arrow keys and says when one is empty', async () => {
    mockBackend(base())
    const user = userEvent.setup()
    renderApp(['/review'])
    expect(await screen.findByText(t('review.empty_pending'))).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: new RegExp(t('review.tab_pending')) }))
    await user.keyboard('{ArrowRight}')
    expect(await screen.findByText(t('review.empty_skipped'))).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: new RegExp(t('review.tab_skipped')) })).toHaveFocus()
  })

  it('a failed load offers a retry', async () => {
    let fail = true
    mockBackend({ ...base(), [`${Q('pending')}&offset=0`]: () => fail ? json(500, {}) : json(200, [row(1)]) })
    renderApp(['/review'])
    const retry = await screen.findByRole('button', { name: t('review.retry') }, { timeout: 5000 })
    fail = false
    await userEvent.click(retry)
    expect(await screen.findByText('Spotted Deer')).toBeInTheDocument()
  })

  it('a thumbnail that is refused becomes a neutral tile', async () => {
    mockBackend(base([row(1)]))
    renderApp(['/review'])
    await screen.findByText('Spotted Deer')
    fireEvent.error(document.querySelector('.visit__img')!)
    expect(screen.getByText(t('review.photo_none'))).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('one event', () => {
  it('starts with nothing ticked and asks for a tick among several', async () => {
    mockBackend({ ...base(), ...ev(event(1)) })
    renderApp(['/review/1'])
    await decision()
    for (const c of screen.getAllByRole('checkbox')) expect(c).not.toBeChecked()
    await userEvent.keyboard('a')
    expect(screen.getByRole('alert')).toHaveTextContent(t('review.tick_first'))
  })

  it('ticks, saves, moves on, and U undoes the saved decision', async () => {
    const sent: unknown[] = []
    const undone: unknown[] = []
    mockBackend({ ...base(), ...ev(event(1, { next_event_id: 2 })), ...ev(event(2)),
      'POST /api/events/1/decision': saved(sent, 2),
      'POST /api/events/1/undo': (init) => { undone.push(bodyOf(init)); return json(200, { action_id: 71 }) } })
    renderApp(['/review/1'])
    await decision()
    await userEvent.keyboard('2a')
    await waitFor(() => expect(currentPath()).toBe('/review/2'))
    expect(sent).toEqual([{ kind: 'confirm', labels: ['sambar'], wrong_ids: [], expected_action_id: null }])
    expect(await screen.findByText(t('review.saved_accept'))).toBeInTheDocument()
    await userEvent.keyboard('u')
    await waitFor(() => expect(currentPath()).toBe('/review/1'))
    expect(undone).toEqual([{ action_id: 70 }])
    expect(screen.queryByText(t('review.saved_accept'))).toBeNull()
  })

  it('"not this" asks what it is and saves the typed answer together with the mark', async () => {
    const sent: unknown[] = []
    mockBackend({ ...base(), ...ev(event(1)), 'POST /api/events/1/decision': saved(sent),
      'GET /api/species?q=civet&limit=8': () => json(200, []) })
    renderApp(['/review/1'])
    await decision()
    await userEvent.keyboard('r')
    const input = await screen.findByRole('combobox', { name: t('review.picker_search') })
    expect(input).toHaveFocus()
    await userEvent.type(input, 'civet')
    await screen.findByRole('option', { name: t('review.picker_typed', { name: 'civet' }) })
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(sent).toEqual(
      [{ kind: 'confirm', labels: ['civet'], wrong_ids: [1], expected_action_id: null }]))
  })

  it('leaving "What is it?" with Escape takes the mark back and saves nothing', async () => {
    mockBackend({ ...base(), ...ev(event(1)) })
    renderApp(['/review/1'])
    await decision()
    await userEvent.keyboard('r')
    await screen.findByRole('combobox')
    await userEvent.keyboard('{Escape}')
    await decision()
    expect(screen.getByRole('checkbox', { name: /Spotted Deer/ })).toBeEnabled()
    expect(currentPath()).toBe('/review/1')
  })

  it('shows a conflict and keeps the page', async () => {
    mockBackend({ ...base(), ...ev(event(1)), 'POST /api/events/1/decision': () =>
      refusal(409, 'this event changed since you opened it; it has been reloaded') })
    renderApp(['/review/1'])
    await decision()
    await userEvent.keyboard('e')
    expect(await screen.findByText(t('review.err_decision_changed'))).toBeInTheDocument()
    expect(currentPath()).toBe('/review/1')
  })

  it('replaces a standing decision with its id, and undoes it', async () => {
    const sent: unknown[] = []
    mockBackend({ ...base(), ...ev(event(1, { standing: { id: 33, action: 'accept', labels: ['Gaur'] } })),
      'POST /api/events/1/decision': saved(sent),
      'POST /api/events/1/undo': (init) => { sent.push(bodyOf(init)); return json(200, { action_id: 34 }) } })
    renderApp(['/review/1'])
    expect(await screen.findByText(t('review.standing_accept'))).toBeInTheDocument()
    await userEvent.keyboard('u')
    await waitFor(() => expect(sent).toEqual([{ action_id: 33 }]))
    await waitFor(() => expect(screen.getByRole('button', { name: t('review.set_aside') })).toBeEnabled())
    await userEvent.keyboard('s')
    await waitFor(() => expect(sent[1]).toMatchObject({ kind: 'skip', expected_action_id: 33 }))
  })

  it('a photo that is not given shows a neutral tile and no error', async () => {
    mockBackend({ ...base(), ...ev(event(1)) })
    renderApp(['/review/1'])
    await decision()
    fireEvent.error(document.querySelector('.photo-viewer__img')!)
    expect(screen.getByText(t('review.photo_none_hint'))).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('without photos only Set aside is possible', async () => {
    mockBackend({ ...base(), ...ev(event(1, { blind: true, frames: [], suggestions: [], chips: ['no_images_yet'] })) })
    renderApp(['/review/1'])
    await decision()
    expect(screen.getByRole('button', { name: t('review.accept') })).toBeDisabled()
    expect(screen.getByRole('button', { name: t('review.nothing_there') })).toBeDisabled()
    expect(screen.getByRole('button', { name: t('review.set_aside') })).toBeEnabled()
  })

  it('the second review hides the model and sends labels only', async () => {
    const sent: unknown[] = []
    mockBackend({ ...base(), ...ev(event(1, { mode: 'second_review', suggestions: [] }), 'second_review'),
      'GET /api/queue?state=second_review&limit=200&offset=0': () => json(200, []),
      'GET /api/species?q=gaur&limit=8': () => json(200, [label('gaur', 'Gaur')]),
      'POST /api/events/1/second-review': (init) => { sent.push(bodyOf(init)); return json(200, { agrees: true, next_event_id: null }) } })
    renderApp(['/review/second/1'])
    expect(await screen.findByText(t('review.second_intro'))).toBeInTheDocument()
    expect(screen.queryByText(t('review.no_suggestion'))).toBeNull()
    await userEvent.keyboard('c')
    await userEvent.type(await screen.findByRole('combobox'), 'gaur')
    await screen.findByRole('option', { name: 'Gaur' })
    await userEvent.keyboard('{Enter}')
    await userEvent.click(await screen.findByRole('button', { name: t('review.save_second') }))
    await waitFor(() => expect(sent).toEqual([{ labels: ['gaur'] }]))
  })

  it('page keys rest while the shortcuts dialog is open, and focus returns after it', async () => {
    const b = mockBackend({ ...base(), ...ev(event(1)) })
    renderApp(['/review/1'])
    await decision()
    const opener = screen.getByRole('button', { name: t('review.keys_button') })
    await userEvent.click(opener)
    const dialog = screen.getByRole('dialog', { name: t('review.keys_button') })
    expect(within(dialog).getByRole('button')).toHaveFocus()
    await userEvent.keyboard('se{Tab}')
    expect(within(dialog).getByRole('button')).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(opener).toHaveFocus()
    expect(b.fetch.mock.calls.some(([, init]) => (init as RequestInit | undefined)?.method === 'POST')).toBe(false)
  })

  it('an unknown event and a bad address say so', async () => {
    mockBackend({ ...base(), 'GET /api/events/9?mode=review': () => refusal(404, 'event not found') })
    const first = renderApp(['/review/9'])
    expect(await screen.findByRole('alert')).toHaveTextContent(t('review.event_unknown'))
    first.unmount()
    renderApp(['/review/abc'])
    expect(await screen.findByRole('alert')).toHaveTextContent(t('review.event_unknown'))
  })
})

describe('queue confidence band', () => {
  it('shows a text badge per row and asks for the careful-first order', async () => {
    const careful = [row(2, { confidence_band: 'careful' }), row(1, { confidence_band: 'confident' })]
    mockBackend({ ...base([row(1, { confidence_band: 'confident' }), row(2, { confidence_band: 'careful' }), row(3)]),
      [`${Q('pending')}&offset=0&sort=careful_first`]: () => json(200, careful) })
    renderApp(['/review'])
    expect(await screen.findByText(t('review.band_confident'))).toBeInTheDocument()
    expect(screen.getAllByText(t('review.band_careful'))).toHaveLength(1)
    await userEvent.selectOptions(screen.getByLabelText(t('review.sort_label')), 'careful_first')
    const links = await screen.findAllByRole('link', { name: /Spotted Deer/ })
    expect(links[0]).toHaveAttribute('href', '/review/2')
  })
})

describe('queue lists and counts', () => {
  it('shows the counts, lists "Needs a label" and "Decided", and the restricted count only when it is sent', async () => {
    const b = mockBackend({ ...base([row(1, { photo_count: 3 }), row(2, { photo_count: 1 })]),
      'GET /api/queue/counts': () => json(200, { pending: 2, skipped: 1, needs_label: 4, decided: 9, second_review: 0, restricted_waiting: 5 }),
      [`${Q('needs_label')}&offset=0`]: () => json(200, [row(7)]),
      [`${Q('decided')}&offset=0`]: () => json(200, []) })
    renderApp(['/review'])
    expect(await screen.findByRole('tab', { name: `${t('review.tab_pending')} 2` })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: `${t('review.tab_decided')} 9` })).toBeInTheDocument()
    expect(screen.getByText(t('review.restricted_waiting', { n: '5' }))).toBeInTheDocument()
    expect(screen.getByText('3 photos')).toBeInTheDocument()
    expect(screen.getByText('1 photo')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: `${t('review.tab_needs_label')} 4` }))
    expect(await screen.findByRole('link', { name: /Spotted Deer/ })).toHaveAttribute('href', '/review/7')
    await userEvent.click(screen.getByRole('tab', { name: `${t('review.tab_decided')} 9` }))
    expect(await screen.findByText(t('review.empty_decided'))).toBeInTheDocument()
    expect(b.paths()).toContain('/api/queue/counts')
  })

  it('leaves out what the server did not send: no counts, no restricted line, no photo count', async () => {
    mockBackend({ ...base([row(1)]), 'GET /api/queue/counts': () => json(200, { ...COUNTS, restricted_waiting: null }) })
    renderApp(['/review'])
    await screen.findByText('Spotted Deer')
    expect(screen.queryByText(/Waiting for a role that may open restricted photos/)).toBeNull()
    expect(screen.queryByText(/\d+ photos?$/)).toBeNull()
  })
})

describe('new event fields', () => {
  const model = { name: 'sp-net', version: '2', is_mock: false }

  it('shows "All frames agree", the model beside the score (mock labelled) and "Visit N of M"', async () => {
    mockBackend({ ...base(), ...ev(event(1, { frames_agree: true, visit_number: 3, visit_total: 12,
      suggestions: [{ id: 1, rank: 1, score: 0.98, label: label('chital', 'Spotted Deer'), model: { ...model, is_mock: true } }] })) })
    renderApp(['/review/1'])
    await decision()
    expect(screen.getByText(t('review.frames_agree'))).toBeInTheDocument()
    expect(screen.getByText('Visit 3 of 12')).toBeInTheDocument()
    expect(screen.getByText(/sp-net 2 \(mock model\)/)).toBeInTheDocument()
  })

  it('a real model is named without "mock"; absent or false fields show nothing', async () => {
    mockBackend({ ...base(), ...ev(event(1, { frames_agree: false, visit_number: null, visit_total: null,
      suggestions: [{ id: 1, rank: 1, score: 0.98, label: label('chital', 'Spotted Deer'), model }] })),
      ...ev(event(2)) })
    const first = renderApp(['/review/1'])
    await decision()
    expect(screen.getByText(/sp-net 2/)).not.toHaveTextContent(/mock/i)
    expect(screen.queryByText(t('review.frames_agree'))).toBeNull()
    expect(screen.queryByText(/Visit \d+ of/)).toBeNull()
    first.unmount()
    renderApp(['/review/2'])
    await decision()
    expect(screen.queryByText(t('review.frames_agree'))).toBeNull()
    expect(screen.queryByText(/sp-net|mock model/)).toBeNull()
  })
})

describe('the decision form', () => {
  it('without permission: a plain sentence, no buttons, no shortcuts, nothing is sent', async () => {
    const b = mockBackend({ ...base(), ...ev(event(1, { can_decide: false, standing: { id: 5, action: 'accept', labels: ['Gaur'] } })) })
    renderApp(['/review/1'])
    expect(await screen.findByText(t('review.cannot_decide'))).toBeInTheDocument()
    for (const name of ['accept', 'change', 'nothing_there', 'set_aside'] as const) {
      expect(screen.queryByRole('button', { name: new RegExp(t(`review.${name}`)) })).toBeNull()
    }
    expect(screen.queryByRole('textbox', { name: t('review.note_label') })).toBeNull()
    expect(screen.getByRole('button', { name: new RegExp(t('review.undo')) })).toBeDisabled()
    await userEvent.keyboard('es')
    await userEvent.keyboard('u')
    expect(b.fetch.mock.calls.some(([, init]) => (init as RequestInit | undefined)?.method === 'POST')).toBe(false)
  })

  it('a decision refused with 404 says the event is not available to the person', async () => {
    mockBackend({ ...base(), ...ev(event(1)), 'POST /api/events/1/decision': () => refusal(404, 'event not found') })
    renderApp(['/review/1'])
    await decision()
    await userEvent.keyboard('e')
    expect(await screen.findByText(t('review.err_not_available'))).toBeInTheDocument()
    expect(screen.queryByText(t('review.event_unknown'))).toBeNull()
    expect(currentPath()).toBe('/review/1')
  })

  it('sends the note with the decision and shows the note of the standing decision', async () => {
    const sent: unknown[] = []
    mockBackend({ ...base(), ...ev(event(1)), 'POST /api/events/1/decision': saved(sent) })
    const first = renderApp(['/review/1'])
    await decision()
    await userEvent.type(screen.getByRole('textbox', { name: t('review.note_label') }), '  two calves  ')
    await userEvent.keyboard('{Tab}') // out of the field: shortcuts work again
    await userEvent.click(screen.getByRole('button', { name: new RegExp(t('review.nothing_there')) }))
    await waitFor(() => expect(sent).toEqual([{ kind: 'empty', labels: [], wrong_ids: [], expected_action_id: null, note: 'two calves' }]))
    first.unmount()
    mockBackend({ ...base(), ...ev(event(1, { standing: { id: 33, action: 'accept', labels: ['Gaur'], note: 'two calves' } })) })
    renderApp(['/review/1'])
    expect(await screen.findByText(t('review.standing_note', { note: 'two calves' }))).toBeInTheDocument()
  })
})

describe('history', () => {
  it('lists what was done, oldest first, with notes, undone marks and second reviews', async () => {
    mockBackend({ ...base(), ...ev(event(1)),
      'GET /api/events/1/history': () => json(200, { items: [
        { id: 4, kind: 'correct', at: '2026-12-20T05:00:00Z', by: 'Asha', labels: ['Gaur'], rejected: ['Sambar'], note: 'by the water', undone: true, undoes_id: null },
        { id: 5, kind: 'undo', at: '2026-12-20T05:05:00Z', by: 'Ravi', labels: [], rejected: [], note: null, undone: false, undoes_id: 4 },
        { id: 2, kind: 'second_review', at: '2026-12-20T06:00:00Z', by: 'Mina', labels: ['Gaur'], rejected: [], note: null, undone: false, undoes_id: null, agrees: true },
      ] }) })
    renderApp(['/review/1'])
    const list = within(await screen.findByRole('region', { name: t('review.history_title') })).getAllByRole('listitem')
    expect(list).toHaveLength(3)
    expect(list[0]).toHaveTextContent(t('review.history_correct'))
    expect(list[0]).toHaveTextContent('Asha')
    expect(list[0]).toHaveTextContent(t('review.history_note', { note: 'by the water' }))
    expect(list[0]).toHaveTextContent(t('review.history_rejected', { names: 'Sambar' }))
    expect(list[0]).toHaveTextContent(t('review.history_undone'))
    expect(list[1]).toHaveTextContent(t('review.history_undo', { id: '4' }))
    expect(list[2]).toHaveTextContent(t('review.history_agrees'))
  })

  it('an empty or refused history leaves the page as it was', async () => {
    mockBackend({ ...base(), ...ev(event(1)), 'GET /api/events/1/history': () => refusal(404, 'event not found') })
    renderApp(['/review/1'])
    await decision()
    expect(screen.queryByRole('region', { name: t('review.history_title') })).toBeNull()
    expect(screen.getByRole('button', { name: new RegExp(t('review.accept')) })).toBeEnabled()
  })
})

describe('grid', () => {
  const grid = (rows: () => QueueRow[]) => ({
    'GET /api/triage/events?kind=empty&limit=60': () => json(200, { total: rows().length, rows: rows() }) })
  const load = () => document.querySelectorAll('.tile__img').forEach((i) => fireEvent.load(i))
  const save = (n: number) => screen.getByRole('button', { name: t('grid.save_empty', { n: String(n) }) })

  it('waits for the photos, leaves out what was not seen or taken out, then saves and undoes', async () => {
    let rows = [1, 2, 3, 4].map((i) => row(i, { top: null, ...(i === 4 ? { thumb_frame_id: null } : {}) }))
    const all = rows
    const sent: unknown[] = []
    mockBackend({ ...base(), ...grid(() => rows),
      'POST /api/triage/decide': (init) => {
        sent.push(bodyOf(init)); rows = all.slice(2)
        return json(200, { saved: [{ event_id: 2, action_id: 8 }], refused: [{ event_id: 1, error: 'x' }] })
      },
      'POST /api/triage/undo': (init) => { sent.push(bodyOf(init)); rows = all; return json(200, { undone: [2], refused: [] }) } })
    renderApp(['/review/grid?kind=empty'])
    await waitFor(() => expect(document.querySelectorAll('.tile')).toHaveLength(4))
    expect(save(0)).toBeDisabled()
    load()
    await waitFor(() => expect(save(3)).toBeEnabled())
    const tiles = [...document.querySelectorAll<HTMLElement>('.tile')]
    expect(tiles.map((x) => x.tabIndex)).toEqual([0, -1, -1, -1])
    expect(tiles[3]).toHaveAttribute('aria-pressed', 'true')
    tiles[2].focus()
    await userEvent.keyboard('x')
    expect(save(2)).toBeEnabled()
    await userEvent.keyboard('{Enter}')
    await screen.findByText(/Saved 1\. 1 changed meanwhile/)
    expect(sent).toEqual([{ kind: 'empty', event_ids: [1, 2] }])
    await waitFor(() => expect(document.querySelectorAll('.tile')).toHaveLength(2))
    expect(save(0)).toBeDisabled() // the one taken out stays out
    await userEvent.keyboard('u')
    await screen.findByText(t('grid.undone', { n: '1' }))
    expect(sent[1]).toEqual({ actions: [{ event_id: 2, action_id: 8 }] })
  })

  it('refused photos are never part of the batch', async () => {
    mockBackend({ ...base(), ...grid(() => [row(1, { top: null })]) })
    renderApp(['/review/grid?kind=empty'])
    await waitFor(() => expect(document.querySelector('.tile__img')).not.toBeNull())
    fireEvent.error(document.querySelector('.tile__img')!)
    expect(await screen.findByText(t('grid.no_photo'))).toBeInTheDocument()
    expect(save(0)).toBeDisabled()
  })

  it('an address without a usable grid goes to the queue', async () => {
    mockBackend(base())
    renderApp(['/review/grid?kind=species'])
    await screen.findByText(t('review.empty_pending'))
    expect(currentPath()).toBe('/review')
  })
})

describe('model says empty', () => {
  it('lists the tab only when it holds something, and shows its events', async () => {
    mockBackend({ ...base([row(1)]),
      'GET /api/queue/counts': () => json(200, { ...COUNTS, pending: 1, model_empty: 3 }),
      [`${Q('model_empty')}&offset=0`]: () => json(200, [row(8, { top: null })]) })
    renderApp(['/review'])
    const tab = await screen.findByRole('tab', { name: `${t('review.tab_model_empty')} 3` })
    await userEvent.click(tab)
    expect(await screen.findByRole('link', { name: new RegExp(t('review.no_suggestion')) }))
      .toHaveAttribute('href', '/review/8')
  })

  it('without any, there is no tab', async () => {
    mockBackend({ ...base([row(1)]),
      'GET /api/queue/counts': () => json(200, { ...COUNTS, pending: 1, model_empty: 0 }) })
    renderApp(['/review'])
    await screen.findByRole('tab', { name: `${t('review.tab_pending')} 1` })
    expect(screen.queryByRole('tab', { name: new RegExp(t('review.tab_model_empty')) })).toBeNull()
  })

  it('"Put back in queue" is sent once, and U takes it back', async () => {
    const sent: string[] = []
    let putBack = false
    mockBackend({ ...base(),
      'GET /api/events/5?mode=review': () => json(200, event(5, { model_empty: !putBack, put_back: putBack })),
      'GET /api/events/5/history': () => json(200, { items: [] }),
      'POST /api/events/5/put-back': () => { sent.push('put'); putBack = true; return json(200, { event_id: 5 }) },
      'POST /api/events/5/put-back/undo': () => { sent.push('undo'); putBack = false; return json(200, { event_id: 5 }) } })
    renderApp(['/review/5'])
    await userEvent.click(await screen.findByRole('button', { name: t('review.put_back') }))
    expect(await screen.findByText(t('review.put_back_done'))).toBeInTheDocument()
    await userEvent.keyboard('u')
    expect(await screen.findByRole('button', { name: t('review.put_back') })).toBeInTheDocument()
    expect(sent).toEqual(['put', 'undo'])
  })
})

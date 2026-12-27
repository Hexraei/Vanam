import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { CameraPoint as Camera, HomeOut } from '../api/types'
import { t } from '../i18n'
import { SESSION, apiError, json, mockBackend, renderApp, settled } from '../test/harness'
import { fitCameras, isPlottable } from './mapFit'
import { formatStamp, isoWeekOf, shiftWeek } from './format'


/** Only Date is faked (timers stay real). A fixed "today" after every fixture week. */
function setToday(iso: string) {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(`${iso}T12:00:00`))
}
beforeEach(() => setToday('2027-03-01'))
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
function weekOut(monday: string, isoWeek: string, counts: Array<number | null>): HomeOut['week'] {
  const [y, m, d] = monday.split('-').map(Number)
  const known = counts.every((c) => c !== null)
  return {
    iso_week: isoWeek, label: 'x',
    total_events: known ? counts.reduce<number>((a, c) => a + (c ?? 0), 0) : null,
    days: counts.map((events, i) => ({
      date: new Date(Date.UTC(y, m - 1, d + i)).toISOString().slice(0, 10),
      weekday: DAYS[i], events,
    })),
  }
}
const cam = (over: Partial<Camera> & Pick<Camera, 'id' | 'code'>): Camera => ({
  name: null, lat: null, lon: null, last_photo_local: null, time_quality: null, band: 'none', ...over,
})

const FULL: HomeOut = {
  day: '2026-12-20',
  events_available: true,
  totals: { events: 186, events_time_unknown: 3, species_labels: 4, cameras_with_photos: 12, cameras_registered: 14,
    model_empty_events: 0 },
  species: [
    { label: 'Spotted deer', scientific_name: 'Axis axis', last_location: 'East trail',
      last_seen_local: '2026-12-20T18:36:00+05:30', time_quality: 'exif', events: 84 },
    { label: 'Gaur', scientific_name: null, last_location: 'Bamboo grove',
      last_seen_local: '2026-12-20T17:31:00+05:30', time_quality: 'fs_fallback', events: 56 },
    { label: 'Dhole', scientific_name: null, last_location: null,
      last_seen_local: null, time_quality: 'unknown', events: 9 },
  ],
  week: weekOut('2026-12-14', '2026-W51', [112, 154, 128, 146, 174, 160, 186]),
  cameras: [
    cam({ id: 1, code: 'C01', name: 'Waterhole', lat: 11.6, lon: 76.5, band: 'day',
      last_photo_local: '2026-12-20T18:42:00+05:30', time_quality: 'exif' }),
    cam({ id: 2, code: 'C02', name: 'East trail', lat: 11.62, lon: 76.55, band: 'week',
      last_photo_local: '2026-12-18T09:05:00+05:30', time_quality: 'fs_fallback' }),
    cam({ id: 3, code: 'C03', name: 'Ridge', lat: null, lon: null, band: 'older',
      last_photo_local: '2026-11-01T07:00:00+05:30', time_quality: 'container' }),
    cam({ id: 4, code: 'C04', name: null, band: 'none' }),
  ],
  latest_photos: [
    { camera_code: 'C01', camera_name: 'Waterhole', last_photo_local: '2026-12-20T18:42:00+05:30', time_quality: 'exif' },
    { camera_code: 'C02', camera_name: 'East trail', last_photo_local: '2026-12-18T09:05:00+05:30', time_quality: 'fs_fallback' },
  ],
}
const EMPTY: HomeOut = {
  day: null, events_available: true,
  totals: { events: 0, events_time_unknown: 0, species_labels: 0, cameras_with_photos: 0, cameras_registered: 0, model_empty_events: 0 },
  species: [], week: weekOut('2026-12-14', '2026-W51', [0, 0, 0, 0, 0, 0, 0]),
  cameras: [], latest_photos: [],
}
const NO_EVENTS: HomeOut = {
  ...EMPTY, events_available: false,
  totals: { ...EMPTY.totals, events: null, species_labels: null, events_time_unknown: null },
  week: weekOut('2026-12-14', '2026-W51', [null, null, null, null, null, null, null]),
}

function home(body: HomeOut, extra: Parameters<typeof mockBackend>[0] = {}) {
  return mockBackend({
    'GET /api/status': () => json(200, SESSION),
    'GET /api/home': () => json(200, body),
    ...extra,
  })
}
/** A Home card by name; scoped to <main> because the sidebar has an "Overview" group too. */
const region = async (name: string) =>
  within(await screen.findByRole('main')).findByRole('region', { name })

describe('Home with data', () => {
  it('renders every block with the fixture numbers and the right labels', async () => {
    home(FULL)
    renderApp(['/'])
    const overview = await region(t('home.overview_title', { date: '20 Dec 2026' }))
    expect(within(overview).getByText(t('home.detection_events'))).toBeInTheDocument()
    expect(screen.queryByText(/^animals$/i)).toBeNull()
    expect(within(overview).getByText('186')).toBeInTheDocument()
    expect(within(overview).getByText('4')).toBeInTheDocument()
    expect(within(overview).getByText('12 / 14')).toBeInTheDocument()
    expect(within(overview).getByText(t('home.overview_latest_day'))).toBeInTheDocument()
    expect(within(overview).getByText(t('home.species_caption'))).toBeInTheDocument()
    expect(within(overview).getByText('3 events have no usable time')).toBeInTheDocument()
    expect(await region(t('home.events_by_week'))).toBeInTheDocument()
    expect(await region(t('home.camera_map_title'))).toBeInTheDocument()
    expect(await region(t('home.latest_photos_title'))).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: t('home.welcome_title') })).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|Invalid Date|undefined/)
  })

  it('shows species rows with a paw tile, counts, and no thumbnails', async () => {
    home(FULL)
    renderApp(['/'])
    const table = await screen.findByRole('table', { name: t('home.species_table_title') })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(4)
    const deer = within(rows[1])
    expect(deer.getByText('Spotted deer')).toBeInTheDocument()
    expect(deer.getByText('84')).toBeInTheDocument()
    expect(deer.getByText('East trail')).toBeInTheDocument()
    expect(rows[1].querySelectorAll('img')).toHaveLength(1)
    expect(rows[1].querySelector('img')).toHaveAttribute('alt', '')
    expect(within(rows[3]).getByText('9')).toBeInTheDocument()
  })

  it('labels a fallback time and a missing time but not a true time', async () => {
    home(FULL)
    renderApp(['/'])
    const table = await screen.findByRole('table', { name: t('home.species_table_title') })
    const [, deer, gaur, dhole] = within(table).getAllByRole('row')
    expect(within(deer).getByText(/18:36/)).toBeInTheDocument()
    expect(within(deer).queryByText(t('home.time_fallback'))).toBeNull()
    expect(within(gaur).getByText(/17:31/)).toBeInTheDocument()
    expect(within(gaur).getByText(t('home.time_fallback'))).toBeInTheDocument()
    expect(within(dhole).getByText(t('home.time_unknown'))).toBeInTheDocument()
  })

  it('plots cameras with coordinates, lists the rest, and shows the legend', async () => {
    home(FULL)
    renderApp(['/'])
    const map = await region(t('home.camera_map_title'))
    expect(within(map).getByRole('img', { name: /Waterhole: Within a day/ })).toBeInTheDocument()
    const east = within(map).getByRole('img', { name: /East trail: 1 to 7 days.*Estimated time/ })
    expect(east).toHaveAttribute('tabindex', '0')
    expect(within(map).queryByRole('img', { name: /Ridge/ })).toBeNull()
    const list = within(map).getByRole('heading', { name: t('home.cameras_without_location') }).parentElement!
    expect(within(list).getByText('Ridge')).toBeInTheDocument()
    expect(within(list).getByText('C04')).toBeInTheDocument()
    for (const k of ['legend_day', 'legend_week', 'legend_older', 'legend_unknown', 'legend_none'] as const) {
      expect(within(map).getAllByText(t(`home.${k}`)).length).toBeGreaterThan(0)
    }
  })

  it('draws a plain grid, not invented terrain, and says it is not a map', async () => {
    home(FULL)
    renderApp(['/'])
    const map = await region(t('home.camera_map_title'))
    expect(within(map).getByText('Positions only; not a map')).toBeInTheDocument()
    const backdrop = map.querySelector('.map__backdrop')!
    expect(backdrop.querySelectorAll('line').length).toBeGreaterThan(10)
    expect(backdrop.querySelectorAll('path')).toHaveLength(0)
    for (const l of backdrop.querySelectorAll('line')) { // straight, level or upright
      const [x1, x2, y1, y2] = ['x1', 'x2', 'y1', 'y2'].map((a) => l.getAttribute(a))
      expect(x1 === x2 || y1 === y2).toBe(true)
    }
  })

  it('shows a tooltip with the camera name and time on focus', async () => {
    home(FULL)
    renderApp(['/'])
    const map = await region(t('home.camera_map_title'))
    const marker = within(map).getByRole('img', { name: /Waterhole/ })
    marker.focus()
    await waitFor(() => expect(map.querySelector('.map__tip')).not.toBeNull())
    expect(map.querySelector('.map__tip')!.textContent).toMatch(/Waterhole.*18:42/)
  })

  it('shows one tile per latest photo with its time quality', async () => {
    home(FULL)
    renderApp(['/'])
    const latest = await region(t('home.latest_photos_title'))
    expect(within(latest).getAllByRole('listitem')).toHaveLength(2)
    expect(within(latest).getByText(t('home.time_fallback'))).toBeInTheDocument()
    expect(latest.querySelectorAll('img[src]')).toHaveLength(2) // camera icons only
  })

  it('draws seven week bars from the data', async () => {
    home(FULL)
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    expect(week.querySelectorAll('rect.week__bar')).toHaveLength(7)
    expect(within(week).getByText('1,060')).toBeInTheDocument()
    expect(within(week).getByRole('img', { name: /Sun 20 Dec: 186 detection events/ })).toBeInTheDocument()
  })

  it('uses the singular for one event', async () => {
    home({ ...FULL, totals: { ...FULL.totals, events_time_unknown: 1 },
      week: weekOut('2026-12-14', '2026-W51', [1, 2, 0, 0, 0, 0, 0]) })
    renderApp(['/'])
    expect(await screen.findByText('1 event has no usable time')).toBeInTheDocument()
    const week = await region(t('home.events_by_week'))
    expect(within(week).getByRole('img', { name: 'Mon 14 Dec: 1 detection event' })).toBeInTheDocument()
    expect(within(week).getByRole('img', { name: 'Tue 15 Dec: 2 detection events' })).toBeInTheDocument()
  })

  it('says "this week" only for the current week and names any other week', async () => {
    setToday('2026-12-16')
    home(FULL)
    const first = renderApp(['/'])
    let week = await region(t('home.events_by_week'))
    expect(within(week).getByText('in this week')).toBeInTheDocument()
    first.unmount()
    setToday('2026-12-22')
    home(FULL)
    renderApp(['/'])
    week = await region(t('home.events_by_week'))
    expect(within(week).getByText('in week of 14 Dec 2026')).toBeInTheDocument()
    expect(week.textContent).not.toMatch(/this week/i)
  })

  it('hides the time-unknown note when zero or absent', async () => {
    home({ ...FULL, totals: { ...FULL.totals, events_time_unknown: 0 } })
    renderApp(['/'])
    await region(t('home.camera_map_title'))
    expect(screen.queryByText(/no usable time/)).toBeNull()
  })

  it('uses only local assets for images and no inline styles', async () => {
    home(FULL)
    const { container } = renderApp(['/'])
    await region(t('home.camera_map_title'))
    for (const img of container.querySelectorAll('img')) {
      const src = img.getAttribute('src') ?? ''
      expect(src, src).not.toMatch(/^(?:[a-z]+:)?\/\//i)
      expect(src).not.toMatch(/^data:/)
      expect(img.getAttribute('alt')).toBe('')
    }
    expect(container.querySelectorAll('[style]')).toHaveLength(0)
  })

  it('shows the cameras indicator in the toolbar once Home has loaded', async () => {
    const b = home(FULL)
    renderApp(['/'])
    expect(await screen.findByText('12 of 14 cameras have photos')).toBeInTheDocument()
    expect(b.paths().filter((p) => p.startsWith('/api/home'))).toHaveLength(1)
  })
})

describe('session facts follow Home', () => {
  const withSession = () => {
    const state = { mock: false, notices: 0, status: 200, calls: 0 }
    const b = home(FULL, {
      'GET /api/status': () => {
        state.calls++
        return state.status === 200
          ? json(200, { ...SESSION, mock: state.mock })
          : apiError(state.status, 'not_authenticated')
      },
      'GET /api/home?week=2026-W50': () => json(200,
        { ...FULL, week: weekOut('2026-12-07', '2026-W50', [1, 2, 3, 4, 5, 6, 7]) }),
      'GET /api/notices': () => json(200, ['mock_run', 'partial_batch', 'verify_problems']
        .slice(0, state.notices).map((kind) => ({ kind, severity: 'warning', count: 1 }))),
    })
    return { state, b }
  }
  const previousWeek = async () => {
    await userEvent.click(await screen.findByRole('button', { name: t('home.week_prev') }))
  }

  it('shows the MOCK banner after a week change when a mock run has appeared', async () => {
    const { state, b } = withSession()
    renderApp(['/'])
    await region(t('home.events_by_week'))
    await settled(b)
    expect(screen.queryByText(t('app.mock_banner'))).toBeNull()
    state.mock = true
    state.notices = 3
    await previousWeek()
    expect(await screen.findByText(t('app.mock_banner'))).toBeInTheDocument()
    expect(screen.getByRole('button', { name: new RegExp(t('toolbar.notices')) })).toHaveTextContent('3')
  })

  it('shows it after opening the notices, on any page', async () => {
    const { state, b } = withSession()
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await settled(b)
    state.mock = true
    await userEvent.click(screen.getByRole('button', { name: new RegExp(t('toolbar.notices')) }))
    expect(await screen.findByText(t('app.mock_banner'))).toBeInTheDocument()
  })

  it('never asks for Home on a timer: that would keep an unattended session alive', async () => {
    const { b } = withSession()
    renderApp(['/'])
    await region(t('home.events_by_week'))
    await settled(b)
    const calls = () => b.paths().filter((p) => p.startsWith('/api/home') || p === '/api/notices').length
    const before = calls()
    vi.useRealTimers()
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await vi.advanceTimersByTimeAsync(20 * 60_000)
    expect(calls()).toBe(before)
  })

  it('a 401 on the refresh ends the session like any other', async () => {
    const { state, b } = withSession()
    renderApp(['/'])
    await region(t('home.events_by_week'))
    await settled(b)
    state.status = 401
    await previousWeek()
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
  })
})

describe('icons on light backgrounds', () => {
  /** Fill and stroke colours of a local SVG asset, without "none". */
  const colours = (src: string) => {
    const svg = readFileSync(join(__dirname, '..', '..', src.replace(/^\//, '')), 'utf8')
    return [...svg.matchAll(/(?:fill|stroke)="([^"]+)"/g)].map((m) => m[1].toLowerCase())
      .filter((c) => c !== 'none')
  }
  const isWhite = (c: string) => ['white', '#fff', '#ffffff'].includes(c)

  it('no icon is white only, except on the dark banner', async () => {
    home(FULL, { 'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role: 'admin' } }) })
    renderApp(['/'])
    await region(t('home.latest_photos_title'))
    const imgs = [...document.querySelectorAll<HTMLImageElement>('.shell img')]
      .filter((i) => !i.closest('.welcome__art'))
    expect(imgs.length).toBeGreaterThan(20)
    for (const img of imgs) {
      const src = img.getAttribute('src')!
      expect(colours(src).some((c) => !isWhite(c)), `${src} is white on white`).toBe(true)
    }
    expect(isWhite('white') && colours('/src/assets/paw-print.svg').every(isWhite)).toBe(true) // the check can fail
  })

  it('every navigation item has an icon', async () => {
    home(FULL, { 'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role: 'admin' } }) })
    renderApp(['/'])
    const nav = await screen.findByRole('navigation', { name: t('nav.main_label') })
    const links = within(nav).getAllByRole('link')
    expect(links).toHaveLength(12)
    for (const l of links) expect(l.querySelectorAll('img.nav-item__icon[src]'), l.textContent!).toHaveLength(1)
    const field = within(nav).getByRole('link', { name: t('nav.field_guide') }).querySelector('img')!
    expect(field.getAttribute('src')).not.toMatch(/survey-guides/) // a wide drawing, unreadable at 22px
  })
})

describe('icons on the green active item', () => {
  const read = (src: string) => readFileSync(join(__dirname, '..', '..', src.replace(/^\//, '')), 'utf8')
  const paints = (svg: string) => [...svg.matchAll(/(?:fill|stroke)="([^"]+)"/g)].map((m) => m[1].toLowerCase())
  const shapes = (svg: string) => [...svg.matchAll(/ d="([^"]+)"/g)].map((m) => m[1])
  const green = /--color-selected: (#\w+);/.exec(read('src/styles/tokens.css'))![1]

  it('icons with white details swap to a variant that keeps them; the rest are whitened', async () => {
    const twoTone: string[] = []
    for (const path of ['/', '/history', '/cameras', '/import', '/visits', '/review', '/archive',
      '/reports', '/model-checks', '/field-guide', '/invite']) {
      home(FULL, { 'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role: 'admin' } }) })
      const app = renderApp([path])
      const nav = await screen.findByRole('navigation', { name: t('nav.main_label') })
      const icon = nav.querySelector('[aria-current="page"] .nav-item__icon')!
      const active = read(icon.getAttribute('src')!)
      app.unmount()
      const other = renderApp([path === '/history' ? '/visits' : '/history'])
      const nav2 = await screen.findByRole('navigation', { name: t('nav.main_label') })
      const resting = read(nav2.querySelector(`.nav-item[href="${path}"] .nav-item__icon`)!.getAttribute('src')!)
      other.unmount()
      if (paints(resting).includes('white')) {
        twoTone.push(path)
        expect(icon, path).toHaveClass('nav-item__icon--as-is') // no whitening filter
        expect(shapes(active), path).toEqual(shapes(resting))
        expect(paints(active), path).toEqual(paints(resting)
          .map((p) => (p === 'none' ? p : p === 'white' ? green : 'white')))
      } else {
        expect(active, path).toBe(resting)
        expect(icon, path).not.toHaveClass('nav-item__icon--as-is')
      }
    }
    expect(twoTone).toEqual(['/import', '/visits', '/archive', '/reports'])
  }, 30_000)
})

describe('Home empty and degraded states', () => {
  it('empty project: empty text in every block, the Import link, no NaN', async () => {
    home(EMPTY)
    renderApp(['/'])
    expect(await screen.findByText(t('home.empty_cameras'))).toBeInTheDocument()
    expect(screen.getByText(t('home.empty_photos'))).toBeInTheDocument()
    expect(screen.getByText(t('home.empty_species'))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: new RegExp(t('home.import_button')) }))
      .toHaveAttribute('href', '/import')
    expect(screen.getByText(t('home.no_day'))).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/NaN|Invalid Date|undefined/)
  })

  it('empty week arrays render an empty state instead of a chart', async () => {
    home({ ...EMPTY, week: { ...EMPTY.week, days: [] } })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    expect(within(week).getByText(t('home.empty_events'))).toBeInTheDocument()
    expect(week.querySelector('svg')).toBeNull()
  })

  it('events_available false: one explanation, no numbers for event blocks', async () => {
    home(NO_EVENTS)
    renderApp(['/'])
    const overview = await region(t('home.overview_heading'))
    expect(within(overview).getAllByText(t('home.stat_none'))).toHaveLength(2)
    expect(within(overview).getByText(t('home.empty_events'))).toBeInTheDocument()
    expect(overview.textContent!.match(/appear after|processed/g)).toHaveLength(2) // one sentence
    expect(within(overview).queryByText('0')).toBeNull()
    expect(within(overview).getByText('0 / 0')).toBeInTheDocument() // cameras block still shows
    const week = await region(t('home.events_by_week'))
    expect(within(week).getByText(t('home.empty_events'))).toBeInTheDocument()
    expect(week.querySelector('svg')).toBeNull()
    expect(within(week).queryByText('0')).toBeNull()
  })

  it('renders one camera, identical coordinates and no coordinates', async () => {
    const one = [cam({ id: 1, code: 'A', name: 'Only', lat: 10, lon: 20, band: 'day',
      last_photo_local: '2026-12-20T10:00:00+05:30', time_quality: 'exif' })]
    home({ ...FULL, cameras: one })
    const first = renderApp(['/'])
    let map = await region(t('home.camera_map_title'))
    expect(within(map).getByRole('img', { name: /Only/ })).toBeInTheDocument()
    expect(map.querySelector('.map__marker')!.getAttribute('transform')).toBe('translate(294.00 115.00)')
    first.unmount()

    const same = [
      cam({ id: 1, code: 'A', name: 'One', lat: 5, lon: 5, band: 'week' }),
      cam({ id: 2, code: 'B', name: 'Two', lat: 5, lon: 5, band: 'none' }),
    ]
    home({ ...FULL, cameras: same })
    const second = renderApp(['/'])
    map = await region(t('home.camera_map_title'))
    expect(map.querySelectorAll('.map__marker')).toHaveLength(2)
    expect(map.innerHTML).not.toMatch(/NaN|Infinity/)
    second.unmount()

    const none = [cam({ id: 1, code: 'A', name: 'Nowhere' }), cam({ id: 2, code: 'B', name: 'Elsewhere' })]
    home({ ...FULL, cameras: none })
    renderApp(['/'])
    map = await region(t('home.camera_map_title'))
    expect(map.querySelectorAll('.map__marker')).toHaveLength(0)
    expect(within(map).getByText('Nowhere')).toBeInTheDocument()
    expect(within(map).getByText('Elsewhere')).toBeInTheDocument()
    expect(within(map).getByText(t('home.map_no_plotted'))).toBeInTheDocument()
  })

  it('shows an error with a retry button for a non-401 failure', async () => {
    let failing = true
    mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'GET /api/home': () => (failing ? apiError(500, 'server_error') : json(200, FULL)),
    })
    renderApp(['/'])
    // the query client retries once before surfacing the error
    const alert = await screen.findByRole('alert', {}, { timeout: 4000 })
    expect(alert).toHaveTextContent(t('home.error'))
    failing = false
    await userEvent.click(within(alert).getByRole('button', { name: t('home.retry') }))
    expect(await screen.findByText('12 / 14')).toBeInTheDocument()
  })
})

describe('week picker', () => {
  const W50: HomeOut = { ...FULL, week: weekOut('2026-12-07', '2026-W50', [1, 2, 3, 4, 5, 6, 7]) }

  it('requests the exact ISO week and updates the chart', async () => {
    const b = home(FULL, { 'GET /api/home?week=2026-W50': () => json(200, W50) })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    await userEvent.click(within(week).getByRole('button', { name: t('home.week_prev') }))
    await waitFor(() => expect(within(week).getByText('28')).toBeInTheDocument())
    expect(b.paths()).toContain('/api/home?week=2026-W50')
    expect(week.querySelectorAll('rect.week__bar')).toHaveLength(7)
  })

  it('goes to the next week across a year boundary', async () => {
    const w53: HomeOut = { ...FULL, week: weekOut('2026-12-28', '2026-W53', [0, 0, 0, 0, 0, 0, 5]) }
    const b = home({ ...FULL, week: weekOut('2026-12-21', '2026-W52', [1, 1, 1, 1, 1, 1, 1]) },
      { 'GET /api/home?week=2026-W53': () => json(200, w53) })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    await userEvent.click(within(week).getByRole('button', { name: t('home.week_next') }))
    await waitFor(() => expect(b.paths()).toContain('/api/home?week=2026-W53'))
    expect(await within(week).findByText('5', { selector: 'text' })).toBeInTheDocument()
  })

  it('keeps the previous data and shows an inline error on a 422', async () => {
    let calls = 0
    home(FULL, { 'GET /api/home?week=2026-W50': () => { calls++; return apiError(422, 'invalid_request', 'bad week') } })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    await userEvent.click(within(week).getByRole('button', { name: t('home.week_prev') }))
    expect(await within(week).findByRole('alert')).toHaveTextContent(t('home.week_error'))
    expect(calls).toBe(1) // a 4xx is never retried
    expect(within(week).getByText('1,060')).toBeInTheDocument()
    expect(screen.getByText('12 / 14')).toBeInTheDocument()
    expect(within(week).getByRole('button', { name: t('home.week_prev') })).toBeEnabled()
  })
})

describe('week picker details', () => {
  it('keeps a small non-zero bar visible next to a large maximum; zero stays zero', async () => {
    home({ ...FULL, week: weekOut('2026-12-14', '2026-W51', [100000, 1, 0, 0, 0, 0, 0]) })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    const bars = [...week.querySelectorAll('rect.week__bar')]
    expect(bars).toHaveLength(2) // Mon and Tue only; zero days draw no bar
    expect(Number(bars[1].getAttribute('height'))).toBeGreaterThanOrEqual(2)
  })

  it('disables Next on the current ISO week and beyond; Prev stays enabled', async () => {
    setToday('2026-12-22') // ISO 2026-W52
    const b = home({ ...FULL, week: weekOut('2026-12-21', '2026-W52', [1, 1, 1, 1, 1, 1, 1]) })
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    const next = within(week).getByRole('button', { name: t('home.week_next') })
    expect(next).toHaveAttribute('aria-disabled', 'true')
    await userEvent.click(next)
    expect(b.paths().filter((p) => p.includes('week='))).toEqual([])
    expect(within(week).getByRole('button', { name: t('home.week_prev') }))
      .toHaveAttribute('aria-disabled', 'false')
  })

  it('enables Next one week before the current ISO week', async () => {
    setToday('2026-12-22')
    home(FULL) // 2026-W51
    renderApp(['/'])
    const week = await region(t('home.events_by_week'))
    expect(within(week).getByRole('button', { name: t('home.week_next') }))
      .toHaveAttribute('aria-disabled', 'false')
  })
})

describe('band cues beyond colour', () => {
  it('gives every band a distinct shape on markers and legend alike', async () => {
    const bands = ['day', 'week', 'older', 'unknown', 'none'] as const
    const cams = bands.map((band, i) => cam({ id: i + 1, code: `B${i}`, name: `Cam ${band}`,
      lat: 10 + i * 0.01, lon: 20 + i * 0.01, band }))
    home({ ...FULL, cameras: cams })
    renderApp(['/'])
    const map = await region(t('home.camera_map_title'))
    const sig = (g: Element) => `${g.getAttribute('data-shape')}|${[...g.querySelectorAll('circle')]
      .map((c) => [c.getAttribute('r'), c.getAttribute('stroke-width'), c.getAttribute('stroke-dasharray')].join(':'))
      .join(',')}`
    const markers = bands.map((b) => sig(map.querySelector(`.map__marker--${b} .band-glyph`)!))
    const legend = bands.map((b) => sig(map.querySelector(`.legend .legend__swatch--${b} .band-glyph`)!))
    expect(new Set(markers).size).toBe(5)
    expect(legend).toEqual(markers)
  })
})

describe('numeric and time robustness', () => {
  it('an all-zero week and an empty project render no NaN or Infinity anywhere', async () => {
    home({ ...FULL, week: weekOut('2026-12-14', '2026-W51', [0, 0, 0, 0, 0, 0, 0]) })
    const { container, unmount } = renderApp(['/'])
    await region(t('home.camera_map_title'))
    expect(container.innerHTML).not.toMatch(/NaN|Infinity/)
    unmount()
    home(EMPTY)
    const again = renderApp(['/'])
    await screen.findByText(t('home.empty_cameras'))
    expect(again.container.innerHTML).not.toMatch(/NaN|Infinity/)
  })

  it.each([null, undefined, '', '2026-12-20', '2026-13-45T10:00:00+05:30',
    '2026-02-30T10:00:00', '2026-12-20T25:00:00', 'garbage'])('formatStamp(%j) is null', (v) => {
    expect(formatStamp(v)).toBeNull()
  })

  it('shows the unknown label for malformed species times, never Invalid Date', async () => {
    const bad = ['2026-12-20', '2026-13-45T10:00:00', '']
    home({ ...FULL, species: bad.map((last_seen_local, i) => ({
      label: `Sp${i}`, scientific_name: null, last_location: null, last_seen_local,
      time_quality: 'exif', events: 1 })) })
    renderApp(['/'])
    const table = await screen.findByRole('table', { name: t('home.species_table_title') })
    expect(within(table).getAllByText(t('home.time_unknown'))).toHaveLength(3)
    expect(document.body.textContent).not.toMatch(/Invalid Date|NaN/)
  })
})

describe('toolbar and other routes', () => {
  it('NotBuilt routes never call /api/home', async () => {
    const b = mockBackend({ 'GET /api/status': () => json(200, SESSION) })
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await settled(b)
    expect(new Set(b.paths())).toEqual(new Set(['/api/status', '/api/notices']))
    expect(screen.queryByText(/cameras have photos/)).toBeNull()
  })
})

describe('helpers', () => {
  it('computes ISO weeks across year ends', () => {
    expect(shiftWeek('2026-12-28', 1)).toBe('2027-W01')
    expect(shiftWeek('2027-01-04', -1)).toBe('2026-W53')
    expect(shiftWeek('2026-01-05', -1)).toBe('2026-W01')
    expect(shiftWeek('nope', 1)).toBeNull()
    expect(isoWeekOf(new Date(Date.UTC(2026, 11, 20)))).toBe('2026-W51')
  })

  it('fits cameras without NaN and rejects bad coordinates', () => {
    const c = (id: number, lat: number | null, lon: number | null) =>
      cam({ id, code: String(id), lat, lon })
    expect(isPlottable(c(1, 0, 0))).toBe(true)
    expect(isPlottable(c(1, null, 5))).toBe(false)
    expect(isPlottable(c(1, 95, 5))).toBe(false)
    expect(isPlottable(c(1, Number.NaN, 5))).toBe(false)
    const pts = [c(1, 10, 10), c(2, 10.5, 10.5)].filter(isPlottable)
    const pos = fitCameras(pts, 588, 230, 40)
    for (const p of pos.values()) {
      expect(p.x).toBeGreaterThanOrEqual(40 - 1e-6)
      expect(p.x).toBeLessThanOrEqual(548 + 1e-6)
      expect(p.y).toBeGreaterThanOrEqual(40 - 1e-6)
      expect(p.y).toBeLessThanOrEqual(190 + 1e-6)
    }
    expect(fitCameras([], 588, 230, 40).size).toBe(0)
  })
})

describe('home.css', () => {
  it('has no inline-style-only tricks: bars set transform-origin in CSS', () => {
    const css = readFileSync(join(__dirname, 'home.css'), 'utf8')
    expect(css).toMatch(/\.week__bar\s*\{[^}]*transform-origin:\s*bottom/)
    expect(css).toMatch(/scaleY\(0\)/)
  })
})

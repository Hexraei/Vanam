import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Status } from '../api/types'
import { t, tCount, type CopyKey } from '../i18n'
import {
  EMPTY_HOME, SESSION, USER, apiError, currentPath, json, mockBackend, renderApp, settled,
} from '../test/harness'

const STORAGE_KEY = 'vanam.sidebar.collapsed'
const NOTICES = [
  { kind: 'mock_run', severity: 'info', count: 1 },
  { kind: 'partial_batch', severity: 'warning', count: 3 },
]
const NOTICE_TEXT = [t('notices.mock_run'), t('notices.partial_batch_other', { n: 3 })]

beforeEach(() => { window.localStorage.clear() })
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

function session(over: Partial<Status> = {}, role = 'ranger') {
  return { ...SESSION, ...over, user: { ...USER, role } }
}
function backend(sess = session(), extra: Parameters<typeof mockBackend>[0] = {}) {
  return mockBackend({ 'GET /api/status': () => json(200, sess), ...extra })
}
async function mainNav() {
  return screen.findByRole('navigation', { name: t('nav.main_label') })
}
const link = (nav: HTMLElement, key: CopyKey) => within(nav).getByRole('link', { name: t(key) })
const isDisabled = (el: HTMLElement) =>
  (el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true'

describe('navigation', () => {
  it('shows every spec 7.4 entry and nothing live', async () => {
    backend()
    renderApp(['/'])
    const nav = await mainNav()
    for (const key of ['nav.home', 'nav.detection_history', 'nav.camera_traps', 'nav.import_sd',
      'nav.visits', 'nav.ranger_review', 'nav.archive', 'nav.reports', 'nav.model_checks',
      'nav.field_guide'] as const) {
      expect(link(nav, key)).toBeInTheDocument()
    }
    expect(within(nav).getByRole('heading', { name: t('nav.group_overview') })).toBeInTheDocument()
    expect(within(nav).getByRole('heading', { name: t('nav.group_review') })).toBeInTheDocument()
    expect(within(nav).getByText('Demo Reserve')).toBeInTheDocument()
    expect(within(nav).queryByText(/live|monitoring|sites|quick access/i)).toBeNull()
    // Group headings are not links.
    expect(within(nav).queryByRole('link', { name: t('nav.group_overview') })).toBeNull()
  })

  it('leaves the project line out while the server does not name the project', async () => {
    backend(session({ project_name: undefined }))
    renderApp(['/'])
    expect((await mainNav()).querySelector('.project')).toBeNull()
  })

  it('shows Invite teammate to admin only', async () => {
    backend(session({}, 'ranger'))
    const first = renderApp(['/'])
    const nav = await mainNav()
    expect(within(nav).queryByRole('link', { name: t('nav.invite_teammate') })).toBeNull()
    first.unmount()
    backend(session({}, 'admin'))
    renderApp(['/'])
    expect(await screen.findByRole('link', { name: t('nav.invite_teammate') })).toHaveAttribute('href', '/invite')
  })

  it('marks only the active entry with aria-current=page', async () => {
    backend()
    renderApp(['/visits'])
    const nav = await mainNav()
    expect(link(nav, 'nav.visits')).toHaveAttribute('aria-current', 'page')
    expect(link(nav, 'nav.home')).not.toHaveAttribute('aria-current')
    expect(nav.querySelectorAll('[aria-current="page"]')).toHaveLength(1)
  })

  it('Review queue links to the queue and tells how many events wait', async () => {
    backend(session({ pending: 12 }))
    const first = renderApp(['/'])
    const link = within(await mainNav()).getByRole('link', { name: /^Review queue/ })
    expect(link).toHaveAttribute('href', '/review')
    expect(link).toHaveAccessibleName(`${t('nav.review_queue')} ${tCount('nav.review_waiting', 12, { n: '12' })}`)
    first.unmount()
    backend(session({ pending: 0 }))
    renderApp(['/'])
    expect(within(await mainNav()).getByRole('link', { name: /^Review queue/ }))
      .toHaveAccessibleName(t('nav.review_queue'))
  })
})

describe('landmarks, skip link and toolbar', () => {
  it('has header, nav and main landmarks and a skip link that is first in tab order', async () => {
    backend()
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    expect(screen.getByRole('banner')).toBeInTheDocument()
    const main = screen.getByRole('main')
    expect(main).toHaveAttribute('id', 'main')
    await user.tab()
    const skip = document.activeElement as HTMLElement
    expect(skip).toHaveTextContent(t('shell.skip_to_content'))
    expect(skip).toHaveAttribute('href', '#main')
  })

  it('search and Export data are disabled with an explanatory title', async () => {
    backend()
    renderApp(['/'])
    await mainNav()
    const header = screen.getByRole('banner')
    const search = within(header).getByRole('button', { name: t('toolbar.search') })
    const exp = within(header).getByRole('button', { name: t('toolbar.export') })
    expect(isDisabled(search)).toBe(true)
    expect(search).toHaveAttribute('title', t('toolbar.search_disabled'))
    expect(isDisabled(exp)).toBe(true)
    expect(exp).toHaveAttribute('title', t('toolbar.export_disabled'))
  })

  it('shows the cameras indicator after Home loads, and not on a NotBuilt deep link', async () => {
    const HOME = { ...EMPTY_HOME, events_available: true,
      totals: { ...EMPTY_HOME.totals, cameras_with_photos: 3, cameras_registered: 5 } }
    const b1 = backend(session(), { 'GET /api/home': () => json(200, HOME) })
    const first = renderApp(['/'])
    await mainNav()
    expect(await screen.findByText('3 of 5 cameras have photos')).toBeInTheDocument()
    await settled(b1)
    first.unmount()

    const b2 = backend(session(), { 'GET /api/home': () => json(200, HOME) })
    renderApp(['/visits'])
    await mainNav()
    await screen.findByRole('heading', { name: t('nav.visits') })
    await settled(b2)
    expect(screen.queryByText(/cameras have photos/)).toBeNull()
    expect(b2.paths().filter((p) => p.startsWith('/api/home'))).toEqual([])
  })

  it('tab order reaches every nav link, toolbar control and the sidebar toggle', async () => {
    backend(session({}, 'admin'))
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    const seen: string[] = []
    for (let i = 0; i < 60; i++) {
      await user.tab()
      const el = document.activeElement as HTMLElement
      if (el === document.body) break
      seen.push(el.getAttribute('aria-label') ?? el.textContent ?? '')
    }
    const joined = seen.join('|')
    for (const key of ['nav.home', 'nav.detection_history', 'nav.camera_traps', 'nav.import_sd',
      'nav.visits', 'nav.ranger_review', 'nav.archive', 'nav.reports', 'nav.model_checks',
      'nav.field_guide', 'nav.invite_teammate', 'nav.review_queue', 'nav.collapse',
      'toolbar.search', 'toolbar.export', 'toolbar.notices', 'toolbar.account'] as const) {
      expect(joined, key).toContain(t(key))
    }
    expect(seen[0]).toContain(t('shell.skip_to_content'))
  })

  it('every interactive element carries a class and the stylesheet defines focus-visible', async () => {
    backend(session({}, 'admin'))
    renderApp(['/'])
    await mainNav()
    for (const el of document.querySelector('.shell')!.querySelectorAll<HTMLElement>('a, button')) {
      expect(el.className, el.outerHTML).not.toBe('')
    }
    const css = readFileSync(join(__dirname, 'shell.css'), 'utf8')
    for (const cls of ['.nav-item', '.sidebar__toggle', '.toolbar__btn', '.skip-link']) {
      expect(css, cls).toContain(`${cls}:focus-visible`)
    }
  })

  it('renders no inline style attribute, even with a menu open', async () => {
    backend(session(), { 'GET /api/notices': () => json(200, NOTICES) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(screen.getByRole('button', { name: new RegExp(t('toolbar.notices')) }))
    await screen.findByText(NOTICE_TEXT[0])
    expect(document.querySelectorAll('[style]')).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: t('toolbar.account') }))
    await screen.findByRole('dialog', { name: t('toolbar.account') })
    expect(document.querySelectorAll('[style]')).toHaveLength(0)
  })
})

describe('mock banner', () => {
  it('appears when a mock run is in use, as a status with no dismiss control', async () => {
    backend(session({ mock: true }))
    renderApp(['/'])
    const banner = (await screen.findByText(t('app.mock_banner'))).closest('[role="status"]') as HTMLElement
    expect(banner).not.toBeNull()
    expect(within(banner).queryAllByRole('button')).toHaveLength(0)
    expect(within(banner).queryAllByRole('link')).toHaveLength(0)
  })

  it('is absent without a mock run', async () => {
    backend(session({ mock: false }))
    renderApp(['/'])
    await mainNav()
    expect(screen.queryByText(t('app.mock_banner'))).toBeNull()
  })
})

describe('missing models banner', () => {
  it('tells the user how to get the real models, with no dismiss control', async () => {
    backend(session({ models_missing: true }))
    renderApp(['/'])
    const banner = (await screen.findByText(t('app.models_missing_banner'))).closest('[role="alert"]') as HTMLElement
    expect(banner).not.toBeNull()
    expect(banner.textContent).toContain('vanam models fetch')
    expect(within(banner).queryAllByRole('button')).toHaveLength(0)
  })

  it('is absent when the models are installed', async () => {
    backend(session({ models_missing: false }))
    renderApp(['/'])
    await mainNav()
    expect(screen.queryByText(t('app.models_missing_banner'))).toBeNull()
  })
})

describe('notices menu', () => {
  const bell = () => screen.getByRole('button', { name: new RegExp(t('toolbar.notices')) })

  it('shows how many notices there are on the bell and lists notices with counts', async () => {
    const b = backend(session(), { 'GET /api/notices': () => json(200, NOTICES) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    expect(bell()).toHaveAttribute('aria-expanded', 'false')
    await waitFor(() => expect(bell()).toHaveTextContent('2'))
    await settled(b)
    const before = b.paths().filter((p) => p === '/api/notices').length
    await user.click(bell())
    await waitFor(() => expect(b.paths().filter((p) => p === '/api/notices').length).toBe(before + 1))
    expect(bell()).toHaveAttribute('aria-expanded', 'true')
    const dlg = await screen.findByRole('dialog', { name: t('notices.title') })
    expect(bell()).toHaveAttribute('aria-controls', dlg.id)
    for (const [i, n] of NOTICES.entries()) {
      const row = (await within(dlg).findByText(NOTICE_TEXT[i])).closest('li') as HTMLElement
      expect(row).toHaveTextContent(String(n.count))
    }
  })

  it('words every kind from en.json, singular and plural', async () => {
    const show = async (list: unknown[]) => {
      backend(session(), { 'GET /api/notices': () => json(200, list) })
      const user = userEvent.setup()
      const app = renderApp(['/'])
      await mainNav()
      await user.click(bell())
      const dlg = await screen.findByRole('dialog', { name: t('notices.title') })
      await within(dlg).findAllByRole('listitem')
      const text = [...dlg.querySelectorAll('.notice__detail')].map((e) => e.textContent)
      app.unmount()
      return text
    }
    const of = (count: number) => ['partial_batch', 'no_verified_copy']
      .map((kind) => ({ kind, severity: 'warning', count }))
    expect(await show(of(1))).toEqual([
      '1 import batch finished partially and needs acknowledgement.',
      '1 photo or video file has no verified backup copy.'])
    expect(await show(of(1200))).toEqual([
      '1,200 import batches finished partially and need acknowledgement.',
      '1,200 photo or video files have no verified backup copy.'])
  })

  it('shows the empty message when there are no notices', async () => {
    backend(session(), { 'GET /api/notices': () => json(200, []) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(bell())
    expect(await screen.findByText(t('notices.none'))).toBeInTheDocument()
  })

  it('shows a short error text, never crashes, when the request fails', async () => {
    backend(session(), { 'GET /api/notices': () => apiError(500, 'internal', 'boom') })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(bell())
    expect(await screen.findByText(t('notices.error'))).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: t('nav.main_label') })).toBeInTheDocument()
  })

  it('closes on Escape and returns focus to the bell', async () => {
    backend(session(), { 'GET /api/notices': () => json(200, NOTICES) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(bell())
    await screen.findByRole('dialog', { name: t('notices.title') })
    // Focus is elsewhere (not on the bell) when Escape is pressed.
    screen.getByRole('main').focus()
    expect(bell()).not.toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: t('notices.title') })).toBeNull()
    expect(bell()).toHaveFocus()
    expect(bell()).toHaveAttribute('aria-expanded', 'false')
  })

  it('closes on an outside click', async () => {
    backend(session(), { 'GET /api/notices': () => json(200, NOTICES) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(bell())
    await screen.findByRole('dialog', { name: t('notices.title') })
    await user.click(screen.getByRole('main'))
    expect(screen.queryByRole('dialog', { name: t('notices.title') })).toBeNull()
  })
})

describe('user menu', () => {
  const trigger = () => screen.getByRole('button', { name: t('toolbar.account') })

  it('shows name, role and Sign out; Escape closes and returns focus', async () => {
    backend(session({}, 'ranger'))
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    expect(trigger()).toHaveAttribute('aria-expanded', 'false')
    await user.click(trigger())
    const pop = screen.getByRole('dialog', { name: t('toolbar.account') })
    expect(within(pop).getByText(USER.name)).toBeInTheDocument()
    expect(within(pop).getByText('ranger')).toBeInTheDocument()
    expect(within(pop).getByRole('button', { name: t('toolbar.sign_out') })).toBeInTheDocument()
    within(pop).getByRole('button', { name: t('toolbar.sign_out') }).focus()
    expect(trigger()).not.toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: t('toolbar.account') })).toBeNull()
    expect(trigger()).toHaveFocus()
  })

  it('closes on an outside click and opens from the keyboard', async () => {
    backend()
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    trigger().focus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('dialog', { name: t('toolbar.account') })).toBeInTheDocument()
    await user.click(screen.getByRole('main'))
    expect(screen.queryByRole('dialog', { name: t('toolbar.account') })).toBeNull()
  })

  it('opening one menu closes the other', async () => {
    backend(session(), { 'GET /api/notices': () => json(200, NOTICES) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(screen.getByRole('button', { name: new RegExp(t('toolbar.notices')) }))
    await screen.findByRole('dialog', { name: t('notices.title') })
    await user.click(trigger())
    expect(screen.queryByRole('dialog', { name: t('notices.title') })).toBeNull()
    expect(screen.getByRole('dialog', { name: t('toolbar.account') })).toBeInTheDocument()
  })

  it('Sign out calls logout and lands on /login', async () => {
    const b = backend(session(), { 'POST /api/logout': () => new Response(null, { status: 204 }) })
    const user = userEvent.setup()
    renderApp(['/'])
    await mainNav()
    await user.click(trigger())
    const pop = screen.getByRole('dialog', { name: t('toolbar.account') })
    await user.click(within(pop).getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(b.paths()).toContain('/api/logout')
    expect(currentPath()).toBe('/login')
  })
})

describe('sidebar collapse', () => {
  const toggle = () => screen.getByRole('button', { name: /sidebar/i })

  it('collapses, persists, and restores on reload', async () => {
    backend()
    const user = userEvent.setup()
    const first = renderApp(['/'])
    const nav = await mainNav()
    expect(nav).not.toHaveClass('sidebar--collapsed')
    expect(toggle()).toHaveAccessibleName(t('nav.collapse'))
    expect(toggle()).toHaveAttribute('aria-expanded', 'true')
    await user.click(toggle())
    expect(nav).toHaveClass('sidebar--collapsed')
    expect(toggle()).toHaveAccessibleName(t('nav.expand'))
    expect(toggle()).toHaveAttribute('aria-expanded', 'false')
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('1')
    first.unmount()

    backend()
    renderApp(['/'])
    expect(await mainNav()).toHaveClass('sidebar--collapsed')
    await user.click(toggle())
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('0')
  })

  it('defaults to collapsed on a narrow window, but a stored preference wins', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: q.includes('1100px'), media: q, addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }))
    backend()
    const first = renderApp(['/'])
    expect(await mainNav()).toHaveClass('sidebar--collapsed')
    first.unmount()
    window.localStorage.setItem(STORAGE_KEY, '0')
    backend()
    renderApp(['/'])
    expect(await mainNav()).not.toHaveClass('sidebar--collapsed')
  })

  it('survives blocked storage', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    backend()
    const user = userEvent.setup()
    renderApp(['/'])
    const nav = await mainNav()
    await user.click(toggle())
    expect(nav).toHaveClass('sidebar--collapsed')
    await user.click(toggle())
    expect(nav).not.toHaveClass('sidebar--collapsed')
  })
})

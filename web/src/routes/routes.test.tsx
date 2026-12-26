import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { t } from '../i18n'
import { NONE, OPTIONS } from '../import/fixtures'
import { SESSION, json, mockBackend, renderApp, settled } from '../test/harness'

afterEach(() => vi.unstubAllGlobals())

const NOT_BUILT = [
  ['/visits', 'nav.visits'], ['/review', 'nav.ranger_review'],
  ['/archive', 'nav.archive'], ['/reports', 'nav.reports'], ['/model-checks', 'nav.model_checks'],
  ['/history', 'nav.detection_history'], ['/cameras', 'nav.camera_traps'],
  ['/field-guide', 'nav.field_guide'],
] as const

describe('routes', () => {
  it.each(NOT_BUILT)('%s renders NotBuilt with its name and makes no data calls', async (path, key) => {
    const b = mockBackend({ 'GET /api/session': () => json(200, SESSION) })
    renderApp([path])
    expect(await screen.findByRole('heading', { name: t(key) })).toBeInTheDocument()
    expect(screen.getByText(t('nav.not_built'))).toBeInTheDocument()
    expect(screen.getByText(t('nav.not_built_body'))).toBeInTheDocument()
    await settled(b)
    expect(new Set(b.paths())).toEqual(new Set(['/api/session']))
  })

  it('/import renders the import page (not the NotBuilt page) and no NotBuilt page shows the CLI hint', async () => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'GET /api/import/options': () => json(200, OPTIONS),
      'GET /api/import/current': () => json(200, NONE),
      'GET /api/import/batches': () => json(200, { items: [], has_more: false }),
    })
    const first = renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('nav.import_sd') })).toBeInTheDocument()
    expect(screen.queryByText(t('nav.not_built'))).toBeNull()
    first.unmount()
    renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    expect(screen.queryByText(t('nav.import_cli_hint'))).toBeNull()
  })

  it('/invite as a non-admin shows only the generic NotBuilt page', async () => {
    mockBackend({ 'GET /api/session': () => json(200, SESSION) })
    renderApp(['/invite'])
    expect(await screen.findByRole('heading', { name: t('nav.not_built') })).toBeInTheDocument()
    expect(screen.queryByText(t('nav.invite_teammate'))).toBeNull()
  })

  it('/invite as admin shows the entry name', async () => {
    mockBackend({
      'GET /api/session': () => json(200, { ...SESSION, user: { ...SESSION.user, role: 'admin' } }),
    })
    renderApp(['/invite'])
    expect(await screen.findByRole('heading', { name: t('nav.invite_teammate') })).toBeInTheDocument()
  })

  it('redirects signed-out users to /login', async () => {
    mockBackend({ 'GET /api/session': () => json(401, { error: { code: 'not_authenticated', message: 'x' } }) })
    renderApp(['/reports'])
    expect(await screen.findByRole('heading', { name: t('login.title') })).toBeInTheDocument()
  })
})

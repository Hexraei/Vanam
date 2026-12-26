import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { t } from '../i18n'
import { CARDS } from '../import/fixtures'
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
    const b = mockBackend({ 'GET /api/status': () => json(200, SESSION) })
    renderApp([path])
    expect(await screen.findByRole('heading', { name: t(key) })).toBeInTheDocument()
    expect(screen.getByText(t('nav.not_built'))).toBeInTheDocument()
    expect(screen.getByText(t('nav.not_built_body'))).toBeInTheDocument()
    await settled(b)
    expect(new Set(b.paths())).toEqual(new Set(['/api/status', '/api/notices']))
  })

  it('/import renders the import page (not the NotBuilt page)', async () => {
    mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'GET /api/imports/cards': () => json(200, CARDS),
      'GET /api/imports': () => json(200, { jobs: [] }),
    })
    renderApp(['/import'])
    expect(await screen.findByRole('heading', { name: t('nav.import_sd') })).toBeInTheDocument()
    expect(screen.queryByText(t('nav.not_built'))).toBeNull()
  })

  it('/invite as a non-admin shows only the generic NotBuilt page', async () => {
    mockBackend({ 'GET /api/status': () => json(200, SESSION) })
    renderApp(['/invite'])
    expect(await screen.findByRole('heading', { name: t('nav.not_built') })).toBeInTheDocument()
    expect(screen.queryByText(t('nav.invite_teammate'))).toBeNull()
  })

  it('/invite as admin shows the entry name', async () => {
    mockBackend({
      'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role: 'admin' } }),
    })
    renderApp(['/invite'])
    expect(await screen.findByRole('heading', { name: t('nav.invite_teammate') })).toBeInTheDocument()
  })

  it('redirects signed-out users to /login', async () => {
    mockBackend({ 'GET /api/status': () => json(401, { detail: 'log in required' }) })
    renderApp(['/reports'])
    expect(await screen.findByRole('heading', { name: t('login.title') })).toBeInTheDocument()
  })
})

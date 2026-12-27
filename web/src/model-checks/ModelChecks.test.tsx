import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ModelChecksOut, Role } from '../api/types'
import { t } from '../i18n'
import { SESSION, apiError, currentPath, json, mockBackend, renderApp, settled, type Handler } from '../test/harness'
import { pointsOf } from './data'
import { ACTIVE, BLOCKED, CANDIDATE, CHECKS, COMPARISON, EMPTY } from './fixtures'

afterEach(() => vi.unstubAllGlobals())

const ACTIVATE = 'POST /api/model-checks/candidates/3/activate'
const ROLLBACK = 'POST /api/model-checks/rollback'

function open(path: string, data: ModelChecksOut | (() => ModelChecksOut), role: Role = 'admin',
  routes: Record<string, Handler> = {}) {
  const b = mockBackend({
    'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role } }),
    'GET /api/model-checks': () => json(200, typeof data === 'function' ? data() : data),
    ...routes,
  })
  renderApp([path])
  return b
}
const button = (key: Parameters<typeof t>[0]) => screen.findByRole('button', { name: t(key) })
const posts = (b: ReturnType<typeof open>) => b.fetch.mock.calls.filter((c) => c[1]?.method === 'POST')

describe('Model checks page', () => {
  it.each(['ranger', 'protection'] as const)('asks for nothing and shows no numbers to %s', async (role) => {
    const b = open('/model-checks', CHECKS, role)
    expect(await screen.findByText(t('model_checks.no_access'))).toBeInTheDocument()
    await settled(b)
    expect(b.paths()).not.toContain('/api/model-checks')
  })

  it('shows measured numbers with their set, size, date, interval and limits', async () => {
    open('/model-checks', CHECKS, 'range_officer')
    expect(await screen.findByText('93.0%')).toBeInTheDocument()
    expect(screen.getByText('94.8%')).toBeInTheDocument()
    const measured = screen.getByText(/^Measured on the frozen test set/)
    expect(measured).toHaveTextContent('500 detection events')
    expect(measured).toHaveTextContent('2 May 2026')
    expect(measured).toHaveTextContent('90.4% to 94.9%')
    expect(measured).toHaveTextContent('92.5% to 96.4%')
    expect(screen.getByText(t('model_checks.overlap'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.scope'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.not_field'))).toBeInTheDocument()
  })

  it('draws the bars on a full scale from 0 to 100%', async () => {
    open('/model-checks', CHECKS)
    const bar = await screen.findByRole('img', { name: /field-net 2: 474 of 500/ })
    expect(Number(bar.querySelector('.mc-bar__fill')!.getAttribute('width'))).toBeCloseTo(360 * 0.948)
  })

  it('drops the overlap sentence only when the intervals are apart', async () => {
    const apart = { ...COMPARISON, candidate_result: { ...COMPARISON.candidate_result, ci95: [0.95, 0.99] as [number, number] } }
    open('/model-checks', { ...CHECKS, candidates: [{ ...CANDIDATE, evaluation: apart }] })
    await screen.findByText('94.8%')
    expect(screen.queryByText(t('model_checks.overlap'))).toBeNull()
  })

  it('switches between candidates and says why one is blocked', async () => {
    open('/model-checks', CHECKS)
    expect(await screen.findByText(t('model_checks.ready'))).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: 'View slow-net 2' }))
    expect(await screen.findByText(t('model_checks.blocked'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.block_licence'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.block_comparison_failed'))).toBeInTheDocument()
    expect(screen.getByText(/5 fewer than the other model/)).toBeInTheDocument()
  })

  it('an empty project: mock models are named as mock and unset values are not configured', async () => {
    open('/model-checks', EMPTY)
    expect(await screen.findAllByText(t('model_checks.kind_mock'))).toHaveLength(2)
    expect(screen.getByText(t('model_checks.no_candidates'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.test_set_none'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.calibration_none'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.timings_none'))).toBeInTheDocument()
    const settings = screen.getByRole('region', { name: t('model_checks.settings_title') })
    expect(within(settings).getAllByText(t('model_checks.not_configured'))).toHaveLength(4)
    expect(screen.getByText(t('model_checks.licences_body'))).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: t('model_checks.review_release') })).toBeNull()
  })

  it('stock models without weights, mock runs, mock timings and calibration carry their labels', async () => {
    open('/model-checks', {
      ...EMPTY,
      in_use: [{ ...EMPTY.in_use[0], kind: 'stock', weights_configured: false,
        last_run: { name: 'mock-det', version: '1', is_mock: true, at: '2026-05-01T10:00:00+05:30' } }, EMPTY.in_use[1]],
      calibration: { state: 'ok', limit: 0.2, model: 'd', version: '1', approved_by: 'Meena', approved_at: null,
        sample_size: 300, sample_misses: 2, ci95: [0.001, 0.024] },
      benchmarks: [{ at: '2026-05-01T10:00:00+05:30', is_mock: true, images: 1, crops: 3, platform: 'Windows',
        load_seconds: 0.1, detect_seconds: 0.2, classify_seconds: 0.3, detect_errors: 1, classify_errors: 1,
        detector: 'mock-det', classifier: 'mock-cls' }],
      benchmarks_unreadable: 2,
    })
    expect(await screen.findByText(t('model_checks.weights_missing'))).toBeInTheDocument()
    expect(screen.getByText(/Last analysis used a mock model: mock-det, 1 May 2026/)).toBeInTheDocument()
    expect(screen.getByText('2 of 300 frames were labelled as not empty')).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.calibration_scope'))).toBeInTheDocument()
    expect(screen.getByText('1 May 2026 / 1 image / Windows')).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.timings_mock'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.timings_scope'))).toBeInTheDocument()
    expect(screen.getByText(/Files with errors: 2/)).toBeInTheDocument()
    expect(screen.getByText('2 timing files could not be read.')).toBeInTheDocument()
  })

  it('offers a retry when loading fails', async () => {
    let fail = true
    open('/model-checks', CHECKS, 'admin', {
      'GET /api/model-checks': () => (fail ? apiError(403, 'x') : json(200, CHECKS)),
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(t('model_checks.error'))
    fail = false
    await userEvent.click(await button('model_checks.retry'))
    expect(await screen.findByText('94.8%')).toBeInTheDocument()
  })
})

describe('Review release', () => {
  it('an admin activates only after a second, explicit step', async () => {
    let active = false
    const b = open('/model-checks/candidates/3', () => (active ? ACTIVE : CHECKS), 'admin', {
      [ACTIVATE]: () => { active = true; return json(200, { role: 'classifier', active_candidate_id: 3 }) },
    })
    await userEvent.click(await button('model_checks.activate'))
    expect(posts(b)).toHaveLength(0)
    expect(screen.getByRole('button', { name: t('model_checks.confirm_no') })).toHaveFocus()
    await userEvent.click(await button('model_checks.confirm_yes'))
    const heading = await screen.findByRole('heading', { name: 'field-net 2 is in use' })
    expect(currentPath()).toBe('/model-checks/active')
    await waitFor(() => expect(heading).toHaveFocus())
    expect(JSON.parse(posts(b)[0][1].body)).toEqual({ evaluation_id: 7 })
  })

  it('cancel sends nothing and gives focus back', async () => {
    const b = open('/model-checks/candidates/3', CHECKS)
    await userEvent.click(await button('model_checks.activate'))
    await userEvent.keyboard('{Enter}') // focus is on Cancel
    expect(await button('model_checks.activate')).toHaveFocus()
    expect(posts(b)).toHaveLength(0)
  })

  it.each([
    [() => apiError(409, 'package_unusable', 'C:/secret'), 'model_checks.err_package'],
    [() => apiError(409, 'comparison_stale'), 'model_checks.err_stale'],
    [() => apiError(409, 'changed'), 'model_checks.err_changed'],
    [() => apiError(409, 'licence'), 'model_checks.err_blocked'],
    [() => json(403, { detail: 'only an admin can change the model in use' }), 'model_checks.err_forbidden'],
    [() => json(500, { detail: 'something went wrong' }), 'model_checks.err_unexpected'],
  ] as const)('a refusal is explained in our own words (%#)', async (answer, key) => {
    open('/model-checks/candidates/3', CHECKS, 'admin', { [ACTIVATE]: answer })
    await userEvent.click(await button('model_checks.activate'))
    await userEvent.click(await button('model_checks.confirm_yes'))
    expect(await screen.findByRole('alert')).toHaveTextContent(t(key))
    expect(currentPath()).toBe('/model-checks/candidates/3')
  })

  it('a range officer can read it but not activate', async () => {
    open('/model-checks/candidates/3', CHECKS, 'range_officer')
    expect(await screen.findByText(t('model_checks.admin_only'))).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('model_checks.activate') })).toBeNull()
    expect(screen.getByText('+1.8 points')).toBeInTheDocument()
    expect(screen.getByRole('rowheader', { name: 'Axis axis' })).toBeInTheDocument()
  })

  it('a blocked candidate has no activate button, even for an admin', async () => {
    open(`/model-checks/candidates/${BLOCKED.id}`, CHECKS)
    expect(await screen.findByText(t('model_checks.blocked'))).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('model_checks.activate') })).toBeNull()
  })

  it('says so when the candidate does not exist', async () => {
    open('/model-checks/candidates/99', CHECKS)
    expect(await screen.findByText(t('model_checks.not_found'))).toBeInTheDocument()
  })
})

describe('Active release', () => {
  it('rolls back only after the question, naming the model that was on screen', async () => {
    const b = open('/model-checks/active', ACTIVE, 'admin',
      { [ROLLBACK]: () => json(200, { role: 'classifier', active_candidate_id: 1 }) })
    await userEvent.click(await button('model_checks.roll_back'))
    expect(posts(b)).toHaveLength(0)
    await userEvent.click(await button('model_checks.confirm_rollback_yes'))
    await waitFor(() => expect(posts(b)).toHaveLength(1))
    expect(JSON.parse(posts(b)[0][1].body)).toEqual({ role: 'classifier', active_candidate_id: 3 })
  })

  it('a range officer sees the release without a roll back button', async () => {
    open('/model-checks/active', ACTIVE, 'range_officer')
    expect(await screen.findByText(t('model_checks.rollback_admin_only'))).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t('model_checks.roll_back') })).toBeNull()
    expect(screen.getByText(t('model_checks.not_field'))).toBeInTheDocument()
    expect(screen.getByText(t('model_checks.release_unmeasured'))).toBeInTheDocument() // old-net: no record
  })

  it('says when nothing registered is active', async () => {
    open('/model-checks/active', EMPTY)
    expect(await screen.findByRole('heading', { name: t('model_checks.active_none') })).toBeInTheDocument()
  })
})

describe('pointsOf', () => {
  const r = COMPARISON.baseline_result
  it('keeps the sign and never shows -0.0', () => {
    expect(pointsOf(r, { ...r, matched: 460 })).toBe('-1.0 points')
    expect(pointsOf(r, r)).toBe(t('model_checks.points_same'))
    expect(pointsOf({ ...r, events: 100000, matched: 50001 }, { ...r, events: 100000, matched: 50000 }))
      .toBe(t('model_checks.points_same'))
  })
})

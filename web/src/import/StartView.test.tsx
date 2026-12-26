import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import { apiError, json, renderApp, settled } from '../test/harness'
import { FOLDER, OPTIONS, PARTIAL, SD, batchRow, options, status } from './fixtures'
import { bodyOf, importBackend } from './testutil'

afterEach(() => vi.unstubAllGlobals())

const startButton = () => screen.queryByRole('button', { name: t('import.start_button') })

describe('StartView', () => {
  it('shows the empty state, the CLI hint and a refresh that refetches the sources', async () => {
    let fresh = false
    const b = importBackend({
      options: options({ sources: [], settings: { ...OPTIONS.settings, roots_configured: false } }),
      extra: { 'GET /api/import/sources': () => { fresh = true; return json(200, [SD]) } },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    expect(await screen.findByText(t('import.sources_empty'))).toBeInTheDocument()
    expect(screen.getByText(t('import.sources_cli_hint'))).toBeInTheDocument()
    expect(screen.getByText(t('nav.import_cli_command'))).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: t('import.sources_refresh') }))
    expect(await screen.findByRole('radio', { name: /CARD_A/ })).toBeInTheDocument()
    expect(fresh).toBe(true)
    expect(b.paths()).toContain('/api/import/sources')
    expect(screen.queryByText(t('import.sources_empty'))).toBeNull()
  })

  it('shows the roots hint instead of the CLI hint when import folders are set up', async () => {
    importBackend({ options: options({ sources: [] }) })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.sources_empty'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.sources_cli_hint'))).toBeNull()
    expect(screen.getByText(t('import.sources_roots_hint'))).toBeInTheDocument()
  })

  it('offers sources as one radio group; Start stays disabled until one is chosen', async () => {
    importBackend()
    const user = userEvent.setup()
    renderApp(['/import'])
    const group = await screen.findByRole('radiogroup', { name: t('import.sources_title') })
    const radios = within(group).getAllByRole('radio')
    expect(radios).toHaveLength(2)
    expect(startButton()).toBeDisabled()
    await user.click(radios[0])
    expect(startButton()).toBeEnabled()
    await user.click(radios[1])
    expect(radios.filter((r) => (r as HTMLInputElement).checked)).toHaveLength(1)
    expect(radios[1]).toBeChecked()
  })

  it('lists cameras with "Assign later" and sends the chosen values once, even on a double click', async () => {
    let release: (r: Response) => void = () => undefined
    const b = importBackend({
      options: options({ sources: [SD, FOLDER] }),
      extra: { 'POST /api/import': () => new Promise<Response>((r) => { release = r }) },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    const cam = screen.getByLabelText(t('import.camera_label'))
    expect(within(cam).getAllByRole('option').map((o) => o.textContent)).toEqual(
      [t('import.camera_assign_later'), 'C01 - Waterhole', 'C02'])
    await user.selectOptions(cam, 'C01')
    await user.type(screen.getByLabelText(t('import.label_label')), 'Visit 3')
    await user.selectOptions(screen.getByLabelText(t('import.backup_label')), 'bk-1')
    const btn = startButton()!
    await user.dblClick(btn)
    const posts = b.fetch.mock.calls.filter((c) => c[1]?.method === 'POST')
    expect(posts).toHaveLength(1)
    expect(bodyOf(posts[0][1])).toEqual({ source_id: 'src-1', camera: 'C01', label: 'Visit 3', backup_id: 'bk-1' })
    release(json(202, { kind: 'import', batch_id: 5, job_id: 1 }))
  })

  it('sends null camera for "Assign later"', async () => {
    const b = importBackend({ extra: { 'POST /api/import': () => json(202, { kind: 'import', batch_id: 1, job_id: 1 }) } })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    await user.click(startButton()!)
    await waitFor(() => expect(b.fetch.mock.calls.some((c) => c[1]?.method === 'POST')).toBe(true))
    const post = b.fetch.mock.calls.find((c) => c[1]?.method === 'POST')!
    expect(bodyOf(post[1])).toEqual({ source_id: 'src-1', camera: null, label: null, backup_id: null })
  })

  it('shows a plain message for a 409 and re-enables the form', async () => {
    importBackend({ extra: { 'POST /api/import': () => apiError(409, 'project_busy', 'lock at C:\\secret\\.ingest.lock') } })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    await user.click(startButton()!)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(t('import.err_project_busy'))
    expect(alert.textContent).not.toContain('secret')
    expect(startButton()).toBeEnabled()
  })

  it('a role that cannot start sees the page and history but no Start button', async () => {
    importBackend({
      options: options({ can_start: false }),
      batches: { items: [batchRow()], has_more: false },
    })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.protection_note'))).toBeInTheDocument()
    expect(startButton()).toBeNull()
    expect(screen.queryByRole('radiogroup')).toBeNull()
    expect(await screen.findByText(t('import.status_complete'))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: t('import.view_settings') })).toHaveAttribute('href', '/import/settings')
  })

  it('shows a link to the latest finished import and opens its result', async () => {
    importBackend({ current: status({ ...PARTIAL, status: 'complete', problems: [], problems_total: 0, needs_acknowledgement: false, counts_by_state: { copied_verified: 10 } }) })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('button', { name: t('import.latest_view') }))
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
  })
})

describe('History', () => {
  it('lists status chip, date, camera, counts, second copy and needs acknowledgement', async () => {
    importBackend({
      batches: {
        has_more: false,
        items: [
          batchRow(),
          batchRow({ id: 4, status: 'partial', camera: null, done: 8, total: 10, needs_acknowledgement: true,
            second_copy: { verified: 8, total: 10, target_label: 'Backup disk', skipped_reason: null } }),
        ],
      },
    })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.status_partial'))).toBeInTheDocument()
    expect(screen.getByText(t('import.needs_ack'))).toBeInTheDocument()
    expect(screen.getByText(t('import.history_camera_none'))).toBeInTheDocument()
    expect(screen.getByText(t('import.history_camera', { camera: 'C01' }))).toBeInTheDocument()
    expect(screen.getByText(/8 of 10 files/)).toBeInTheDocument()
    expect(screen.getByText(/120 of 120 files/)).toBeInTheDocument()
    expect(screen.getByText(new RegExp(t('import.second_verified', { verified: 8, total: 10 })))).toBeInTheDocument()
    expect(screen.getByText(new RegExp(t('import.no_second_copy')))).toBeInTheDocument()
    expect(screen.getAllByText(/2 Jan 2027/).length).toBe(2)
  })

  it('has an empty state and a has_more note', async () => {
    importBackend()
    const first = renderApp(['/import'])
    expect(await screen.findByText(t('import.history_empty'))).toBeInTheDocument()
    first.unmount()
    importBackend({ batches: { items: [batchRow()], has_more: true } })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.history_more'))).toBeInTheDocument()
  })
})

describe('SettingsView', () => {
  it('is read-only, shows Not set for nulls and the card sentence', async () => {
    const b = importBackend({ options: options({ settings: { timezone: null, session_idle_minutes: 30, session_max_hours: null, project_name: 'Demo Reserve', roots_configured: true, project_folder: 'D:\\vanam\\demo', visit_gap_minutes: 45, video_handling: null, species_list: null } }) })
    renderApp(['/import/settings'])
    expect(await screen.findByText(t('import.settings_unchanged'))).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: t('import.settings_title') })).toBeInTheDocument()
    expect(within(screen.getByRole('main')).getByText('Demo Reserve')).toBeInTheDocument()
    expect(screen.getAllByText(t('import.settings_not_set')).length).toBeGreaterThanOrEqual(3)
    expect(screen.getByText('D:\\vanam\\demo')).toBeInTheDocument()
    expect(screen.getByText(t('import.settings_roots_yes'))).toBeInTheDocument()
    expect(screen.getByText('45')).toBeInTheDocument()
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(screen.queryByRole('button', { name: /save/i })).toBeNull()
    expect(screen.getByRole('link', { name: t('import.back') })).toHaveAttribute('href', '/import')
    await settled(b)
    expect(b.paths()).not.toContain('/api/import/current')
  })
})


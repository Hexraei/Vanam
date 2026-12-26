import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import { json, refusal, renderApp, settled } from '../test/harness'
import { CARD, CARDS, COMPLETE, PARTIAL, QUEUED, RUNNING, job } from './fixtures'
import { bodyOf, importBackend, posts } from './testutil'

afterEach(() => vi.unstubAllGlobals())
const startButton = () => screen.getByRole('button', { name: t('import.start_button') })

describe('StartView', () => {
  it('offers exactly the cards the server lists, and no way to type a path', async () => {
    importBackend()
    const user = userEvent.setup()
    renderApp(['/import'])
    const group = await screen.findByRole('radiogroup', { name: t('import.sources_title') })
    const radios = within(group).getAllByRole('radio')
    expect(radios).toHaveLength(2)
    expect(screen.getByText(CARD.path)).toBeInTheDocument()
    expect(screen.getAllByRole('textbox')).toEqual([screen.getByLabelText(t('import.label_label'))])
    expect(startButton()).toBeDisabled()
    await user.click(radios[0])
    expect(startButton()).toBeEnabled()
    await user.click(radios[1])
    expect(radios.map((r) => (r as HTMLInputElement).checked)).toEqual([false, true])
  })

  it('import folders not set up: says so, with the command line way', async () => {
    importBackend({ cards: { import_enabled: false, cards: [] } })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.sources_off'))).toBeInTheDocument()
    expect(screen.getByText(t('nav.import_cli_command'))).toBeInTheDocument()
    expect(screen.queryByText(t('import.sources_empty'))).toBeNull()
    expect(startButton()).toBeDisabled()
  })

  it('no card found: says so, and Refresh finds one inserted since', async () => {
    let cards = { import_enabled: true, cards: [] as typeof CARDS.cards }
    importBackend({ extra: { 'GET /api/imports/cards': () => json(200, cards) } })
    const user = userEvent.setup()
    renderApp(['/import'])
    expect(await screen.findByText(t('import.sources_empty'))).toBeInTheDocument()
    expect(screen.queryByText(t('nav.import_cli_command'))).toBeNull()
    cards = CARDS
    await user.click(await screen.findByRole('button', { name: t('import.sources_refresh') }))
    expect(await screen.findByRole('radio', { name: /CARD_A/ })).toBeInTheDocument()
  })

  it('a chosen card that is gone after Refresh is no longer chosen', async () => {
    let cards = CARDS
    importBackend({ extra: { 'GET /api/imports/cards': () => json(200, cards) } })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    cards = { ...CARDS, cards: [CARDS.cards[1]] }
    await user.click(screen.getByRole('button', { name: t('import.sources_refresh') }))
    await waitFor(() => expect(screen.getAllByRole('radio')).toHaveLength(1))
    expect(startButton()).toBeDisabled()
  })

  it('sends the chosen values once, even on a double click, then follows that import', async () => {
    let release: (r: Response) => void = () => undefined
    const b = importBackend({
      extra: {
        'POST /api/imports': () => new Promise<Response>((r) => { release = r }),
        'GET /api/imports/8': () => json(200, job({ ...RUNNING, id: 8 })),
      },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    const cam = screen.getByLabelText(t('import.camera_label'))
    await waitFor(() => expect(within(cam).getAllByRole('option').map((o) => o.textContent)).toEqual(
      [t('import.camera_assign_later'), 'C01 - Waterhole', 'C02']))
    await user.selectOptions(cam, 'C01')
    await user.type(screen.getByLabelText(t('import.label_label')), ' Visit 3 ')
    await user.dblClick(startButton())
    expect(posts(b)).toHaveLength(1)
    expect(bodyOf(posts(b)[0].init)).toEqual({ source: CARD.path, camera: 'C01', label: 'Visit 3' })
    release(json(201, { job: job({ id: 8 }), created: true }))
    expect(await screen.findByText('30 of 120 files looked at')).toBeInTheDocument()
    expect(b.paths()).toContain('/api/imports/8')
    expect(screen.queryByText(t('import.already_importing'))).toBeNull()
  })

  it('says so when the card already had an import, because the choices made now were not used', async () => {
    importBackend({
      extra: {
        'POST /api/imports': () => json(201, { job: QUEUED, created: false }),
        'GET /api/imports/5': () => json(200, QUEUED),
      },
    })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    await user.click(startButton())
    expect(await screen.findByText(t('import.already_importing'))).toBeInTheDocument()
  })

  it.each([
    [403, 'that folder is not in an allowed import folder ([app] import_roots in vanam.toml)', 'import.err_outside_allowed_roots'],
    [403, 'importing a folder is turned off: no folders are listed', 'import.err_import_off'],
    [400, 'that folder does not exist', 'import.err_unknown_source'],
    [500, 'something went wrong in D:\\secret', 'import.err_unexpected'],
  ] as const)('a refused start (%s %s) shows our own sentence and keeps the form', async (status, detail, key) => {
    importBackend({ extra: { 'POST /api/imports': () => refusal(status, detail) } })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('radio', { name: /CARD_A/ }))
    await user.click(startButton())
    expect(await screen.findByRole('alert')).toHaveTextContent(t(key))
    expect(document.body.textContent).not.toMatch(/vanam\.toml\)|secret/)
    expect(startButton()).toBeEnabled()
  })

  it('without a camera list the import can still start, and the page says why the list is empty', async () => {
    importBackend({ extra: { 'GET /api/home': () => refusal(404, 'Not Found') } })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.cameras_error'))).toBeInTheDocument()
    expect(within(screen.getByLabelText(t('import.camera_label'))).getAllByRole('option')).toHaveLength(1)
  })

  it('a role that cannot import sees why, and nothing is asked from the import routes', async () => {
    const b = importBackend({ role: 'protection' })
    renderApp(['/import'])
    expect(await screen.findByText(t('import.role_note'))).toBeInTheDocument()
    await settled(b)
    expect(b.paths().filter((p) => p.startsWith('/api/import'))).toEqual([])
  })

  it('links to the latest finished import', async () => {
    importBackend({ jobs: [COMPLETE] })
    const user = userEvent.setup()
    renderApp(['/import'])
    await user.click(await screen.findByRole('link', { name: t('import.latest_view') }))
    expect(await screen.findByRole('heading', { name: t('import.verified_title') })).toBeInTheDocument()
  })
})

describe('History', () => {
  it('lists status, date, camera, copied files, label and what still needs acknowledgement', async () => {
    importBackend({ jobs: [COMPLETE, job({ ...PARTIAL, camera: null, second_copy: { verified: 8, total: 10, target_label: null, skipped_reason: null } })] })
    renderApp(['/import'])
    const list = within((await screen.findByText(t('import.history_title'))).closest('section')!)
    expect(await list.findByText(t('import.status_partial'))).toBeInTheDocument()
    expect(list.getByText(t('import.needs_ack'))).toBeInTheDocument()
    expect(list.getByText(t('import.history_camera', { camera: 'C01' }))).toBeInTheDocument()
    expect(list.getByText(t('import.history_camera_none'))).toBeInTheDocument()
    expect(list.getByText(/^120 files copied and checked/)).toHaveTextContent(t('import.second_unknown'))
    expect(list.getByText(/^8 files copied and checked/)).toHaveTextContent('Verified second copy: 8 of 10 files')
    expect(list.getAllByText('2 Jan 2027')).toHaveLength(2)
    expect(list.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/import/jobs/5', '/import/jobs/6'])
  })

  it('has an empty state and says what the list leaves out', async () => {
    importBackend()
    renderApp(['/import'])
    expect(await screen.findByText(t('import.history_empty'))).toBeInTheDocument()
    expect(screen.getByText(t('import.history_scope'))).toBeInTheDocument()
  })
})

describe('SettingsView', () => {
  it('shows only what the server tells and never "Not set" for what it does not', async () => {
    const b = importBackend()
    renderApp(['/import/settings'])
    expect(await screen.findByText(t('import.settings_roots_yes'))).toBeInTheDocument()
    expect(screen.getByText(t('import.settings_elsewhere'))).toBeInTheDocument()
    expect(screen.queryByText(/^Not set$/)).toBeNull()
    expect(screen.queryByRole('textbox')).toBeNull()
    await settled(b)
    expect(b.paths()).not.toContain('/api/imports')
  })
})

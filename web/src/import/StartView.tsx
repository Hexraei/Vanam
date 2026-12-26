import { useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import type { CardsOut, ImportJob } from '../api/types'
import { useCameras } from '../home/data'
import { t, type CopyKey } from '../i18n'
import { OUTCOME_KEY, describeApiError, outcomeOf, useCards, useStartImport } from './data'
import { History } from './History'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

function NoCards({ enabled }: { enabled: boolean }) {
  return (
    <div className="import-empty">
      <p>{t(enabled ? 'import.sources_empty' : 'import.sources_off')}</p>
      {enabled ? <p>{t('import.sources_roots_hint')}</p> : (
        <>
          <p>{t('import.sources_cli_hint')}</p>
          <p><code>{t('nav.import_cli_command')}</code></p>
        </>
      )}
    </div>
  )
}

export function StartView({ cards, latest, focusHeading, onStarted }: {
  cards: CardsOut
  /** The newest import, when it is over. */
  latest: ImportJob | undefined
  /** Focus the heading on arrival (set when the user comes back from a result). */
  focusHeading: boolean
  onStarted(job: ImportJob, created: boolean): void
}) {
  const start = useStartImport()
  const { refetch, isFetching } = useCards()
  const cameras = useCameras()
  const heading = useHeadingFocus<HTMLHeadingElement>(focusHeading)
  const [source, setSource] = useState<string | null>(null)
  const [camera, setCamera] = useState('')
  const [label, setLabel] = useState('')
  const [error, setError] = useState<CopyKey | null>(null)
  const sending = useRef(false)
  const legendId = useId()
  const chosen = cards.cards.some((c) => c.path === source) ? source : null

  async function refresh() {
    setError(null)
    const r = await refetch()
    if (r.error) setError(describeApiError(r.error))
  }

  function submit(ev: FormEvent) {
    ev.preventDefault()
    if (chosen === null || sending.current) return
    sending.current = true
    setError(null)
    start.mutate({
      source: chosen, camera: camera === '' ? null : camera, label: label.trim() === '' ? null : label.trim(),
    }, {
      onSuccess: (out) => onStarted(out.job, out.created),
      onError: (e) => setError(describeApiError(e)),
      onSettled: () => { sending.current = false },
    })
  }

  return (
    <div className="import">
      <header className="import-hero">
        <h1 className="import-hero__title" tabIndex={-1} ref={heading}>{t('nav.import_sd')}</h1>
        <p className="import-hero__sub">{t('import.intro')}</p>
      </header>

      {latest && (
        <section className="import-card" aria-labelledby="import-latest-title">
          <h2 className="import-card__title" id="import-latest-title">{t('import.latest_title')}</h2>
          <div className="import-batch__top">
            <span className={`import-chip import-chip--${outcomeOf(latest)}`}>{t(OUTCOME_KEY[outcomeOf(latest)])}</span>
            {latest.label && <bdi>{latest.label}</bdi>}
            <Link className="import-link" to={`/import/jobs/${latest.id}`}>{t('import.latest_view')}</Link>
          </div>
        </section>
      )}

      <form className="import-card import-form" onSubmit={submit} aria-label={t('import.sources_title')}>
        <fieldset className="import-field">
          <legend className="import-card__title" id={legendId}>{t('import.sources_title')}</legend>
          {cards.cards.length === 0 ? <NoCards enabled={cards.import_enabled} /> : (
            <div role="radiogroup" aria-labelledby={legendId} className="import-sources">
              {cards.cards.map((c) => (
                <label className="import-source" key={c.path}>
                  <input type="radio" name="source" value={c.path} checked={chosen === c.path}
                    onChange={() => setSource(c.path)} />
                  <span>
                    {/* A card in the root of a drive has no folder name of its own. */}
                    <span className="import-source__label"><bdi>{c.label || c.path}</bdi></span>
                    <br />
                    <span className="import-source__meta"><bdi>{c.path}</bdi></span>
                  </span>
                </label>
              ))}
            </div>
          )}
          <div>
            <button type="button" className="btn btn-secondary" onClick={() => void refresh()} disabled={isFetching}>
              {isFetching ? t('import.sources_refreshing') : t('import.sources_refresh')}
            </button>
          </div>
        </fieldset>

        <div className="import-field">
          <label className="import-field__label" htmlFor="import-camera">{t('import.camera_label')}</label>
          <select id="import-camera" className="import-input" value={camera}
            aria-describedby={cameras.isError ? 'import-camera-hint' : undefined}
            onChange={(e) => setCamera(e.target.value)}>
            <option value="">{t('import.camera_assign_later')}</option>
            {cameras.data?.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name ? t('import.camera_code_name', { code: c.code, name: c.name }) : c.code}
              </option>
            ))}
          </select>
          {cameras.isError && (
            <span className="import-field__hint" id="import-camera-hint">{t('import.cameras_error')}</span>
          )}
        </div>

        <div className="import-field">
          <label className="import-field__label" htmlFor="import-label">{t('import.label_label')}</label>
          <input id="import-label" className="import-input" type="text" maxLength={120} value={label}
            aria-describedby="import-label-hint" onChange={(e) => setLabel(e.target.value)} />
          <span className="import-field__hint" id="import-label-hint">{t('import.label_hint')}</span>
        </div>

        {error && <p role="alert" className="import-error">{t(error)}</p>}

        <div className="import-actions">
          <Link className="import-link" to="/import/settings">{t('import.view_settings')}</Link>
          <button type="submit" className="btn btn-primary" disabled={chosen === null || start.isPending}>
            {start.isPending ? t('import.starting') : t('import.start_button')}
          </button>
        </div>
      </form>

      <History />
    </div>
  )
}

import { useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import { t } from '../i18n'
import {
  describeApiError, importKeys, rememberBackup, sourceName, useStartImport,
  type ImportOptions, type ImportStatus, type StartOut,
} from './data'
import { History } from './History'
import { useHeadingFocus } from './useHeadingFocus'
import type { CopyKey } from '../i18n'
import './import.css'

const STATUS_KEY = {
  none: 'import.status_none', running: 'import.status_running', complete: 'import.status_complete',
  partial: 'import.status_partial', interrupted: 'import.status_interrupted', failed: 'import.status_failed',
} as const

interface Props {
  options: ImportOptions
  latest: ImportStatus
  /** Focus the heading on arrival (set when the user comes back from a result). */
  focusHeading: boolean
  onViewResult(): void
  onStarted?(out: StartOut): void
}

export function StartView({ options, latest, focusHeading, onViewResult, onStarted }: Props) {
  const queryClient = useQueryClient()
  const start = useStartImport()
  const heading = useHeadingFocus<HTMLHeadingElement>(focusHeading)
  const [sourceId, setSourceId] = useState<string | null>(null)
  const [camera, setCamera] = useState('')
  const [label, setLabel] = useState('')
  const [backup, setBackup] = useState('')
  const [error, setError] = useState<CopyKey | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const sending = useRef(false)
  const legendId = useId()
  const sources = options.sources
  const chosen = sources.some((s) => s.id === sourceId) ? sourceId : null

  async function refresh() {
    setRefreshing(true)
    setError(null)
    try {
      const fresh = await api.get('/api/import/sources')
      // A second copy disk inserted meanwhile appears too: the options are fetched again first.
      await queryClient.invalidateQueries({ queryKey: importKeys.options })
      queryClient.setQueryData<ImportOptions>(importKeys.options, (o) => (o ? { ...o, sources: fresh } : o))
    } catch (e) {
      setError(describeApiError(e))
    } finally {
      setRefreshing(false)
    }
  }

  function submit(ev: FormEvent) {
    ev.preventDefault()
    if (chosen === null || sending.current) return
    sending.current = true
    setError(null)
    start.mutate({
      source_id: chosen, camera: camera === '' ? null : camera,
      label: label.trim() === '' ? null : label.trim(), backup_id: backup === '' ? null : backup,
    }, {
      onSuccess: (out) => {
        rememberBackup(queryClient, out.batch_id, backup === '' ? null : backup)
        onStarted?.(out)
      },
      onError: (e) => {
        setError(describeApiError(e))
        if (e instanceof ApiError && e.code === 'import_running') {
          void queryClient.invalidateQueries({ queryKey: importKeys.all })
        }
      },
      onSettled: () => { sending.current = false },
    })
  }

  return (
    <div className="import">
      <header className="import-hero">
        <h1 className="import-hero__title" tabIndex={-1} ref={heading}>{t('nav.import_sd')}</h1>
        <p className="import-hero__sub">{t('import.intro')}</p>
      </header>

      {latest.status !== 'none' && latest.status !== 'running' && (
        <section className="import-card" aria-labelledby="import-latest-title">
          <h2 className="import-card__title" id="import-latest-title">{t('import.latest_title')}</h2>
          <div className="import-batch__top">
            <span className={`import-chip import-chip--${latest.status}`}>{t(STATUS_KEY[latest.status])}</span>
            {sourceName(latest, sources) && <span>{sourceName(latest, sources)}</span>}
            <button type="button" className="import-link" onClick={onViewResult}>{t('import.latest_view')}</button>
          </div>
        </section>
      )}

      {options.can_start ? (
        <form className="import-card import-form" onSubmit={submit} aria-label={t('import.sources_title')}>
          <fieldset className="import-field">
            <legend className="import-card__title" id={legendId}>{t('import.sources_title')}</legend>
            {sources.length === 0 ? (
              <div className="import-empty">
                <p>{t('import.sources_empty')}</p>
                {options.settings.roots_configured ? (
                  <p>{t('import.sources_roots_hint')}</p>
                ) : (
                  <>
                    <p>{t('import.sources_cli_hint')}</p>
                    <p><code>{t('nav.import_cli_command')}</code></p>
                  </>
                )}
              </div>
            ) : (
              <div role="radiogroup" aria-labelledby={legendId} className="import-sources">
                {sources.map((s) => (
                  <label className="import-source" key={s.id}>
                    <input type="radio" name="source" value={s.id} checked={chosen === s.id}
                      onChange={() => setSourceId(s.id)} />
                    <span>
                      <span className="import-source__label">{s.label}</span>
                      <br />
                      <span className="import-source__meta">
                        {t(s.kind === 'removable' ? 'import.source_removable' : 'import.source_folder')} · {s.display_path}
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            )}
            <div>
              <button type="button" className="btn btn-secondary" onClick={() => void refresh()} disabled={refreshing}>
                {refreshing ? t('import.sources_refreshing') : t('import.sources_refresh')}
              </button>
            </div>
          </fieldset>

          <div className="import-field">
            <label className="import-field__label" htmlFor="import-camera">{t('import.camera_label')}</label>
            <select id="import-camera" className="import-input" value={camera} onChange={(e) => setCamera(e.target.value)}>
              <option value="">{t('import.camera_assign_later')}</option>
              {options.cameras.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.name ? t('import.camera_code_name', { code: c.code, name: c.name }) : c.code}
                </option>
              ))}
            </select>
          </div>

          <div className="import-field">
            <label className="import-field__label" htmlFor="import-label">{t('import.label_label')}</label>
            <input id="import-label" className="import-input" type="text" maxLength={120} value={label}
              aria-describedby="import-label-hint" onChange={(e) => setLabel(e.target.value)} />
            <span className="import-field__hint" id="import-label-hint">{t('import.label_hint')}</span>
          </div>

          <div className="import-field">
            <label className="import-field__label" htmlFor="import-backup">{t('import.backup_label')}</label>
            <select id="import-backup" className="import-input" value={backup} onChange={(e) => setBackup(e.target.value)}>
              <option value="">{t('import.backup_none')}</option>
              {options.backup_targets.map((b) => (
                <option key={b.id} value={b.id}>{b.label} ({b.display_path})</option>
              ))}
            </select>
          </div>

          {error && <p role="alert" className="import-error">{t(error)}</p>}

          <div className="import-actions">
            <Link className="import-link" to="/import/settings">{t('import.view_settings')}</Link>
            <button type="submit" className="btn btn-primary" disabled={chosen === null || start.isPending}>
              {start.isPending ? t('import.starting') : t('import.start_button')}
            </button>
          </div>
        </form>
      ) : (
        <section className="import-card">
          <p className="t-body">{t('import.protection_note')}</p>
          <div className="import-actions">
            <Link className="import-link" to="/import/settings">{t('import.view_settings')}</Link>
          </div>
        </section>
      )}

      <History />
    </div>
  )
}

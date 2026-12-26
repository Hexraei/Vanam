import { useEffect, useRef, useState } from 'react'
import type { AuditItem, AuditOut, AuditResult, AuditSample } from '../api/types'
import * as assets from '../assets/manifest'
import { useSession } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t, type CopyKey } from '../i18n'
import {
  canAudit, describeError, exactPercent, highPercent, lowPercent, stamp, useAnswer, useAudit, useDraw, useShortcuts,
} from './data'
import { Header, Key, LoadError, Loading, Photo } from './parts'

type Choice = AuditResult | 'something' | null
const FOUND: ReadonlyArray<readonly [Exclude<AuditResult, 'empty_confirmed'>, string, CopyKey]> = [
  ['animal_found', 'W', 'archive.audit_wildlife'],
  ['person_found', 'P', 'archive.audit_person'],
  ['vehicle_found', 'V', 'archive.audit_vehicle'],
]
const HARE = [
  ['rear', assets.hareRearGrasses], ['hare', assets.hare], ['leaves', assets.hareLeaves],
  ['fern', assets.hareFern], ['grass', assets.hareGrass], ['butterfly', assets.hareButterfly],
] as const

function Question({ item, busy, onSave, onLater }:
  { item: AuditItem; busy: boolean; onSave(r: AuditResult): void; onLater?(): void }) {
  const [choice, setChoice] = useState<Choice>(null)
  const [ready, setReady] = useState(false)
  const save = useRef<HTMLButtonElement>(null)
  const final = choice === 'something' ? null : choice
  const something = choice !== null && choice !== 'empty_confirmed'
  // A choice is not saved by one key: focus goes to Save, so Enter confirms it.
  useEffect(() => { if (final) save.current?.focus() }, [final])
  const pick = (c: Choice) => () => { if (!busy && ready) setChoice(c) }
  useShortcuts({
    e: pick('empty_confirmed'), r: pick('something'), u: choice === null ? undefined : pick(null),
    ...(something ? Object.fromEntries(FOUND.map(([r, key]) => [key.toLowerCase(), pick(r)])) : {}),
  })
  return (
    <section className="archive-audit" aria-label={t('archive.audit_question')}>
      <Photo className="archive-audit__photo" src={`/api/frames/${item.frame_id}`} alt={t('archive.audit_alt')}
        onReady={setReady} />
      <div className="archive-audit__panel">
        <h2 className="archive-audit__question">{t('archive.audit_question')}</h2>
        <p className="archive__sub">{t('archive.audit_question_hint')}</p>
        {item.archived_by_you && <p className="archive__small">{t('archive.audit_same_person')}</p>}
        <button type="button" className="archive-choice" aria-pressed={something} disabled={!ready || busy}
          aria-keyshortcuts="R" onClick={pick('something')}><Key>R</Key>{t('archive.audit_something')}</button>
        {something && (
          <div className="archive-audit__kinds" role="group" aria-label={t('archive.audit_what')}>
            {FOUND.map(([r, key, label]) => (
              <button key={r} type="button" className="archive-choice" aria-pressed={choice === r} disabled={busy}
                aria-keyshortcuts={key} onClick={pick(r)}><Key>{key}</Key>{t(label)}</button>
            ))}
          </div>
        )}
        <button type="button" className="archive-choice" aria-pressed={choice === 'empty_confirmed'}
          disabled={!ready || busy} aria-keyshortcuts="E" onClick={pick('empty_confirmed')}>
          <Key>E</Key>{t('archive.audit_nothing')}
        </button>
        <button type="button" ref={save} className="btn btn-primary" disabled={final === null || busy}
          onClick={() => { if (final) onSave(final) }}>
          {t(busy ? 'archive.audit_saving' : something ? 'archive.audit_save_restore' : 'archive.audit_save_keep')}
        </button>
        <p className="archive__small">{t('archive.audit_once')}</p>
        {choice !== null && (
          <button type="button" className="archive-link" disabled={busy} aria-keyshortcuts="U" onClick={pick(null)}>
            <Key>U</Key>{t('archive.audit_clear')}
          </button>
        )}
        {onLater && (
          <button type="button" className="archive-link" disabled={busy} onClick={onLater}>{t('archive.audit_later')}</button>
        )}
      </div>
    </section>
  )
}

function Restored({ result, more, onNext }: { result: AuditResult; more: boolean; onNext(): void }) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => button.current?.focus(), [])
  return (
    <section className="archive-restored" aria-labelledby="archive-restored">
      <div role="status">
        <h2 id="archive-restored" className="archive-audit__question">{t('archive.audit_restored_title')}</h2>
        <p className="archive__sub">
          {t(result === 'animal_found' ? 'archive.audit_restored_body' : 'archive.audit_restored_people')}
        </p>
      </div>
      {result === 'animal_found' && (
        <div className="archive-hare" aria-hidden="true">
          {HARE.map(([name, src]) => <img key={name} className={`archive-hare__${name}`} src={src} alt="" />)}
        </div>
      )}
      <button type="button" ref={button} className="btn btn-primary archive-main" onClick={onNext}>
        {t(more ? 'archive.audit_next' : 'archive.audit_results')}
      </button>
    </section>
  )
}

function Result({ s, limit }: { s: AuditSample; limit: number | null }) {
  return (
    <li className="archive-result">
      <h3 className="archive-item__name">{t('archive.result_drawn', { at: stamp(s.drawn_at) })}</h3>
      {s.mock && <p><strong>{t('archive.result_mock')}</strong></p>}
      {s.interval === null || s.found === null ? (
        <p>{t('archive.result_unfinished', { answered: formatNumber(s.answered), drawn: formatNumber(s.drawn) })}</p>
      ) : (
        <>
          <p>{t('archive.result_line', {
            drawn: formatNumber(s.drawn), total: formatNumber(s.population), found: formatNumber(s.found),
          })}</p>
          <p>{t('archive.result_interval', { low: lowPercent(s.interval.low), high: highPercent(s.interval.high) })}</p>
          <p>{limit === null || s.limit_shown_met === null ? t('archive.result_no_limit')
            : t(s.limit_shown_met ? 'archive.result_limit_met' : 'archive.result_limit_not', { limit: exactPercent(limit) })}</p>
        </>
      )}
    </li>
  )
}

function Draw({ data }: { data: AuditOut }) {
  const draw = useDraw()
  const size = data.audit_sample_photos
  return (
    <section className="archive-draw" aria-labelledby="archive-draw">
      <h2 id="archive-draw" className="archive-item__name">{t('archive.draw_title')}</h2>
      <p className="archive__sub">
        {size === null ? t('archive.draw_size_unset')
          : t('archive.draw_size', { n: formatNumber(size), left: formatNumber(data.not_drawn_yet) })}
      </p>
      {data.not_drawn_yet === 0 && <p className="archive__sub">{t('archive.draw_none')}</p>}
      {draw.error && <p role="alert" className="archive-alert">{t(describeError(draw.error))}</p>}
      <div className="archive-actions">
        <button type="button" className="btn btn-primary archive-main" onClick={() => draw.mutate()}
          disabled={size === null || data.not_drawn_yet === 0 || draw.isPending}>
          {t(draw.isPending ? 'archive.drawing' : 'archive.draw_button')}
        </button>
      </div>
    </section>
  )
}

function AuditBody({ data }: { data: AuditOut }) {
  const answer = useAnswer()
  /** Photos put off on this screen: they come round again after the others. */
  const [later, setLater] = useState<number[]>([])
  const [saved, setSaved] = useState<AuditResult | null>(null)
  const { todo, samples } = data
  const queue = [...todo.filter((i) => !later.includes(i.id)),
    ...later.flatMap((id) => todo.filter((i) => i.id === id))]
  const item = queue[0]
  const open = samples.find((s) => s.answered < s.drawn)
  const restored = saved !== null && saved !== 'empty_confirmed'
  return (
    <>
      <p className="archive-status" role="status">{saved === 'empty_confirmed' ? t('archive.audit_kept') : ''}</p>
      {answer.error && <p role="alert" className="archive-alert">{t(describeError(answer.error))}</p>}
      {restored ? <Restored result={saved} more={item !== undefined} onNext={() => setSaved(null)} />
        : item && open ? (
          <>
            <p className="archive__sub">{t('archive.audit_progress', {
              n: formatNumber(Math.min(open.answered + 1, open.drawn)), total: formatNumber(open.drawn),
              answered: formatNumber(open.answered),
            })}</p>
            <Question key={item.id} item={item} busy={answer.isPending}
              onSave={(result) => {
                setSaved(null)
                answer.mutate({ id: item.id, result }, { onSuccess: () => setSaved(result) })
              }}
              onLater={queue.length > 1 ? () => {
                setSaved(null)
                setLater((l) => [...l.filter((id) => id !== item.id), item.id])
              } : undefined} />
          </>
        ) : <Draw data={data} />}
      <section aria-labelledby="archive-results">
        <h2 id="archive-results" className="archive-item__name">{t('archive.results_title')}</h2>
        {samples.length === 0 ? <p className="archive__sub">{t('archive.results_none')}</p> : (
          <>
            <ul className="archive-list">
              {samples.map((s) => <Result key={s.id} s={s} limit={data.miss_rate_limit} />)}
            </ul>
            <p className="archive__small">{t('archive.result_scope')}</p>
          </>
        )}
      </section>
    </>
  )
}

export function Audit() {
  const { user } = useSession()
  const allowed = canAudit(user.role)
  const q = useAudit(allowed)
  return (
    <div className="archive">
      <Header title={t('archive.audit_title')} sub={t('archive.audit_sub')} />
      {!allowed ? <p>{t('archive.audit_role')}</p>
        : q.data ? <AuditBody data={q.data} />
          : q.isError ? <LoadError onRetry={() => void q.refetch()} /> : <Loading />}
    </div>
  )
}

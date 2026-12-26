import { t, tCount } from '../i18n'
import type { HomeOut } from './data'
import { currentIsoWeek, formatDay, formatNumber, formatRange, formatWeekday, shiftWeek } from './format'

const W = 310
const H = 190
const BASE = 150   // bar baseline; day labels sit below
const TOP = 22     // room for the count label over the tallest bar
const SLOT = W / 7
const BAR = 24
const MIN_BAR = 2   // a non-zero count is always visible

export function WeekCounts({ week, busy, error, onGo }: {
  week: HomeOut['week']
  busy: boolean
  error: boolean
  onGo(target: string): void
}) {
  const monday = week.days[0]?.date ?? ''
  const prev = shiftWeek(monday, -1)
  const nextRaw = shiftWeek(monday, 1)
  // Nothing can be captured after the current week, so Next stops there.
  const now = currentIsoWeek()
  const next = nextRaw !== null && now !== null && nextRaw > now ? null : nextRaw
  const range = week.days.length === 7
    ? formatRange(week.days[0].date, week.days[6].date) : null
  const counts = week.days.map((d) => d.events)
  const known = counts.length > 0 && counts.every((c) => c !== null)
  const max = Math.max(1, ...counts.map((c) => c ?? 0))
  const go = (target: string | null) => { if (target && !busy) onGo(target) }
  return (
    <section className="card week" aria-labelledby="week-title">
      <div className="card__head">
        <h2 id="week-title" className="t-section">{t('home.events_by_week')}</h2>
      </div>
      <div className="week__picker" role="group" aria-label={t('home.week_nav_label')}>
        <button type="button" className="week__step" aria-label={t('home.week_prev')}
          aria-disabled={busy || prev === null} onClick={() => go(prev)}>
          <span aria-hidden="true">{'\u2039'}</span>
        </button>
        <span className="week__range" aria-live="polite">{range ?? week.iso_week}</span>
        <button type="button" className="week__step" aria-label={t('home.week_next')}
          aria-disabled={busy || next === null} onClick={() => go(next)}>
          <span aria-hidden="true">{'\u203A'}</span>
        </button>
      </div>
      {error && <p className="inline-error" role="alert">{t('home.week_error')}</p>}
      {known ? (
        <>
          <p className="week__total">
            <span className="week__total-n">{formatNumber(week.total_events ?? 0)}</span>
            <span className="week__total-s">{week.iso_week === now
              ? t('home.this_week') : t('home.other_week', { date: formatDay(monday) ?? week.iso_week })}</span>
          </p>
          <svg key={week.iso_week} className="week__chart" viewBox={`0 0 ${W} ${H}`}
            role="group" aria-label={t('home.events_by_week')}>
            <line className="week__axis" x1="0" x2={W} y1={BASE} y2={BASE} />
            {week.days.map((d, i) => {
              const n = d.events ?? 0
              const h = n > 0 ? Math.max(MIN_BAR, Math.round(((BASE - TOP) * n) / max)) : 0
              const x = i * SLOT + (SLOT - BAR) / 2
              const label = formatWeekday(d.date) ?? d.weekday
              return (
                <g key={d.date} role="img"
                  aria-label={tCount('home.week_bar_label', n, { day: label, n: formatNumber(n) })}>
                  <rect className="week__track" x={x} y={TOP} width={BAR} height={BASE - TOP} rx="6" />
                  {h > 0 && <rect className="week__bar" x={x} y={BASE - h} width={BAR} height={h} rx="6" />}
                  <text className="week__count" x={x + BAR / 2} y={BASE - h - 6} textAnchor="middle">
                    {formatNumber(n)}
                  </text>
                  <text className="week__day" x={x + BAR / 2} y={BASE + 20} textAnchor="middle">
                    {d.weekday}
                  </text>
                </g>
              )
            })}
          </svg>
        </>
      ) : (
        <p className="empty">{t('home.empty_events')}</p>
      )}
    </section>
  )
}

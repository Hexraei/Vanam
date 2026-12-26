import type { ComparisonResult } from '../api/types'
import { t } from '../i18n'
import { pct, shareOf } from './data'

const W = 360

/**
 * The share of matching events on a full 0 to 100% scale (the design's scale starts at 90%, which
 * makes small differences look large). The thin line is the 95% interval, the tick the other model.
 */
export function MatchBar({ name, result, baseline, candidate = false }:
  { name: string; result: ComparisonResult; baseline: ComparisonResult; candidate?: boolean }) {
  const [low, high] = result.ci95
  return (
    <div className="mc-bar">
      <svg viewBox={`0 0 ${W} 24`} width={W} height="24" role="img"
        className={candidate ? 'mc-bar__svg mc-bar__svg--candidate' : 'mc-bar__svg'}
        aria-label={t('model_checks.bar_label',
          { name, matched: result.matched, n: result.events, low: pct(low), high: pct(high) })}>
        <rect className="mc-bar__scale" x="0" y="7" width={W} height="10" rx="5" />
        <rect className="mc-bar__fill" x="0" y="7" width={shareOf(result) * W} height="10" rx="5" />
        <path className="mc-bar__interval" d={`M${low * W} 20v4M${low * W} 22H${high * W}M${high * W} 20v4`} />
        <rect className="mc-bar__tick" x={Math.min(shareOf(baseline) * W, W - 2)} y="0" width="2" height="24" rx="1" />
      </svg>
      <div className="mc-bar__ends" aria-hidden="true"><span>{pct(0)}</span><span>{pct(1)}</span></div>
    </div>
  )
}

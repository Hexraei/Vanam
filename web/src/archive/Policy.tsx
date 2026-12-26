import { Link } from 'react-router-dom'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { exactPercent, usePolicy } from './data'
import { Header, LoadError, Loading, Row } from './parts'

/** Read only: there is no control here, and the server has no route that turns auto-archive on. */
export function Policy() {
  const q = usePolicy()
  const p = q.data
  return (
    <div className="archive">
      <Header title={t('archive.policy_title')} sub={t('archive.policy_sub')} />
      {p ? (
        <>
          <ul className="archive-card">
            <Row name={t('archive.policy_state')} hint={t('archive.policy_state_hint')} value={t('archive.off')} />
            <Row name={t('archive.policy_limit')} hint={t('archive.policy_limit_hint')}
              value={p.miss_rate_limit === null ? t('archive.policy_unset') : `${exactPercent(p.miss_rate_limit)}%`} />
            <Row name={t('archive.policy_size')} hint={t('archive.policy_size_hint')}
              value={p.audit_sample_photos === null ? t('archive.policy_unset')
                : t('archive.policy_size_value', { n: formatNumber(p.audit_sample_photos) })} />
            <Row name={t('archive.policy_calibration')} hint={t('archive.policy_calibration_hint')}
              value={t('archive.policy_later')} />
            <Row name={t('archive.policy_approval')} hint={t('archive.policy_approval_hint')}
              value={t('archive.policy_later')} />
          </ul>
          <ul className="archive-rows">
            <Row name={t('archive.policy_audit')} hint={t('archive.policy_audit_hint')} value={t('archive.policy_audit_value')} />
            <Row name={t('archive.policy_files')} hint={t('archive.policy_files_hint')} value={t('archive.policy_files_value')} />
          </ul>
        </>
      ) : q.isError ? <LoadError onRetry={() => void q.refetch()} /> : <Loading />}
      <div className="archive-actions">
        <Link className="btn btn-primary archive-main" to="/archive">{t('archive.policy_return')}</Link>
      </div>
    </div>
  )
}

import { Link } from 'react-router-dom'
import { chevronRightActive } from '../assets/manifest'
import { t } from '../i18n'

export function BackLink({ to }: { to: string }) {
  return (
    <Link className="review-back" to={to}>
      <img src={chevronRightActive} alt="" aria-hidden="true" />
      {t('review.back')}
    </Link>
  )
}

import { Link, NavLink } from 'react-router-dom'
import { useSession } from '../auth/SessionProvider'
import * as assets from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'

/** `activeIcon`: for icons with white details, which the CSS whitening filter would erase. */
interface Item { to: string; label: CopyKey; icon: string; activeIcon?: string; end?: boolean }

const OVERVIEW: Item[] = [
  { to: '/', label: 'nav.home', icon: assets.pawPrintOnLight, end: true },
  { to: '/history', label: 'nav.detection_history', icon: assets.history },
  { to: '/cameras', label: 'nav.camera_traps', icon: assets.trail },
]
const REVIEW: Item[] = [
  { to: '/import', label: 'nav.import_sd', icon: assets.sdCard, activeIcon: assets.sdCardActive },
  { to: '/visits', label: 'nav.visits', icon: assets.burstPhotographs, activeIcon: assets.burstPhotographsActive },
  { to: '/review', label: 'nav.ranger_review', icon: assets.wildlifePaw },
  { to: '/archive', label: 'nav.archive', icon: assets.archiveBox, activeIcon: assets.archiveBoxActive },
  { to: '/reports', label: 'nav.reports', icon: assets.reportBarChart, activeIcon: assets.reportBarChartActive },
  { to: '/model-checks', label: 'nav.model_checks', icon: assets.branchingModelTree },
  { to: '/field-guide', label: 'nav.field_guide', icon: assets.river },
]
const INVITE: Item = { to: '/invite', label: 'nav.invite_teammate', icon: assets.invite }

function NavItem({ item, collapsed }: { item: Item; collapsed: boolean }) {
  const label = t(item.label)
  return (
    <li>
      <NavLink
        to={item.to}
        end={item.end}
        className="nav-item"
        title={collapsed ? label : undefined}
      >
        {({ isActive }) => {
          const own = isActive ? item.activeIcon : undefined
          return (
            <>
              <span className="nav-item__pill" aria-hidden="true" />
              <img
                className={own ? 'nav-item__icon nav-item__icon--as-is' : 'nav-item__icon'}
                src={own ?? item.icon}
                alt=""
                aria-hidden="true"
              />
              <span className="nav-item__label">{label}</span>
            </>
          )
        }}
      </NavLink>
    </li>
  )
}

function Group({ id, title, items, collapsed }:
  { id: string; title: CopyKey; items: Item[]; collapsed: boolean }) {
  return (
    <section className="nav-group" aria-labelledby={id}>
      <h2 id={id} className="nav-group__title">{t(title)}</h2>
      <ul className="nav-list">
        {items.map((i) => <NavItem key={i.to} item={i} collapsed={collapsed} />)}
      </ul>
    </section>
  )
}

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle(): void }) {
  const { user, projectName, pending } = useSession()
  return (
    <nav
      id="main-nav"
      className={collapsed ? 'sidebar sidebar--collapsed' : 'sidebar'}
      aria-label={t('nav.main_label')}
    >
      <div className="sidebar__brand">
        <img className="sidebar__logo" src={assets.logo} alt="" aria-hidden="true" />
        <span className="sidebar__wordmark">{t('app.name')}</span>
        <button
          type="button"
          className="sidebar__toggle"
          aria-label={collapsed ? t('nav.expand') : t('nav.collapse')}
          aria-expanded={!collapsed}
          aria-controls="main-nav"
          onClick={onToggle}
        >
          <img src={assets.panel} alt="" aria-hidden="true" />
        </button>
      </div>

      <Link to="/review" className="review-queue" title={collapsed ? t('nav.review_queue') : undefined}>
        <img className="nav-item__icon" src={assets.notificationBell} alt="" aria-hidden="true" />
        <span className="nav-item__label">{t('nav.review_queue')}</span>{' '}
        {pending > 0 && (
          <span className="review-queue__count">
            <span aria-hidden="true">{formatNumber(pending)}</span>
            <span className="sr-only">{tCount('nav.review_waiting', pending, { n: formatNumber(pending) })}</span>
          </span>
        )}
      </Link>

      <Group id="nav-overview" title="nav.group_overview" items={OVERVIEW} collapsed={collapsed} />

      {projectName !== null && (
        <p className="project" title={projectName}>
          <img className="nav-item__icon" src={assets.mountainPeak} alt="" aria-hidden="true" />
          <span className="nav-item__label">{projectName}</span>
        </p>
      )}

      <Group id="nav-review" title="nav.group_review" items={REVIEW} collapsed={collapsed} />

      {user.role === 'admin' && (
        <ul className="nav-list nav-list--end">
          <NavItem item={INVITE} collapsed={collapsed} />
        </ul>
      )}
    </nav>
  )
}

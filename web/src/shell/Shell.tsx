import { Outlet } from 'react-router-dom'
import { DemoBanner } from '../hostdemo/DemoBanner'
import { t } from '../i18n'
import { MockBanner } from './MockBanner'
import { Sidebar } from './Sidebar'
import { Toolbar } from './Toolbar'
import { useSidebarCollapsed } from './useSidebarCollapsed'
import './shell.css'

/** Layout route for every signed-in page: skip link, banner, sidebar, toolbar, main. */
export function Shell() {
  const [collapsed, toggle] = useSidebarCollapsed()
  return (
    <div className="shell">
      <a className="skip-link" href="#main">{t('shell.skip_to_content')}</a>
      <DemoBanner />
      <MockBanner />
      <div className={collapsed ? 'shell__frame shell__frame--collapsed' : 'shell__frame'}>
        <Sidebar collapsed={collapsed} onToggle={toggle} />
        <div className="shell__workspace">
          <Toolbar />
          <main id="main" className="shell__main" tabIndex={-1}>
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  )
}

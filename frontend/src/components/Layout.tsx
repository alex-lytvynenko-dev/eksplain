import type { ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'

import { useChecks, useCluster, useHealth } from '../api/queries'
import { useTheme } from '../lib/theme'
import { useProblems } from '../lib/useProblems'
import { Logo } from './Brand'
import { TopBar } from './TopBar'

function NavItem({ to, icon, label, count }: { to: string; icon: string; label: string; count?: ReactNode }) {
  return (
    <NavLink to={to} end={to === '/'}>
      <Icon d={icon} />
      {label}
      {count !== undefined && <span className="count">{count}</span>}
    </NavLink>
  )
}

function Icon({ d }: { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  )
}

const TITLES: Record<string, string> = {
  '': 'Overview',
  findings: 'Problems',
  checks: 'Checks',
  history: 'History',
}

export function Layout() {
  const title = TITLES[useLocation().pathname.split('/')[1]] ?? 'Page not found'
  const [theme, toggleTheme] = useTheme()
  const readable = useCluster().data?.cluster_readable === true
  const { problems, loading, failed } = useProblems()
  const checks = useChecks().data
  const version = useHealth().data?.version

  return (
    <div className="app">
      <title>{`${title} · Eksplain`}</title>
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="side">
        <Logo />
        <nav aria-label="Main">
          <NavItem to="/" label="Overview" icon="M4 11L12 4L20 11V20H14V14H10V20H4Z" />
          <NavItem
            to="/findings"
            label="Problems"
            icon="M12 4L21 20H3ZM12 10V14M12 17V17.5"
            count={readable && !loading && !failed ? problems.length : undefined}
          />
          <NavItem
            to="/checks"
            label="Checks"
            icon="M4 6L6 8L9 4M4 16L6 18L9 14M13 6H20M13 16H20"
            count={checks?.length}
          />
          <NavItem to="/history" label="History" icon="M4 19V5M4 19H20M7 14L11 10L14 13L19 7" />
        </nav>
        <div className="side-foot">
          <button type="button" onClick={toggleTheme}>
            <Icon d="M12 4A8 8 0 1 0 20 12A6 6 0 0 1 12 4Z" />
            {theme === 'dark' ? 'Light theme' : 'Dark theme'}
          </button>
          <p>Read-only. Eksplain never changes your cluster.</p>
          {version && <p>Version {version}</p>}
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        <TopBar />
        <Outlet />
      </main>
    </div>
  )
}

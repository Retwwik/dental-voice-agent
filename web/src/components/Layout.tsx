import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, Outlet } from 'react-router'
import { useClinic } from '../api/queries'
import { IdleGuard } from './IdleGuard'

const PAGES = [
  { to: '/today', text: 'nav.today', icon: 'M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z' },
  { to: '/schedule', text: 'nav.schedule', icon: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4' },
  { to: '/bookings', text: 'nav.bookings', icon: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01' },
  {
    to: '/settings',
    text: 'nav.settings',
    icon: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM9 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  },
] as const

export function Layout() {
  const { t } = useTranslation()
  const clinic = useClinic()
  const online = useOnline()
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[14rem_1fr]">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-white px-4 py-3 font-semibold focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        {t('app.skip')}
      </a>
      <header className="bg-petrol px-4 pt-[calc(0.75rem+env(safe-area-inset-top))] pb-3 text-white lg:row-span-2 lg:px-3 lg:py-6">
        <p className="truncate font-semibold lg:px-3">{clinic.data?.name ?? t('app.name')}</p>
        <nav
          aria-label={t('nav.label')}
          className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] text-muted lg:static lg:mt-6 lg:grid-cols-1 lg:gap-1 lg:border-0 lg:bg-transparent lg:text-white/80"
        >
          {PAGES.map((page) => (
            <NavLink
              key={page.to}
              to={page.to}
              className="grid min-h-16 content-center justify-items-center gap-1 text-xs font-semibold aria-[current=page]:text-accent lg:flex lg:min-h-11 lg:items-center lg:justify-start lg:gap-3 lg:rounded-lg lg:px-3 lg:text-sm lg:outline-white lg:hover:bg-white/10 lg:aria-[current=page]:bg-white/15 lg:aria-[current=page]:text-white"
            >
              <svg
                aria-hidden
                viewBox="0 0 24 24"
                className="size-6 fill-none stroke-current stroke-2 lg:size-5"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d={page.icon} />
              </svg>
              {t(page.text)}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto w-full max-w-6xl px-4 pt-5 pb-28 lg:px-8 lg:pb-10">
        {!online && (
          <p role="status" className="mb-4 rounded-lg bg-hold-soft px-4 py-3 text-sm font-medium text-hold">
            {t('app.offline')}
          </p>
        )}
        <Outlet />
      </main>
      <IdleGuard />
    </div>
  )
}

function useOnline(): boolean {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])
  return online
}

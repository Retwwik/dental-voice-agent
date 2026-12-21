import { useQueryClient } from '@tanstack/react-query'
import { Component, useEffect, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { onUserChange, reconnect, start } from './auth/session'
import { useSession } from './auth/useSession'
import { Layout } from './components/Layout'
import { ToastProvider } from './components/toast'
import { Button, buttonClass, Loading, PageTitle } from './components/ui'
import { Bookings } from './pages/Bookings'
import { Calendar } from './pages/Calendar'
import { Login } from './pages/Login'
import { Rules } from './pages/Rules'
import { Schedule } from './pages/Schedule'
import { Account } from './pages/settings/Account'
import { ApiKeys } from './pages/settings/ApiKeys'
import { ClinicSettings } from './pages/settings/ClinicSettings'
import { Doctors } from './pages/settings/Doctors'
import { OwnerOnly, Settings } from './pages/settings/Settings'
import { Users } from './pages/settings/Users'
import { Today } from './pages/Today'

export function App() {
  const queries = useQueryClient()
  useEffect(() => {
    // Nothing one user has seen may be left for the next.
    const unsubscribe = onUserChange(() => queries.clear())
    const online = () => void reconnect()
    window.addEventListener('online', online)
    void start()
    return () => {
      unsubscribe()
      window.removeEventListener('online', online)
    }
  }, [queries])

  return (
    <ErrorBoundary>
      <ToastProvider>
        <Routes>
          <Route path="/login" element={<LoginRoute />} />
          <Route element={<RequireSession />}>
            <Route element={<Layout />}>
              <Route index element={<Navigate to="/today" replace />} />
              <Route path="today" element={<Today />} />
              <Route path="schedule" element={<Schedule />}>
                <Route index element={<Calendar />} />
                <Route path="hours" element={<Rules />} />
              </Route>
              <Route path="bookings" element={<Bookings />} />
              <Route path="settings" element={<Settings />}>
                <Route index element={<ClinicSettings />} />
                <Route path="doctors" element={<Doctors />} />
                <Route element={<OwnerOnly />}>
                  <Route path="users" element={<Users />} />
                  <Route path="api-keys" element={<ApiKeys />} />
                </Route>
                <Route path="account" element={<Account />} />
              </Route>
              <Route path="*" element={<NotFound />} />
            </Route>
          </Route>
        </Routes>
      </ToastProvider>
    </ErrorBoundary>
  )
}

type From = { from?: string | undefined } | null

function RequireSession() {
  const session = useSession()
  const location = useLocation()
  if (session.status === 'signed-in') return <Outlet />
  if (session.status === 'signed-out') {
    // Someone who chose to log out starts from Today next time.
    const from = session.reason === 'user' ? undefined : location.pathname + location.search
    return <Navigate to="/login" replace state={{ from } satisfies From} />
  }
  return <Waiting unreachable={session.status === 'unreachable'} />
}

function LoginRoute() {
  const session = useSession()
  const from = (useLocation().state as From)?.from
  if (session.status === 'signed-in') return <Navigate to={from ?? '/today'} replace />
  if (session.status === 'signed-out') return <Login />
  return <Waiting unreachable={session.status === 'unreachable'} />
}

function Waiting({ unreachable }: { unreachable: boolean }) {
  const { t } = useTranslation()
  return (
    <main className="mx-auto grid min-h-dvh max-w-sm content-center px-5">
      {unreachable ? (
        <>
          <PageTitle>{t('login.unreachableTitle')}</PageTitle>
          <p role="alert" className="mb-5 text-muted">
            {t('login.unreachable')}
          </p>
          <Button look="primary" onClick={() => void start()}>
            {t('common.retry')}
          </Button>
        </>
      ) : (
        <Loading />
      )}
    </main>
  )
}

function NotFound() {
  const { t } = useTranslation()
  return (
    <>
      <PageTitle>{t('common.notFound')}</PageTitle>
      <Link to="/today" className={buttonClass('primary')}>
        {t('common.goToday')}
      </Link>
    </>
  )
}

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  override render() {
    return this.state.failed ? <Crashed /> : this.props.children
  }
}

function Crashed() {
  const { t } = useTranslation()
  return (
    <main role="alert" className="mx-auto grid min-h-dvh max-w-sm content-center gap-4 px-5">
      <h1 className="text-2xl font-bold">{t('errors.title')}</h1>
      <p className="text-muted">{t('errors.crash')}</p>
      <Button look="primary" onClick={() => window.location.reload()}>
        {t('app.reload')}
      </Button>
    </main>
  )
}

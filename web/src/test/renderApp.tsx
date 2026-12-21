import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { createQueryClient } from '../api/queries'
import { App } from '../App'
import { recordActivity } from '../auth/activity'
import type { Role } from '../auth/session'
import { FakeChannel } from './browser'
import { CLINIC, clinic, fakeApi, token, type Routes } from './fakeApi'

/** The whole app at an address, already logged in unless the role is null. */
export function renderApp(path: string, routes: Routes = {}, role: Role | null = 'owner') {
  // The session outlives a test. This is what another tab sends when its session ends.
  new FakeChannel().postMessage({ type: 'signed-out', reason: 'expired' })
  if (role) recordActivity()
  const signedIn = { body: { access_token: token(role ?? 'owner') } }
  const api = fakeApi({
    'POST /auth/refresh': role ? signedIn : { status: 401 },
    'POST /auth/login': signedIn,
    'POST /auth/logout': { status: 204 },
    [`GET ${CLINIC}`]: { body: clinic },
    ...routes,
  })
  const user = userEvent.setup()
  const queries = createQueryClient()
  queries.setDefaultOptions({ queries: { retry: false, networkMode: 'always' } })
  const view = render(
    <QueryClientProvider client={queries}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { api, user, queries, ...view }
}

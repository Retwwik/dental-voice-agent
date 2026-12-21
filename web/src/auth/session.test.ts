import { beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeChannel } from '../test/browser'
import { CLINIC, clinic, fakeApi, token, type Handler, type Routes } from '../test/fakeApi'

beforeEach(() => FakeChannel.all.clear())

/** A tab of its own: separate memory, but the same storage, locks and channel. */
async function openTab() {
  vi.resetModules()
  const session = await import('./session')
  const { recordActivity } = await import('./activity')
  const { api, read } = await import('../api/client')
  const getClinic = () =>
    read(api.GET('/clinics/{clinic_id}', { params: { path: { clinic_id: clinic.id } } }))
  return { ...session, recordActivity, getClinic, status: () => session.getSession().status }
}

/** A server that, like the real one, ends the session if a refresh token is used twice. */
function strictServer(extra: Routes = {}) {
  const server = { cookie: 1, valid: '', uses: 0, revoked: false, overlap: false }
  let busy = false
  const issue = () => {
    server.uses += 1
    server.valid = token('owner', 'user-1', server.uses)
    return { body: { access_token: server.valid } }
  }
  const refresh: Handler = async () => {
    const sent = server.cookie // the browser attaches the cookie as the request leaves
    if (busy) server.overlap = true
    busy = true
    await new Promise((resolve) => setTimeout(resolve, 5))
    busy = false
    if (server.revoked || sent !== server.cookie) {
      server.revoked = true
      return { status: 401 }
    }
    server.cookie += 1
    return issue()
  }
  const api = fakeApi({
    'POST /auth/refresh': refresh,
    'POST /auth/login': issue,
    'POST /auth/logout': { status: 204 },
    [`GET ${CLINIC}`]: (call) =>
      call.token === server.valid ? { body: clinic } : { status: 401, body: { detail: 'expired' } },
    ...extra,
  })
  return { server, api }
}

describe('refreshing', () => {
  it('happens once for several requests that find the token expired', async () => {
    const { server, api } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    server.valid = 'none' // as if 15 minutes had passed
    const results = await Promise.all([tab.getClinic(), tab.getClinic(), tab.getClinic()])
    expect(results.map((result) => result.name)).toEqual(Array(3).fill('Smile Dental'))
    expect(api.to('POST /auth/refresh')).toHaveLength(1)
  })

  it('is not repeated for a request that comes back late with the old token', async () => {
    const { server, api } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    let release: () => void = () => undefined
    const slow = new Promise<void>((resolve) => (release = resolve))
    const { fetch } = globalThis
    let first = true
    vi.stubGlobal('fetch', async (...args: Parameters<typeof fetch>) => {
      const isFirst = first
      first = false
      const response = await fetch(...args)
      if (isFirst) await slow
      return response
    })
    server.valid = 'none'
    const late = tab.getClinic()
    await tab.getClinic()
    release()
    await late
    expect(api.to('POST /auth/refresh')).toHaveLength(1)
  })

  it('never overlaps between tabs', async () => {
    const { server, api } = strictServer()
    const first = await openTab()
    await first.signIn('a@x.example', 'password')
    const others = [await openTab(), await openTab()]
    await Promise.all([first.refresh(), ...others.map((tab) => tab.start())])
    expect(server).toMatchObject({ overlap: false, revoked: false })
    expect(api.to('POST /auth/refresh')).toHaveLength(3)
    expect(others.map((tab) => tab.status())).toEqual(['signed-in', 'signed-in'])
  })

  it('asks the browser to finish even if the page closes', async () => {
    const { api } = strictServer()
    const tab = await openTab()
    tab.recordActivity()
    await tab.start()
    expect(api.to('POST /auth/refresh')[0]?.request.keepalive).toBe(true)
  })

  it('signs out when the server refuses', async () => {
    const { server } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    server.valid = 'none'
    server.revoked = true
    await expect(tab.getClinic()).rejects.toMatchObject({ status: 401 })
    expect(tab.getSession()).toEqual({ status: 'signed-out', reason: 'expired' })
    expect(tab.getAccessToken()).toBeNull()
  })

  it.each([['offline' as const], [{ status: 502 }]])(
    'keeps the session when the server cannot answer (%j)',
    async (reply) => {
      const { server } = strictServer({ 'POST /auth/refresh': reply })
      const tab = await openTab()
      await tab.signIn('a@x.example', 'password')
      server.valid = 'none'
      await expect(tab.getClinic()).rejects.toThrow()
      expect(tab.status()).toBe('signed-in')

      const fresh = await openTab()
      await fresh.start()
      expect(fresh.status()).toBe('unreachable')
    },
  )

  it('cannot undo a logout that happens meanwhile', async () => {
    strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    const refreshing = tab.refresh()
    await new Promise((resolve) => setTimeout(resolve, 1))
    await tab.signOut('user')
    await refreshing
    expect(tab.status()).toBe('signed-out')
    expect(tab.getAccessToken()).toBeNull()
  })
})

describe('storage', () => {
  it('never holds a token', async () => {
    const { server } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    const stored = JSON.stringify({ ...localStorage, ...sessionStorage }) + document.cookie
    expect(stored).not.toContain(server.valid)
    expect(Object.keys(localStorage)).toEqual(['last-activity'])
  })
})

describe('logging in and out', () => {
  it('asks for the refresh token in the cookie', async () => {
    const { api } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    expect(api.to('POST /auth/login')[0]?.body).toEqual({
      email: 'a@x.example',
      password: 'password',
      refresh_token_in: 'cookie',
    })
    expect(tab.getSession()).toMatchObject({ user: { role: 'owner', clinicId: clinic.id } })
  })

  it('reaches every tab', async () => {
    strictServer()
    const [first, second] = [await openTab(), await openTab()]
    await first.signIn('a@x.example', 'password')
    await vi.waitFor(() => expect(second.status()).toBe('signed-in'))
    await second.signOut('user')
    expect(first.getSession()).toEqual({ status: 'signed-out', reason: 'user' })
    expect(first.getAccessToken()).toBeNull()
  })

  it('stays logged out after an offline logout, and tells the server later', async () => {
    const routes: Routes = { 'POST /auth/logout': 'offline' }
    const { api } = strictServer({ 'POST /auth/logout': () => routes['POST /auth/logout'] as never })
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    await tab.signOut('user')
    expect(tab.status()).toBe('signed-out')

    // Reopening the app must not use the cookie that is still there.
    const reopened = await openTab()
    await reopened.start()
    expect(reopened.status()).toBe('signed-out')
    expect(api.to('POST /auth/refresh')).toHaveLength(0)

    routes['POST /auth/logout'] = { status: 204 }
    await reopened.reconnect()
    expect(localStorage.getItem('logout-pending')).toBeNull()
  })

  it('ends a session that was left idle while the app was closed', async () => {
    const { api } = strictServer()
    const tab = await openTab()
    await tab.signIn('a@x.example', 'password')
    localStorage.setItem('last-activity', String(Date.now() - 31 * 60_000))
    const reopened = await openTab()
    await reopened.start()
    expect(reopened.getSession()).toEqual({ status: 'signed-out', reason: 'idle' })
    expect(api.to('POST /auth/refresh')).toHaveLength(0)
    expect(api.to('POST /auth/logout')).toHaveLength(1)
  })

  it('shows no reason on the first visit', async () => {
    strictServer({ 'POST /auth/logout': { status: 401 } })
    const tab = await openTab()
    await tab.start()
    expect(tab.getSession()).toEqual({ status: 'signed-out', reason: null })
    expect(localStorage).toHaveLength(0)
  })
})

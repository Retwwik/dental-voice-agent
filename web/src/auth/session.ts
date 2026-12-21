/**
 * The login of this browser.
 *
 * The access token is only ever in this module's memory. The refresh token is in a cookie that
 * scripts cannot read. The API ends the session if a refresh token is used twice, so refreshes are
 * strictly one at a time: `refreshing` within a tab, and a Web Lock between tabs. Each tab that gets
 * the lock sends the cookie as it is then, which is always the newest.
 */
import { NetworkError, toApiError } from '../api/errors'
import { API_URL } from '../config'
import { isIdle, recordActivity } from './activity'

export type Role = 'owner' | 'staff'
export type SignOutReason = 'user' | 'expired' | 'idle'

export interface User {
  id: string
  clinicId: string
  role: Role
}

export type Session =
  | { status: 'starting' }
  /** The API cannot be reached. The login may still be good. */
  | { status: 'unreachable' }
  | { status: 'signed-out'; reason: SignOutReason | null }
  | { status: 'signed-in'; user: User }

const LOCK = 'session'
/** Set while the API has not yet confirmed a logout, such as when offline. Holds no secret. */
const LOGOUT_PENDING = 'logout-pending'

let session: Session = { status: 'starting' }
let accessToken: string | null = null
let refreshing: Promise<void> | null = null
/** Changes at each sign-in and sign-out, so that a slow refresh cannot undo one. */
let epoch = 0

const listeners = new Set<() => void>()
const cleaners = new Set<() => void>()
const channel = new BroadcastChannel('session')

channel.onmessage = ({ data }: MessageEvent<{ type: string; reason?: SignOutReason }>) => {
  if (data.type === 'signed-out') forget(data.reason ?? 'user')
  if (data.type === 'signed-in' && session.status !== 'signed-in') void start()
}

export function getSession(): Session {
  return session
}

export function getAccessToken(): string | null {
  return accessToken
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/**
 * Called when the user changes or leaves, before anything on the screen reacts. Doing it later would
 * also drop what the next screen has just started to fetch.
 */
export function onUserChange(cleaner: () => void): () => void {
  cleaners.add(cleaner)
  return () => cleaners.delete(cleaner)
}

function set(next: Session): void {
  if (next.status === 'signed-in' || next.status === 'signed-out') {
    for (const cleaner of cleaners) cleaner()
  }
  session = next
  for (const listener of listeners) listener()
}

function forget(reason: SignOutReason | null): void {
  epoch += 1
  accessToken = null
  set({ status: 'signed-out', reason })
}

/** For display only. The API decides what the user may do, whatever this says. */
function readUser(token: string): User {
  const payload = (token.split('.')[1] ?? '').replace(/-/g, '+').replace(/_/g, '/')
  const claims = JSON.parse(atob(payload)) as { sub: string; clinic_id: string; role: Role }
  return { id: claims.sub, clinicId: claims.clinic_id, role: claims.role }
}

function accept(token: string): void {
  const user = readUser(token)
  accessToken = token
  const same =
    session.status === 'signed-in' &&
    session.user.id === user.id &&
    session.user.role === user.role &&
    session.user.clinicId === user.clinicId
  if (!same) set({ status: 'signed-in', user })
}

/** `keepalive` lets the browser finish, and store the new cookie, even if the page is closed. */
async function post(path: string, options: RequestInit = {}): Promise<Response> {
  try {
    return await fetch(`${API_URL}${path}`, {
      method: 'POST',
      credentials: 'include',
      cache: 'no-store',
      keepalive: true,
      ...options,
    })
  } catch {
    throw new NetworkError()
  }
}

async function oneTabAtATime(work: () => Promise<void>): Promise<void> {
  // Locks need HTTPS or localhost, and so does the cookie.
  await navigator.locks.request(LOCK, work)
}

/**
 * Get a new access token. Everyone who asks meanwhile shares the same attempt.
 *
 * Signs out if the API refuses. Throws, and keeps the session, if the API cannot answer.
 */
export function refresh(): Promise<void> {
  refreshing ??= oneTabAtATime(async () => {
    const before = epoch
    if (localStorage.getItem(LOGOUT_PENDING)) {
      forget('expired')
      return
    }
    const response = await post('/auth/refresh')
    if (response.ok) {
      const { access_token } = (await response.json()) as { access_token: string }
      if (epoch === before) accept(access_token)
    } else if (response.status === 401 || response.status === 403) {
      if (epoch === before) forget(session.status === 'signed-in' ? 'expired' : null)
    } else {
      throw await toApiError(response)
    }
  }).finally(() => {
    refreshing = null
  })
  return refreshing
}

/** Resume the login from last time, if there is one. */
export async function start(): Promise<void> {
  if (localStorage.getItem(LOGOUT_PENDING)) {
    forget(null)
    await endOnServer()
    return
  }
  if (isIdle()) {
    // Also the first visit ever, when there is nothing to end.
    const returning = localStorage.getItem('last-activity') !== null
    await signOut('idle', returning ? 'idle' : null)
    return
  }
  try {
    await refresh()
  } catch {
    if (session.status !== 'signed-in') set({ status: 'unreachable' })
  }
}

export async function signIn(email: string, password: string): Promise<void> {
  // Not while another tab is refreshing, whose response would replace the new cookie.
  await oneTabAtATime(async () => {
    const response = await post('/auth/login', {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, refresh_token_in: 'cookie' }),
    })
    if (!response.ok) throw await toApiError(response)
    const { access_token } = (await response.json()) as { access_token: string }
    epoch += 1
    localStorage.removeItem(LOGOUT_PENDING)
    recordActivity()
    accept(access_token)
  })
  channel.postMessage({ type: 'signed-in' })
}

/** Sign out of every tab at once, then end the session in the API, now or when it is reachable. */
export async function signOut(
  reason: SignOutReason,
  shown: SignOutReason | null = reason,
): Promise<void> {
  localStorage.setItem(LOGOUT_PENDING, '1')
  localStorage.removeItem('last-activity')
  forget(shown)
  channel.postMessage({ type: 'signed-out', reason })
  await endOnServer()
}

/** After the API has ended all sessions of this user. */
export function signedOutEverywhere(): void {
  localStorage.removeItem('last-activity')
  forget('user')
  channel.postMessage({ type: 'signed-out', reason: 'user' })
}

async function endOnServer(): Promise<void> {
  try {
    await oneTabAtATime(async () => {
      // Someone may have signed in while this waited for the lock.
      if (!localStorage.getItem(LOGOUT_PENDING)) return
      const response = await post('/auth/logout')
      // 401: there was no cookie, so there is nothing to end.
      if (response.ok || response.status === 401) localStorage.removeItem(LOGOUT_PENDING)
    })
  } catch {
    // Still pending. The next start, or coming back online, tries again.
  }
}

/** Called when the browser comes back online. */
export async function reconnect(): Promise<void> {
  if (localStorage.getItem(LOGOUT_PENDING)) await endOnServer()
  else if (session.status === 'unreachable') await start()
}

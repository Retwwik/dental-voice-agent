import { useSyncExternalStore } from 'react'
import { getSession, subscribe, type Session, type User } from './session'

export function useSession(): Session {
  return useSyncExternalStore(subscribe, getSession)
}

/** Only inside <RequireSession>. */
export function useUser(): User {
  const session = useSession()
  // While signing out, a page may render once more before it is removed.
  return session.status === 'signed-in' ? session.user : NOBODY
}

const NOBODY: User = { id: '', clinicId: '', role: 'staff' }

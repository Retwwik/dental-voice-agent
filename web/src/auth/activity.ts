/**
 * When the user was last active, shared by all tabs. It outlives the tabs, so that closing the app
 * and coming back after the limit counts as inactivity too.
 */
import { IDLE_LIMIT_MS } from '../config'

const KEY = 'last-activity'

export function recordActivity(): void {
  localStorage.setItem(KEY, String(Date.now()))
}

export function idleFor(): number {
  // Number(null) is 0, so a missing time counts as long ago.
  return Date.now() - Number(localStorage.getItem(KEY))
}

export function isIdle(): boolean {
  return idleFor() >= IDLE_LIMIT_MS
}

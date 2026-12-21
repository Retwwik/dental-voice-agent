/** Log out after this long without activity, in every tab. */
export const IDLE_LIMIT_MS = 30 * 60_000

/** How long before that to warn. */
export const IDLE_WARNING_MS = 60_000

/** Empty when the app and the API share an origin, which is the recommended setup. */
export const API_URL = import.meta.env.VITE_API_URL ?? ''

/** The API lists at most this many days at once. */
export const MAX_RANGE_DAYS = 31

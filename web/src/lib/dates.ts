/**
 * Dates are 'YYYY-MM-DD' strings in the clinic's timezone, and never Date objects: the device may
 * be in another timezone. Instants are ISO strings from the API.
 */

const DAY_MS = 86_400_000

function utc(date: string): number {
  return Date.parse(`${date}T00:00:00Z`)
}

export function addDays(date: string, days: number): string {
  return new Date(utc(date) + days * DAY_MS).toISOString().slice(0, 10)
}

export function daysBetween(from: string, to: string): number {
  return Math.round((utc(to) - utc(from)) / DAY_MS)
}

/** 0 = Monday, as in the API. */
export function weekdayOf(date: string): number {
  return (new Date(utc(date)).getUTCDay() + 6) % 7
}

export function startOfWeek(date: string): string {
  return addDays(date, -weekdayOf(date))
}

export function isDate(value: string | null): value is string {
  return value !== null && /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(utc(value))
}

function wallClock(instant: number, timezone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).formatToParts(instant)
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`
}

/** The date an instant falls on in the timezone. */
export function dateIn(timezone: string, instant: string | number): string {
  return wallClock(new Date(instant).getTime(), timezone).slice(0, 10)
}

/**
 * The instant of a date and an 'HH:MM' time in the timezone. If the clocks go back over it, the
 * first of the two. Null if the clocks go forward over it, so that it does not exist.
 */
export function toInstant(date: string, time: string, timezone: string): string | null {
  const wanted = `${date}T${time}`
  const asUtc = Date.parse(`${wanted}:00Z`)
  // The offset a day either side covers both sides of any change of the clocks.
  const candidates = [asUtc - DAY_MS, asUtc + DAY_MS]
    .map((near) => asUtc - (Date.parse(`${wallClock(near, timezone)}:00Z`) - near))
    .filter((instant) => wallClock(instant, timezone) === wanted)
  return candidates.length ? new Date(Math.min(...candidates)).toISOString() : null
}

export function formatTime(instant: string, timezone: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, { timeZone: timezone, timeStyle: 'short' }).format(
    new Date(instant),
  )
}

export function formatDateTime(instant: string, timezone: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    timeZone: timezone,
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(instant))
}

export function formatDate(
  date: string,
  locale: string,
  options: Intl.DateTimeFormatOptions = { weekday: 'long', day: 'numeric', month: 'long' },
): string {
  return new Intl.DateTimeFormat(locale, { ...options, timeZone: 'UTC' }).format(utc(date))
}

/** The name of a weekday, where 0 = Monday. */
export function weekdayName(
  weekday: number,
  locale: string,
  length: 'long' | 'short' = 'long',
): string {
  return formatDate(addDays('2024-01-01', weekday), locale, { weekday: length })
}

/** An 'HH:MM' or 'HH:MM:SS' rule time, as people write it. */
export function formatClock(time: string, locale: string): string {
  return formatTime(`2024-01-01T${time.slice(0, 5)}:00Z`, 'UTC', locale)
}

import { describe, expect, it } from 'vitest'
import {
  addDays,
  dateIn,
  daysBetween,
  formatClock,
  formatTime,
  isDate,
  startOfWeek,
  toInstant,
  weekdayName,
  weekdayOf,
} from './dates'

describe('calendar dates', () => {
  it('crosses months, years and clock changes', () => {
    expect(addDays('2028-02-28', 1)).toBe('2028-02-29')
    expect(addDays('2030-12-31', 1)).toBe('2031-01-01')
    expect(addDays('2030-03-31', -1)).toBe('2030-03-30')
    expect(daysBetween('2030-03-01', '2030-04-01')).toBe(31)
  })

  it('counts weekdays from Monday, as the API does', () => {
    expect(weekdayOf('2030-01-14')).toBe(0)
    expect(weekdayOf('2030-01-20')).toBe(6)
    expect(startOfWeek('2030-01-20')).toBe('2030-01-14')
    expect(weekdayName(0, 'en-IN')).toBe('Monday')
  })

  it('recognises dates', () => {
    expect(isDate('2030-01-15')).toBe(true)
    for (const bad of [null, '', 'tomorrow', '2030-13-01', '2030-1-5']) expect(isDate(bad)).toBe(false)
  })
})

describe('the clinic timezone', () => {
  it('decides the date and the time, whatever the device uses', () => {
    const instant = '2030-01-14T20:00:00Z'
    expect(dateIn('Asia/Kolkata', instant)).toBe('2030-01-15')
    expect(dateIn('America/New_York', instant)).toBe('2030-01-14')
    expect(formatTime(instant, 'Asia/Kolkata', 'en-IN')).toMatch(/^1:30\sam$/)
    expect(formatClock('13:05:00', 'en-IN')).toMatch(/^1:05\spm$/)
  })

  it('turns a local time into an instant', () => {
    expect(toInstant('2030-01-15', '12:20', 'Asia/Kolkata')).toBe('2030-01-15T06:50:00.000Z')
    expect(toInstant('2030-01-15', '00:00', 'Asia/Kolkata')).toBe('2030-01-14T18:30:00.000Z')
    expect(toInstant('2030-07-01', '09:00', 'Europe/London')).toBe('2030-07-01T08:00:00.000Z')
    expect(toInstant('2030-01-01', '09:00', 'Pacific/Kiritimati')).toBe('2029-12-31T19:00:00.000Z')
  })

  it('handles the days on which the clocks change', () => {
    // London: 31 March 2030 skips 01:00-02:00, and 27 October 2030 repeats it.
    expect(toInstant('2030-03-31', '01:30', 'Europe/London')).toBeNull()
    expect(toInstant('2030-03-31', '02:30', 'Europe/London')).toBe('2030-03-31T01:30:00.000Z')
    expect(toInstant('2030-03-31', '00:30', 'Europe/London')).toBe('2030-03-31T00:30:00.000Z')
    expect(toInstant('2030-10-27', '01:30', 'Europe/London')).toBe('2030-10-27T00:30:00.000Z')
    expect(toInstant('2030-10-27', '09:00', 'Europe/London')).toBe('2030-10-27T09:00:00.000Z')
  })
})

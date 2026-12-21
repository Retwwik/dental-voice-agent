import { useEffect, useState } from 'react'
import { dateIn } from './dates'

/** The time, updated every half minute and when the app comes back to the front. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const update = () => setNow(Date.now())
    const timer = setInterval(update, 30_000)
    document.addEventListener('visibilitychange', update)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', update)
    }
  }, [])
  return now
}

/** Today's date at the clinic, wherever this device is. */
export function useToday(timezone: string): string {
  return dateIn(timezone, useNow())
}

import { AlertDialog } from 'radix-ui'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { idleFor, recordActivity } from '../auth/activity'
import { signOut } from '../auth/session'
import { IDLE_LIMIT_MS, IDLE_WARNING_MS } from '../config'
import { DialogButtons } from './Dialog'
import { Button } from './ui'

const EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchmove'] as const
const RECORD_EVERY_MS = 5_000

/**
 * Logs out after a while without activity. Every tab watches the same shared time, so activity in
 * one keeps all of them, and they warn and log out together.
 */
export function IdleGuard() {
  const { t } = useTranslation()
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null)
  const check = useRef<() => void>(() => undefined)

  useEffect(() => {
    /** Whether ordinary activity still counts, which it does not once the warning is showing. */
    function look(): boolean {
      const left = IDLE_LIMIT_MS - idleFor()
      if (left <= 0) {
        void signOut('idle')
        return false
      }
      const warn = left <= IDLE_WARNING_MS
      setSecondsLeft(warn ? Math.ceil(left / 1000) : null)
      return !warn
    }
    function onActivity() {
      // Look first: a phone may have slept past the limit, and this is the touch that woke it.
      if (idleFor() >= RECORD_EVERY_MS && look()) recordActivity()
    }
    check.current = look
    look()
    const timer = setInterval(look, 1000)
    document.addEventListener('visibilitychange', look)
    for (const name of EVENTS) window.addEventListener(name, onActivity, { passive: true })
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', look)
      for (const name of EVENTS) window.removeEventListener(name, onActivity)
    }
  }, [])

  function stay() {
    if (idleFor() < IDLE_LIMIT_MS) recordActivity()
    check.current()
  }

  if (secondsLeft === null) return null
  return (
    <AlertDialog.Root open>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-70 bg-petrol/70" />
        <AlertDialog.Content
          onEscapeKeyDown={stay}
          className="fixed top-1/2 left-1/2 z-80 grid w-[calc(100%-2rem)] max-w-sm -translate-1/2 gap-4 rounded-2xl bg-white p-5 shadow-xl"
        >
          <AlertDialog.Title className="text-lg font-bold">{t('idle.title')}</AlertDialog.Title>
          <AlertDialog.Description className="text-muted tabular-nums">
            {t('idle.body', { count: secondsLeft })}
          </AlertDialog.Description>
          <DialogButtons>
            <Button onClick={() => void signOut('user')}>{t('idle.logout')}</Button>
            <AlertDialog.Cancel asChild>
              <Button look="primary" onClick={stay}>
                {t('idle.stay')}
              </Button>
            </AlertDialog.Cancel>
          </DialogButtons>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}

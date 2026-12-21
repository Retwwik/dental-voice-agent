import { useTranslation } from 'react-i18next'
import { useRegisterSW } from 'virtual:pwa-register/react'
import { Button } from './ui'

/** Asks before updating, because reloading would lose a half-filled form. */
export function UpdatePrompt() {
  const { t } = useTranslation()
  const {
    needRefresh: [ready],
    updateServiceWorker,
  } = useRegisterSW()
  if (!ready) return null
  return (
    <div
      role="status"
      className="fixed inset-x-4 top-4 z-30 mx-auto flex max-w-md items-center justify-between gap-3 rounded-xl border border-line bg-white p-3 pl-4 shadow-lg"
    >
      <p className="text-sm font-semibold">{t('app.newVersion')}</p>
      <Button look="primary" onClick={() => void updateServiceWorker(true)}>
        {t('app.reload')}
      </Button>
    </div>
  )
}

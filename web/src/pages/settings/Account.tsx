import { useTranslation } from 'react-i18next'
import { api, read } from '../../api/client'
import { useChange } from '../../api/queries'
import { signedOutEverywhere, signOut } from '../../auth/session'
import { useUser } from '../../auth/useSession'
import { Button, ErrorNotice } from '../../components/ui'
import { IDLE_LIMIT_MS } from '../../config'

export function Account() {
  const { t } = useTranslation()
  const { role } = useUser()
  const everywhere = useChange(async () => {
    await read(api.POST('/auth/logout-all'))
    signedOutEverywhere()
  }, [])
  return (
    <div className="grid justify-items-start gap-6">
      <div>
        <p>{t('account.role', { role: role === 'owner' ? t('account.owner') : t('account.staff') })}</p>
        <p className="text-sm text-muted">
          {t('account.idle', { count: Math.round(IDLE_LIMIT_MS / 60_000) })}
        </p>
      </div>
      <div className="grid justify-items-start gap-2">
        <Button look="primary" onClick={() => void signOut('user')}>
          {t('account.logout')}
        </Button>
        <p className="text-sm text-muted">{t('account.logoutHint')}</p>
      </div>
      <div className="grid justify-items-start gap-2">
        <Button disabled={everywhere.isPending} onClick={() => everywhere.mutate()}>
          {everywhere.isPending ? t('account.loggingOut') : t('account.logoutAll')}
        </Button>
        <p className="text-sm text-muted">{t('account.logoutAllHint')}</p>
        {everywhere.error && <ErrorNotice error={everywhere.error} />}
      </div>
    </div>
  )
}

import { useTranslation } from 'react-i18next'
import { Outlet } from 'react-router'
import { useUser } from '../../auth/useSession'
import { Tabs } from '../../components/Tabs'
import { Empty, PageTitle } from '../../components/ui'

export function Settings() {
  const { t } = useTranslation()
  const owner = useUser().role === 'owner'
  return (
    <>
      <PageTitle>{t('settings.title')}</PageTitle>
      <Tabs
        label={t('settings.sections')}
        links={[
          { to: '/settings', text: t('settings.clinic') },
          { to: '/settings/doctors', text: t('settings.doctors') },
          ...(owner
            ? [
                { to: '/settings/users', text: t('settings.users') },
                { to: '/settings/api-keys', text: t('settings.keys') },
              ]
            : []),
          { to: '/settings/account', text: t('settings.account') },
        ]}
      />
      <div className="max-w-2xl">
        <Outlet />
      </div>
    </>
  )
}

/** Saves staff a pointless request. The API refuses them in any case. */
export function OwnerOnly() {
  const { t } = useTranslation()
  return useUser().role === 'owner' ? <Outlet /> : <Empty>{t('settings.ownerOnly')}</Empty>
}

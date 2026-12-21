import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { useUser } from '../auth/useSession'
import { buttonClass, Empty } from './ui'

/** For a clinic without doctors. Only the owner can add one, so staff are told to ask. */
export function NoDoctors({ hint }: { hint: string }) {
  const { t } = useTranslation()
  if (useUser().role !== 'owner') return <Empty>{t('doctors.askOwner')}</Empty>
  return (
    <Empty
      action={
        <Link to="/settings/doctors" className={buttonClass('primary')}>
          {t('today.addDoctor')}
        </Link>
      }
    >
      {hint}
    </Empty>
  )
}

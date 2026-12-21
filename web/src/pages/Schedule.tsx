import { useTranslation } from 'react-i18next'
import { Link, Outlet, useOutletContext, useSearchParams } from 'react-router'
import { useClinic, type Clinic } from '../api/queries'
import { Tabs } from '../components/Tabs'
import { buttonClass, Empty, Fetched, PageTitle, SelectField } from '../components/ui'

export interface ScheduleContext {
  clinic: Clinic
  doctor: Clinic['doctors'][number]
}

export const useScheduleContext = () => useOutletContext<ScheduleContext>()

/** Chooses the doctor, for the calendar and the weekly hours below it. */
export function Schedule() {
  const { t } = useTranslation()
  const clinic = useClinic()
  const [params, setParams] = useSearchParams()
  const chosen = params.get('doctor')
  const query = chosen ? `?doctor=${encodeURIComponent(chosen)}` : ''
  return (
    <>
      <PageTitle>{t('schedule.title')}</PageTitle>
      <Fetched query={clinic}>
        {(data) => {
          const doctor = data.doctors.find(({ id }) => id === chosen) ?? data.doctors[0]
          if (!doctor) {
            return (
              <Empty
                action={
                  <Link to="/settings/doctors" className={buttonClass('primary')}>
                    {t('today.addDoctor')}
                  </Link>
                }
              >
                {t('schedule.noDoctors')}
              </Empty>
            )
          }
          return (
            <>
              <div className="mb-3 max-w-sm">
                <SelectField
                  label={t('common.doctor')}
                  value={doctor.id}
                  onChange={(event) => {
                    params.set('doctor', event.target.value)
                    setParams(params, { replace: true })
                  }}
                >
                  {data.doctors.map(({ id, name }) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </SelectField>
              </div>
              <Tabs
                label={t('schedule.views')}
                links={[
                  { to: `/schedule${query}`, text: t('schedule.calendar') },
                  { to: `/schedule/hours${query}`, text: t('schedule.rules') },
                ]}
              />
              {/* A new doctor starts with fresh dialogs. */}
              <Outlet key={doctor.id} context={{ clinic: data, doctor } satisfies ScheduleContext} />
            </>
          )
        }}
      </Fetched>
    </>
  )
}

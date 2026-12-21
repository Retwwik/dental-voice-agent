import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { useBookings, useClinic, type Clinic } from '../api/queries'
import { BookingRow } from '../components/BookingRow'
import { buttonClass, Empty, Fetched, PageTitle, Panel } from '../components/ui'
import { LOCALE } from '../i18n'
import { formatDate } from '../lib/dates'
import { useToday } from '../lib/useNow'

export function Today() {
  const { t } = useTranslation()
  const clinic = useClinic()
  return (
    <>
      <PageTitle>{t('today.title')}</PageTitle>
      <Fetched query={clinic}>{(data) => <Doctors clinic={data} />}</Fetched>
    </>
  )
}

function Doctors({ clinic }: { clinic: Clinic }) {
  const { t } = useTranslation()
  const today = useToday(clinic.timezone)
  const bookings = useBookings({ from: today, to: today }, { live: true })
  return (
    <>
      <p className="-mt-3 mb-5 text-muted">{formatDate(today, LOCALE)}</p>
      {clinic.doctors.length === 0 ? (
        <Empty
          action={
            <Link to="/settings/doctors" className={buttonClass('primary')}>
              {t('today.addDoctor')}
            </Link>
          }
        >
          {t('today.noDoctors')}
        </Empty>
      ) : (
        <Fetched query={bookings}>
          {(all) => (
            <div className="grid items-start gap-6 lg:grid-cols-2">
              {clinic.doctors.map((doctor) => {
                const own = all.filter((booking) => booking.doctor_id === doctor.id)
                const confirmed = own.filter((booking) => booking.status === 'confirmed').length
                return (
                  <section key={doctor.id} aria-labelledby={`doctor-${doctor.id}`}>
                    <div className="mb-2 flex items-baseline justify-between gap-3">
                      <h2 id={`doctor-${doctor.id}`} className="font-bold">
                        {doctor.name}
                      </h2>
                      <p className="shrink-0 text-sm text-muted">
                        {confirmed ? t('booking.count', { count: confirmed }) : t('booking.none')}
                      </p>
                    </div>
                    {own.length > 0 && (
                      <Panel>
                        <ul className="divide-y divide-line">
                          {own.map((booking) => (
                            <BookingRow
                              key={booking.booking_id}
                              booking={booking}
                              timezone={clinic.timezone}
                            />
                          ))}
                        </ul>
                      </Panel>
                    )}
                  </section>
                )
              })}
            </div>
          )}
        </Fetched>
      )}
    </>
  )
}

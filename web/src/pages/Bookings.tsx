import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { useBookings, useClinic, type BookingStatus, type Clinic } from '../api/queries'
import { BookingRow } from '../components/BookingRow'
import { Empty, Fetched, PageTitle, Panel, SelectField, TextField } from '../components/ui'
import { MAX_RANGE_DAYS } from '../config'
import { LOCALE } from '../i18n'
import { addDays, dateIn, daysBetween, formatDate, isDate } from '../lib/dates'
import { groupBy } from '../lib/groupBy'
import { useToday } from '../lib/useNow'

export function Bookings() {
  const { t } = useTranslation()
  const clinic = useClinic()
  return (
    <>
      <PageTitle>{t('bookings.title')}</PageTitle>
      <Fetched query={clinic}>{(data) => <BookingList clinic={data} />}</Fetched>
    </>
  )
}

function BookingList({ clinic }: { clinic: Clinic }) {
  const { t } = useTranslation()
  const today = useToday(clinic.timezone)
  // Filters are in the address, so that going back keeps them. They hold no patient details.
  const [params, setParams] = useSearchParams()
  const param = (name: string) => params.get(name)
  const from = isDate(param('from')) ? (param('from') as string) : today
  const to = isDate(param('to')) ? (param('to') as string) : addDays(from, 6)
  const doctorId = clinic.doctors.find((doctor) => doctor.id === param('doctor'))?.id
  const status = (['confirmed', 'cancelled'] as const).find((value) => value === param('status'))

  const days = daysBetween(from, to) + 1
  const problem =
    days < 1
      ? t('bookings.order')
      : days > MAX_RANGE_DAYS
        ? t('bookings.tooLong', { count: MAX_RANGE_DAYS })
        : null
  const bookings = useBookings({ from, to, doctorId, status }, { enabled: !problem })

  function change(changes: { from?: string; to?: string; doctor?: string; status?: string }) {
    const next = { from, to, doctor: doctorId ?? '', status: status ?? '', ...changes }
    setParams(Object.fromEntries(Object.entries(next).filter(([, value]) => value)), {
      replace: true,
    })
  }

  const doctorName = (id: string) => clinic.doctors.find((doctor) => doctor.id === id)?.name
  return (
    <>
      <div role="group" aria-label={t('bookings.filters')} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <TextField
          label={t('common.from')}
          type="date"
          value={from}
          onChange={(event) => event.target.value && change({ from: event.target.value })}
        />
        <TextField
          label={t('common.to')}
          type="date"
          value={to}
          error={problem}
          onChange={(event) => event.target.value && change({ to: event.target.value })}
        />
        <SelectField
          label={t('common.doctor')}
          value={doctorId ?? ''}
          onChange={(event) => change({ doctor: event.target.value })}
        >
          <option value="">{t('common.allDoctors')}</option>
          {clinic.doctors.map((doctor) => (
            <option key={doctor.id} value={doctor.id}>
              {doctor.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t('bookings.status')}
          value={status ?? ''}
          onChange={(event) => change({ status: event.target.value as BookingStatus | '' })}
        >
          <option value="">{t('bookings.anyStatus')}</option>
          <option value="confirmed">{t('booking.status.confirmed')}</option>
          <option value="cancelled">{t('booking.status.cancelled')}</option>
        </SelectField>
      </div>
      {!problem && (
        <Fetched query={bookings}>
          {(found) =>
            found.length === 0 ? (
              <Empty>{t('bookings.empty')}</Empty>
            ) : (
              groupBy(found, (booking) => dateIn(clinic.timezone, booking.start_ts)).map(
                ([date, own]) => (
                  <section key={date} aria-labelledby={`day-${date}`} className="mb-6 max-w-2xl">
                    <h2 id={`day-${date}`} className="mb-2 font-bold">
                      {formatDate(date, LOCALE)}
                    </h2>
                    <Panel>
                      <ul className="divide-y divide-line">
                        {own.map((booking) => (
                          <BookingRow
                            key={booking.booking_id}
                            booking={booking}
                            timezone={clinic.timezone}
                            doctor={doctorName(booking.doctor_id)}
                          />
                        ))}
                      </ul>
                    </Panel>
                  </section>
                ),
              )
            )
          }
        </Fetched>
      )}
    </>
  )
}

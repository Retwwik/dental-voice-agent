import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../api/client'
import { useChange, useClinicPath, type Booking } from '../api/queries'
import { LOCALE } from '../i18n'
import { dateIn, formatDate, formatTime } from '../lib/dates'
import { useNow } from '../lib/useNow'
import { Confirm } from './Dialog'
import { useToast } from './toast'
import { Badge, Button } from './ui'

/** One patient's booking, with a way to call them and to cancel it. */
export function BookingRow({
  booking,
  timezone,
  doctor,
  onCancelled,
}: {
  booking: Booking
  timezone: string
  /** Where the list mixes doctors. */
  doctor?: string | undefined
  onCancelled?: (booking: Booking) => void
}) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const [asking, setAsking] = useState(false)
  const ended = Date.parse(booking.end_ts) <= useNow()
  const confirmed = booking.status === 'confirmed'
  const time = formatTime(booking.start_ts, timezone, LOCALE)

  const cancel = useChange(
    () =>
      read(
        api.POST('/clinics/{clinic_id}/bookings/{booking_id}/cancel', {
          params: { path: { ...path, booking_id: booking.booking_id } },
        }),
      ),
    ['bookings', 'schedule'],
  )

  return (
    <li className="grid grid-cols-[5.5rem_1fr] items-start gap-x-3 px-4 py-3">
      <p className={`pt-0.5 font-bold tabular-nums ${ended || !confirmed ? 'text-muted' : ''}`}>
        <time dateTime={booking.start_ts}>{time}</time>
        <span className="block text-xs font-normal text-muted">
          {formatTime(booking.end_ts, timezone, LOCALE)}
        </span>
      </p>
      <div className="min-w-0">
        <div className="flex items-start justify-between gap-2">
          <p className={`font-semibold break-words ${confirmed ? '' : 'text-muted line-through'}`}>
            {booking.patient_name}
          </p>
          <Badge tone={confirmed ? 'good' : 'plain'}>
            {confirmed ? t('booking.status.confirmed') : t('booking.status.cancelled')}
          </Badge>
        </div>
        {doctor && <p className="text-sm text-muted">{doctor}</p>}
        <div className="-ml-2 flex flex-wrap items-center">
          <a
            href={`tel:${booking.patient_phone}`}
            aria-label={t('common.call', { name: booking.patient_name, phone: booking.patient_phone })}
            className="inline-flex min-h-11 items-center rounded-lg px-2 text-sm font-semibold text-accent tabular-nums underline-offset-4 hover:underline"
          >
            {booking.patient_phone}
          </a>
          {confirmed && !ended && (
            <Button
              look="quietDanger"
              className="px-2!"
              aria-label={t('booking.cancelFor', { name: booking.patient_name, time })}
              onClick={() => setAsking(true)}
            >
              {t('booking.cancel')}
            </Button>
          )}
        </div>
      </div>
      {asking && (
        <Confirm
          title={t('booking.cancelTitle')}
          body={t('booking.cancelBody', {
            name: booking.patient_name,
            date: formatDate(dateIn(timezone, booking.start_ts), LOCALE),
            time,
          })}
          action={t('booking.cancel')}
          busy={t('booking.cancelling')}
          keep={t('booking.keep')}
          onClose={() => setAsking(false)}
          onConfirm={async () => {
            // Not inside onCancelled?.(...), which would skip it when there is no callback.
            const cancelled = await cancel.mutateAsync()
            onCancelled?.(cancelled)
            toast(t('booking.cancelled'))
          }}
        />
      )}
    </li>
  )
}

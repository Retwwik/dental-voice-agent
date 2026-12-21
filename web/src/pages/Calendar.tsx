import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { useBookings, useSchedule, type Booking, type Slot } from '../api/queries'
import { Button, Fetched } from '../components/ui'
import { LOCALE } from '../i18n'
import { addDays, dateIn, formatDate, formatTime, isDate, startOfWeek } from '../lib/dates'
import { useNow } from '../lib/useNow'
import { AddSlot, BlockDay, SlotDetails, UnblockDay } from './calendarDialogs'
import { useScheduleContext } from './Schedule'

type Open =
  | { kind: 'add' | 'block' | 'unblock'; date: string }
  | { kind: 'slot'; slotId: string }
  | null

const LOOKS: Record<string, string> = {
  available: 'border-accent/40 bg-white hover:bg-accent-soft',
  held: 'border-hold/40 bg-hold-soft text-hold',
  booked: 'border-accent bg-accent text-white hover:bg-petrol',
  blocked: 'border-line bg-page text-muted',
}

/** One day at a time on a phone, the whole week on a large screen. */
export function Calendar() {
  const { t } = useTranslation()
  const { clinic, doctor } = useScheduleContext()
  const [params, setParams] = useSearchParams()
  const [open, setOpen] = useState<Open>(null)
  const now = useNow()
  const today = dateIn(clinic.timezone, now)
  const chosen = params.get('date')
  const selected = isDate(chosen) ? chosen : today
  const monday = startOfWeek(selected)
  const sunday = addDays(monday, 6)
  const week = Array.from({ length: 7 }, (_, n) => addDays(monday, n))

  const schedule = useSchedule(doctor.id, monday, sunday)
  // The schedule itself has no patient details; the bookings are matched to it by slot.
  const bookings = useBookings(
    { from: monday, to: sunday, doctorId: doctor.id, status: 'confirmed' },
    { live: true },
  )
  const both = {
    data: schedule.data,
    error: schedule.error ?? bookings.error,
    refetch: () => Promise.all([schedule.refetch(), bookings.refetch()]),
  }

  function select(date: string) {
    params.set('date', date)
    setParams(params, { replace: true })
  }

  const close = () => setOpen(null)
  const range = { day: 'numeric', month: 'short' } as const
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Button aria-label={t('schedule.previousWeek')} onClick={() => select(addDays(selected, -7))}>
          <span aria-hidden>←</span>
        </Button>
        <p className="min-w-32 text-center font-semibold" aria-live="polite">
          {formatDate(monday, LOCALE, range)} – {formatDate(sunday, LOCALE, range)}
        </p>
        <Button aria-label={t('schedule.nextWeek')} onClick={() => select(addDays(selected, 7))}>
          <span aria-hidden>→</span>
        </Button>
        {startOfWeek(today) !== monday && (
          <Button look="quiet" onClick={() => select(today)}>
            {t('schedule.thisWeek')}
          </Button>
        )}
      </div>
      <Fetched query={both}>
        {({ slots, blocked_dates }) => {
          const patients = new Map(bookings.data?.map((booking) => [booking.slot_id, booking]))
          const slot = open?.kind === 'slot' ? slots.find(({ id }) => id === open.slotId) : undefined
          return (
            <>
              <div
                role="group"
                aria-label={t('schedule.days')}
                className="mb-4 grid grid-cols-7 gap-1 lg:hidden"
              >
                {week.map((date) => {
                  const blocked = blocked_dates.includes(date)
                  return (
                    <button
                      key={date}
                      type="button"
                      aria-pressed={date === selected}
                      aria-label={
                        formatDate(date, LOCALE) + (blocked ? `, ${t('schedule.blockedDay')}` : '')
                      }
                      onClick={() => select(date)}
                      className={`grid min-h-14 content-center justify-items-center rounded-lg border border-line text-xs font-semibold aria-pressed:border-petrol aria-pressed:bg-petrol aria-pressed:text-white ${
                        blocked ? 'bg-page text-muted line-through' : 'bg-white'
                      }`}
                    >
                      <span className="font-normal">
                        {formatDate(date, LOCALE, { weekday: 'short' })}
                      </span>
                      <span
                        className={`text-base ${date === today ? 'underline underline-offset-4' : ''}`}
                      >
                        {Number(date.slice(8))}
                      </span>
                    </button>
                  )
                })}
              </div>
              <div className="grid items-start gap-3 lg:grid-cols-7">
                {week.map((date) => (
                  <Day
                    key={date}
                    date={date}
                    hiddenOnPhone={date !== selected}
                    past={date < today}
                    blocked={blocked_dates.includes(date)}
                    slots={slots.filter((one) => dateIn(clinic.timezone, one.start_ts) === date)}
                    patients={patients}
                    timezone={clinic.timezone}
                    onOpen={setOpen}
                  />
                ))}
              </div>
              {slot && (
                <SlotDetails
                  slot={slot}
                  booking={patients.get(slot.id)}
                  timezone={clinic.timezone}
                  started={Date.parse(slot.start_ts) <= now}
                  onClose={close}
                />
              )}
            </>
          )
        }}
      </Fetched>
      {open?.kind === 'add' && (
        <AddSlot doctor={doctor} timezone={clinic.timezone} date={open.date} onClose={close} />
      )}
      {open?.kind === 'block' && (
        <BlockDay doctor={doctor} timezone={clinic.timezone} date={open.date} onClose={close} />
      )}
      {open?.kind === 'unblock' && <UnblockDay doctor={doctor} date={open.date} onClose={close} />}
    </>
  )
}

function Day({
  date,
  hiddenOnPhone,
  past,
  blocked,
  slots,
  patients,
  timezone,
  onOpen,
}: {
  date: string
  hiddenOnPhone: boolean
  past: boolean
  blocked: boolean
  slots: Slot[]
  patients: Map<string | null, Booking>
  timezone: string
  onOpen: (open: Open) => void
}) {
  const { t } = useTranslation()
  return (
    <section
      aria-labelledby={`day-${date}`}
      className={hiddenOnPhone ? 'hidden min-w-0 lg:block' : 'min-w-0'}
    >
      <h2 id={`day-${date}`} className="mb-2 font-bold lg:text-sm">
        <span className="lg:hidden">{formatDate(date, LOCALE)}</span>
        <span className="hidden lg:inline">
          {formatDate(date, LOCALE, { weekday: 'short', day: 'numeric' })}
        </span>
      </h2>
      {blocked && (
        <p className="mb-2 rounded-lg bg-petrol px-3 py-2 text-sm font-semibold text-white">
          {t('schedule.blocked')}
        </p>
      )}
      {!past && (
        <div className="mb-3 flex gap-2 lg:flex-col">
          {blocked ? (
            <Button className="px-3! lg:px-1!" onClick={() => onOpen({ kind: 'unblock', date })}>
              {t('schedule.unblockDay')}
            </Button>
          ) : (
            <>
              <Button className="px-3! lg:px-1!" onClick={() => onOpen({ kind: 'add', date })}>
                {t('schedule.addSlot')}
              </Button>
              <Button className="px-3! lg:px-1!" onClick={() => onOpen({ kind: 'block', date })}>
                {t('schedule.blockDay')}
              </Button>
            </>
          )}
        </div>
      )}
      {slots.length === 0 && !blocked && (
        <p className="py-3 text-sm text-muted">{t('schedule.noSlots')}</p>
      )}
      <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-1">
        {slots.map((slot) => (
          <li key={slot.id} className="min-w-0">
            <button
              type="button"
              onClick={() => onOpen({ kind: 'slot', slotId: slot.id })}
              className={`min-h-14 w-full rounded-lg border px-3 py-2 text-left text-sm ${LOOKS[slot.status] ?? ''}`}
            >
              <span className="block font-bold tabular-nums">
                {formatTime(slot.start_ts, timezone, LOCALE)}
              </span>
              <span className="block truncate text-xs">
                {patients.get(slot.id)?.patient_name ?? <StatusText status={slot.status} />}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function StatusText({ status }: { status: string }) {
  const { t } = useTranslation()
  const known = (['available', 'held', 'booked', 'blocked'] as const).find((one) => one === status)
  return known ? t(`schedule.status.${known}`) : status
}

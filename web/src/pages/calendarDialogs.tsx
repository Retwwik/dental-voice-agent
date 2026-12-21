import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../api/client'
import { useChange, useClinicPath, type Booking, type Slot } from '../api/queries'
import { BookingRow } from '../components/BookingRow'
import { Confirm, DialogButtons, Modal } from '../components/Dialog'
import { useToast } from '../components/toast'
import { Button, ErrorNotice, Panel, TextField } from '../components/ui'
import { LOCALE } from '../i18n'
import { formatDate, formatTime, toInstant } from '../lib/dates'

interface Doctor {
  id: string
  name: string
}

interface DayProps {
  doctor: Doctor
  date: string
  onClose: () => void
}

export function AddSlot({ doctor, timezone, date, onClose }: DayProps & { timezone: string }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = { ...useClinicPath(), doctor_id: doctor.id }
  const [timeProblem, setTimeProblem] = useState<string | null>(null)
  const add = useChange(
    (body: { start_ts: string; end_ts: string }) =>
      read(api.POST('/clinics/{clinic_id}/doctors/{doctor_id}/slots', { params: { path }, body })),
    ['schedule'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const start = toInstant(String(form.get('date')), String(form.get('start')), timezone)
    if (start === null) return setTimeProblem(t('schedule.badTime'))
    if (Date.parse(start) <= Date.now()) return setTimeProblem(t('schedule.past'))
    setTimeProblem(null)
    const end = new Date(Date.parse(start) + Number(form.get('minutes')) * 60_000).toISOString()
    add.mutate(
      { start_ts: start, end_ts: end },
      {
        onSuccess: () => {
          toast(t('schedule.slotAdded'))
          onClose()
        },
      },
    )
  }

  return (
    <Modal title={t('schedule.addSlotTitle')} description={doctor.name} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-4">
        <TextField label={t('common.date')} name="date" type="date" defaultValue={date} required />
        <TextField
          label={t('schedule.start')}
          name="start"
          type="time"
          required
          error={timeProblem}
        />
        <TextField
          label={t('schedule.minutes')}
          name="minutes"
          type="number"
          inputMode="numeric"
          min={5}
          max={480}
          defaultValue={30}
          required
        />
        {add.error && <ErrorNotice error={add.error} texts={{ 409: t('schedule.overlap') }} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={add.isPending}>
            {add.isPending ? t('schedule.adding') : t('schedule.addSlot')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

const SLOT = '/clinics/{clinic_id}/slots/{slot_id}'

export function SlotDetails({
  slot,
  booking,
  timezone,
  started,
  onClose,
}: {
  slot: Slot
  booking: Booking | undefined
  timezone: string
  started: boolean
  onClose: () => void
}) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = { ...useClinicPath(), slot_id: slot.id }
  const setStatus = useChange(
    (status: 'available' | 'blocked') =>
      read(api.PATCH(SLOT, { params: { path }, body: { status } })),
    ['schedule'],
  )
  const remove = useChange(() => read(api.DELETE(SLOT, { params: { path } })), ['schedule'])
  const busy = setStatus.isPending || remove.isPending
  const blocked = slot.status === 'blocked'
  const editable = !started && (blocked || slot.status === 'available')

  function finish(message: string) {
    toast(message)
    onClose()
  }

  function describe(): string {
    if (started) return t('schedule.slotPast')
    if (slot.status === 'held') return t('schedule.slotHeld')
    if (slot.status === 'booked') return t('schedule.status.booked')
    return blocked ? t('schedule.slotBlocked') : t('schedule.slotOpen')
  }

  return (
    <Modal
      title={t('schedule.slotTitle', { time: formatTime(slot.start_ts, timezone, LOCALE) })}
      description={describe()}
      onClose={onClose}
    >
      {booking && (
        <Panel>
          <ul>
            <BookingRow booking={booking} timezone={timezone} onCancelled={onClose} />
          </ul>
        </Panel>
      )}
      {editable && <p className="text-sm text-muted">{t('schedule.deleteHint')}</p>}
      {setStatus.error && (
        <ErrorNotice error={setStatus.error} texts={{ 409: t('schedule.slotTaken') }} />
      )}
      {remove.error && (
        <ErrorNotice error={remove.error} texts={{ 409: t('schedule.slotHistory') }} />
      )}
      <DialogButtons>
        <Button onClick={onClose}>{t('common.close')}</Button>
        {editable && (
          <>
            <Button
              look="quietDanger"
              disabled={busy}
              onClick={() =>
                remove.mutate(undefined, { onSuccess: () => finish(t('schedule.slotDeleted')) })
              }
            >
              {t('schedule.deleteSlot')}
            </Button>
            <Button
              look="primary"
              disabled={busy}
              onClick={() =>
                setStatus.mutate(blocked ? 'available' : 'blocked', {
                  onSuccess: () =>
                    finish(
                      blocked ? t('schedule.slotUnblockedDone') : t('schedule.slotBlockedDone'),
                    ),
                })
              }
            >
              {blocked ? t('schedule.unblock') : t('schedule.block')}
            </Button>
          </>
        )}
      </DialogButtons>
    </Modal>
  )
}

/** Asks, blocks the day, then shows the bookings that are still on it. */
export function BlockDay({ doctor, timezone, date, onClose }: DayProps & { timezone: string }) {
  const { t } = useTranslation()
  const path = { ...useClinicPath(), doctor_id: doctor.id }
  const [left, setLeft] = useState<Booking[] | null>(null)
  const block = useChange(
    () =>
      read(
        api.POST('/clinics/{clinic_id}/doctors/{doctor_id}/block-day', {
          params: { path },
          body: { date },
        }),
      ),
    ['schedule'],
  )
  const day = formatDate(date, LOCALE)

  if (left === null) {
    return (
      <Modal
        title={t('schedule.blockDayTitle', { date: day })}
        description={t('schedule.blockDayBody', { doctor: doctor.name })}
        onClose={onClose}
      >
        {block.error && <ErrorNotice error={block.error} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            look="primary"
            disabled={block.isPending}
            onClick={() =>
              block.mutate(undefined, { onSuccess: (result) => setLeft(result.existing_bookings) })
            }
          >
            {block.isPending ? t('schedule.blocking') : t('schedule.blockDay')}
          </Button>
        </DialogButtons>
      </Modal>
    )
  }

  const confirmed = left.filter((booking) => booking.status === 'confirmed').length
  return (
    <Modal
      title={t('schedule.blockedTitle', { date: day })}
      description={
        left.length ? t('schedule.blockedBookings', { count: confirmed }) : t('schedule.blockedNone')
      }
      onClose={onClose}
    >
      {left.length > 0 && (
        <Panel>
          <ul className="divide-y divide-line">
            {left.map((booking) => (
              <BookingRow
                key={booking.booking_id}
                booking={booking}
                timezone={timezone}
                onCancelled={(cancelled) =>
                  setLeft((bookings) =>
                    (bookings ?? []).map((one) =>
                      one.booking_id === cancelled.booking_id ? cancelled : one,
                    ),
                  )
                }
              />
            ))}
          </ul>
        </Panel>
      )}
      <DialogButtons>
        <Button look="primary" onClick={onClose}>
          {t('schedule.done')}
        </Button>
      </DialogButtons>
    </Modal>
  )
}

export function UnblockDay({ doctor, date, onClose }: DayProps) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = { ...useClinicPath(), doctor_id: doctor.id }
  const unblock = useChange(
    () =>
      read(
        api.POST('/clinics/{clinic_id}/doctors/{doctor_id}/unblock-day', {
          params: { path },
          body: { date },
        }),
      ),
    ['schedule'],
  )
  return (
    <Confirm
      title={t('schedule.unblockDayTitle', { date: formatDate(date, LOCALE) })}
      body={t('schedule.unblockDayBody')}
      action={t('schedule.unblockDay')}
      busy={t('schedule.unblocking')}
      keep={t('common.cancel')}
      danger={false}
      onClose={onClose}
      onConfirm={async () => {
        await unblock.mutateAsync()
        toast(t('schedule.dayUnblocked'))
      }}
    />
  )
}

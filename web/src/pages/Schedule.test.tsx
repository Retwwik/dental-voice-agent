import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, it } from 'vitest'
import { booking, CLINIC, DOCTOR, slot, type Routes } from '../test/fakeApi'
import { renderApp } from '../test/renderApp'

const WEEK = '/schedule?date=2030-01-15'
const SLOTS = `GET ${DOCTOR}/slots`
const RULES = `${DOCTOR}/rules`

function calendar(slots: unknown[], blocked: string[] = [], routes: Routes = {}, bookings: unknown[] = []) {
  return renderApp(WEEK, {
    [SLOTS]: { body: { slots, blocked_dates: blocked } },
    [`GET ${CLINIC}/bookings`]: { body: bookings },
    ...routes,
  })
}

const day = () => screen.findByRole('region', { name: /Tuesday,? 15 January/ })

it('shows the week with patients on booked slots', async () => {
  const { api } = calendar(
    [slot({ status: 'booked' }), slot({ id: 's2', status: 'held', start_ts: '2030-01-15T11:00:00+05:30' })],
    [],
    {},
    [booking()],
  )
  expect(await within(await day()).findByRole('button', { name: /10:00\sam\s*Asha Patel/ })).toBeInTheDocument()
  expect(within(await day()).getByRole('button', { name: /11:00\sam\s*On hold/ })).toBeInTheDocument()
  expect(Object.fromEntries(api.to(SLOTS)[0]?.query ?? [])).toEqual({
    from_date: '2030-01-14',
    to_date: '2030-01-20',
  })
})

it('blocks an open slot, and explains a conflict', async () => {
  const replies = [{ status: 409 }]
  const { user, api } = calendar([slot()], [], {
    [`PATCH ${CLINIC}/slots/slot-1`]: () => replies.shift() ?? { body: slot({ status: 'blocked' }) },
  })
  await user.click(await screen.findByRole('button', { name: /10:00\sam\s*Open/ }))
  await user.click(screen.getByRole('button', { name: 'Block slot' }))
  expect(await screen.findByText('This slot has just been held or booked.')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Block slot' }))
  expect(await screen.findByText('Slot blocked')).toBeInTheDocument()
  expect(api.to(`PATCH ${CLINIC}/slots/slot-1`)[1]?.body).toEqual({ status: 'blocked' })
})

it('adds a slot at 12:20 clinic time', async () => {
  const { user, api } = calendar([], [], { [`POST ${DOCTOR}/slots`]: { status: 201, body: slot() } })
  await user.click(within(await day()).getByRole('button', { name: 'Add slot' }))
  const dialog = screen.getByRole('dialog', { name: 'Add a slot' })
  fireEvent.change(within(dialog).getByLabelText('Start time'), { target: { value: '12:20' } })
  await user.click(within(dialog).getByRole('button', { name: 'Add slot' }))
  await screen.findByText('Slot added')
  expect(api.to(`POST ${DOCTOR}/slots`)[0]?.body).toEqual({
    start_ts: '2030-01-15T06:50:00.000Z',
    end_ts: '2030-01-15T07:20:00.000Z',
  })
})

it('shows the bookings left on a blocked day, to call and cancel', async () => {
  const { user, api } = calendar([slot({ status: 'booked' })], [], {
    [`POST ${DOCTOR}/block-day`]: { body: { blocked_slot_ids: [], existing_bookings: [booking()] } },
    [`POST ${CLINIC}/bookings/booking-1/cancel`]: { body: booking({ status: 'cancelled' }) },
  })
  await user.click(within(await day()).getByRole('button', { name: 'Block day' }))
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Block day' }))
  const result = await screen.findByRole('dialog', { name: /is blocked/ })
  expect(api.to(`POST ${DOCTOR}/block-day`)[0]?.body).toEqual({ date: '2030-01-15' })
  expect(result).toHaveTextContent('1 booking is still on this day')
  expect(within(result).getByRole('link', { name: /Call Asha Patel/ })).toBeInTheDocument()
  await user.click(within(result).getByRole('button', { name: /Cancel booking for/ }))
  await user.click(await screen.findByRole('button', { name: 'Cancel booking' }))
  await waitFor(() => expect(result).toHaveTextContent('Cancelled'))
})

it('offers only to unblock a blocked day', async () => {
  const { user, api } = calendar([], ['2030-01-15'], {
    [`POST ${DOCTOR}/unblock-day`]: { body: { reopened_slot_ids: [] } },
  })
  expect(within(await day()).getByText('Day blocked')).toBeInTheDocument()
  expect(within(await day()).queryByRole('button', { name: 'Add slot' })).toBeNull()
  await user.click(within(await day()).getByRole('button', { name: 'Unblock day' }))
  await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Unblock day' }))
  expect(await screen.findByText('Day unblocked')).toBeInTheDocument()
  expect(api.to(`POST ${DOCTOR}/unblock-day`)).toHaveLength(1)
})

it('adds hours to several days, and keeps the ones that failed', async () => {
  let broken = true
  const { user, api } = renderApp('/schedule/hours', {
    [`GET ${RULES}`]: { body: [] },
    [`POST ${RULES}`]: ({ body }) =>
      broken && (body as { weekday: number }).weekday === 2 ? { status: 500 } : { status: 201, body: {} },
  })
  await user.click(await screen.findByRole('button', { name: 'Add hours' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Add weekly hours' }))
  const submit = () => user.click(dialog.getByRole('button', { name: 'Add hours' }))
  await submit()
  expect(await dialog.findByText('Choose at least one day.')).toBeInTheDocument()
  await user.click(dialog.getByLabelText('Mon'))
  await user.click(dialog.getByLabelText('Wed'))
  await submit()
  expect(await dialog.findByText(/Added, except for: Wednesday/)).toBeInTheDocument()
  expect(dialog.getByLabelText('Mon')).not.toBeChecked()
  expect(dialog.getByLabelText('Wed')).toBeChecked()
  broken = false
  await submit()
  await screen.findByText('Weekly hours saved')
  const sent = api.to(`POST ${RULES}`).map((call) => (call.body as { weekday: number }).weekday)
  expect(sent).toEqual([0, 2, 2])
})

it('checks the times and edits a rule', async () => {
  const rule = { id: 'r1', doctor_id: DOCTOR.split('/').pop(), weekday: 0, start_time: '09:00:00', end_time: '13:00:00', slot_minutes: 30 }
  const { user, api } = renderApp('/schedule/hours', {
    [`GET ${RULES}`]: { body: [rule] },
    [`PATCH ${RULES}/r1`]: { body: rule },
  })
  await user.click(await screen.findByRole('button', { name: /Edit Monday/ }))
  const closes = screen.getByLabelText('Closes')
  fireEvent.change(closes, { target: { value: '08:00' } })
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  expect(closes).toHaveAccessibleDescription('Closing time must be after opening time.')
  fireEvent.change(closes, { target: { value: '12:00' } })
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  await screen.findByText('Weekly hours saved')
  expect(api.to(`PATCH ${RULES}/r1`)[0]?.body).toEqual({
    weekday: 0,
    start_time: '09:00',
    end_time: '12:00',
    slot_minutes: 30,
  })
})

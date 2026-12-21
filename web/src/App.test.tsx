import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { signOut } from './auth/session'
import { booking, CLINIC, clinic, DOCTOR_ID, REQUEST_ID } from './test/fakeApi'
import { renderApp } from './test/renderApp'

const BOOKINGS = `GET ${CLINIC}/bookings`

it('logs in and returns to the page that was asked for', async () => {
  const { user } = renderApp('/settings/doctors', {}, null)
  await user.type(await screen.findByLabelText('Email'), 'a@x.example')
  await user.type(screen.getByLabelText('Password'), 'password')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
  expect(await screen.findByText('Dr. Rao')).toBeInTheDocument()
})

it('explains why a login failed', async () => {
  const replies = [
    { status: 401 },
    { status: 429, headers: { 'Retry-After': '240' } },
    { status: 500, body: { detail: 'internal server error' } },
    'offline' as const,
  ]
  const { user } = renderApp('/login', { 'POST /auth/login': () => replies.shift() ?? 'offline' }, null)
  await user.type(await screen.findByLabelText('Email'), 'a@x.example')
  await user.type(screen.getByLabelText('Password'), 'password')
  const submit = async (text: string | RegExp) => {
    await user.click(screen.getByRole('button', { name: 'Log in' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(text))
  }
  await submit('Wrong email or password.')
  await submit('Try again in 4 minutes.')
  await submit(`Reference: ${REQUEST_ID}`)
  await submit('Could not reach')
})

it('offers to try again when the server cannot be reached', async () => {
  const replies: ('offline' | { status: number })[] = ['offline']
  const { user } = renderApp('/today', { 'POST /auth/refresh': () => replies.shift() ?? { status: 401 } })
  await user.click(await screen.findByRole('button', { name: 'Try again' }))
  expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
})

it('forgets everything it fetched when logging out', async () => {
  const { queries } = renderApp('/today', { [BOOKINGS]: { body: [booking()] } })
  expect(await screen.findByText('Asha Patel')).toBeInTheDocument()
  await signOut('user')
  expect(await screen.findByText('You are logged out.')).toBeInTheDocument()
  expect(queries.getQueryCache().getAll()).toEqual([])
  expect(document.body).not.toHaveTextContent('Asha')
})

it('shows the bookings of today at the clinic, by doctor', async () => {
  vi.useFakeTimers({ now: new Date('2030-01-14T20:00:00Z'), toFake: ['Date'] }) // the 15th in India
  const other = { id: 'doctor-2', name: 'Dr. Iyer' }
  const { api } = renderApp('/today', {
    [`GET ${CLINIC}`]: { body: { ...clinic, doctors: [...clinic.doctors, other] } },
    [BOOKINGS]: { body: [booking(), booking({ booking_id: 'b2', patient_name: 'Ravi', status: 'cancelled' })] },
  })
  const rao = await screen.findByRole('region', { name: 'Dr. Rao' })
  expect(within(rao).getByText('Asha Patel')).toBeInTheDocument()
  expect(within(rao).getByText('1 booking')).toBeInTheDocument()
  expect(within(rao).getAllByText(/10:00\sam/)).toHaveLength(2)
  expect(within(rao).getByRole('link', { name: /Call Asha Patel/ })).toHaveAttribute('href', 'tel:+919876543210')
  // A cancelled booking cannot be cancelled again.
  expect(within(rao).getAllByRole('button')).toHaveLength(1)
  expect(within(screen.getByRole('region', { name: 'Dr. Iyer' })).getByText('No bookings')).toBeInTheDocument()
  const { query } = api.to(BOOKINGS)[0] ?? {}
  expect(Object.fromEntries(query ?? [])).toEqual({ from_date: '2030-01-15', to_date: '2030-01-15' })
})

it('cancels a booking after asking', async () => {
  let status = 'confirmed'
  const { user, api } = renderApp('/today', {
    [BOOKINGS]: () => ({ body: [booking({ status })] }),
    [`POST ${CLINIC}/bookings/booking-1/cancel`]: () => {
      status = 'cancelled'
      return { body: booking({ status }) }
    },
  })
  await user.click(await screen.findByRole('button', { name: /Cancel booking for Asha Patel/ }))
  const dialog = await screen.findByRole('alertdialog', { name: 'Cancel this booking?' })
  await user.click(within(dialog).getByRole('button', { name: 'Keep booking' }))
  expect(api.calls.filter((call) => call.path.endsWith('/cancel'))).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: /Cancel booking for Asha Patel/ }))
  await user.click(screen.getByRole('button', { name: 'Cancel booking' }))
  expect(await screen.findByText('Booking cancelled')).toBeInTheDocument()
  expect(api.to(`POST ${CLINIC}/bookings/booking-1/cancel`)).toHaveLength(1)
  expect(await screen.findByText('Cancelled')).toBeInTheDocument()
})

it('shows the request ID of an unexpected error, and can try again', async () => {
  const replies = [{ status: 500, body: { detail: 'internal server error' } }]
  const { user } = renderApp('/today', { [BOOKINGS]: () => replies.shift() ?? { body: [] } })
  expect(await screen.findByText(`Reference: ${REQUEST_ID}`)).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('No bookings')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).toBeNull()
})

it('filters bookings through the address, up to 31 days', async () => {
  const path = `/bookings?from=2030-01-01&to=2030-01-31&status=cancelled&doctor=${DOCTOR_ID}`
  const { api } = renderApp(path, { [BOOKINGS]: { body: [] } })
  expect(await screen.findByText('No bookings match these filters.')).toBeInTheDocument()
  expect(Object.fromEntries(api.to(BOOKINGS)[0]?.query ?? [])).toEqual({
    from_date: '2030-01-01',
    to_date: '2030-01-31',
    status: 'cancelled',
    doctor_id: DOCTOR_ID,
  })
  const to = screen.getByLabelText('To')
  fireEvent.change(to, { target: { value: '2030-02-01' } })
  expect(await screen.findByText('Choose at most 31 days.')).toBeInTheDocument()
  expect(to).toHaveAccessibleDescription('Choose at most 31 days.')
  expect(api.to(BOOKINGS)).toHaveLength(1)
})

it('keeps patients out of the browser console and storage', async () => {
  const spies = (['log', 'info', 'warn', 'error', 'debug'] as const).map((name) =>
    vi.spyOn(console, name).mockImplementation(() => undefined),
  )
  renderApp('/today', {
    [BOOKINGS]: { body: [booking()] },
    [`POST ${CLINIC}/bookings/booking-1/cancel`]: { status: 500 },
  })
  await screen.findByText('Asha Patel')
  screen.getByRole('button', { name: /Cancel booking/ }).click()
  ;(await screen.findByRole('button', { name: 'Cancel booking' })).click()
  await screen.findByText(`Reference: ${REQUEST_ID}`)
  expect(JSON.stringify(spies.flatMap((spy) => spy.mock.calls))).not.toMatch(/Asha|98765/)
  expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/Asha|98765/)
})

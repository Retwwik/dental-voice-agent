import { screen, waitFor, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { CLINIC, clinic, DOCTOR } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

const KEY = {
  id: 'key-1',
  clinic_id: clinic.id,
  name: 'Front desk line',
  created_at: '2030-01-01T10:00:00Z',
  last_used_at: null,
  revoked_at: null,
}
const STAFF = { id: 'user-2', clinic_id: clinic.id, email: 'staff@x.example', role: 'staff', doctor_id: null, is_active: true }
const OWNER = { ...STAFF, id: 'user-1', email: 'owner@x.example', role: 'owner' }

it('lets the owner change the clinic', async () => {
  const { user, api } = renderApp('/settings', { [`PATCH ${CLINIC}`]: { body: clinic } })
  const name = await screen.findByLabelText('Clinic name')
  await user.clear(name)
  await user.type(name, 'New Smile')
  await user.click(screen.getByLabelText('Hindi'))
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  expect(await screen.findByText('Changes saved')).toBeInTheDocument()
  expect(api.to(`PATCH ${CLINIC}`)[0]?.body).toEqual({
    name: 'New Smile',
    agent_name: 'Mira',
    languages: ['en', 'hi'],
    timezone: 'Asia/Kolkata',
    slot_window_weeks: 8,
  })
})

it('explains why the timezone cannot change', async () => {
  const { user } = renderApp('/settings', { [`PATCH ${CLINIC}`]: { status: 409 } })
  await user.selectOptions(await screen.findByLabelText('Timezone'), 'Asia/Dubai')
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The timezone cannot change')
})

it('shows staff the settings without a way to change them', async () => {
  renderApp('/settings', {}, 'staff')
  expect(await screen.findByText('Smile Dental', { selector: 'dd' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save changes' })).toBeNull()
  const sections = within(screen.getByRole('navigation', { name: 'Settings sections' }))
  expect(sections.getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Clinic',
    'Doctors',
    'Your login',
  ])
})

it('lets the owner add and rename doctors', async () => {
  const { user, api } = renderApp('/settings/doctors', {
    [`POST ${CLINIC}/doctors`]: { status: 201, body: {} },
    [`PATCH ${DOCTOR}`]: { body: {} },
  })
  await user.click(await screen.findByRole('button', { name: 'Add doctor' }))
  await user.type(screen.getByLabelText('Name'), 'Dr. Iyer')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add doctor' }))
  expect(await screen.findByText('Doctor added')).toBeInTheDocument()
  expect(api.to(`POST ${CLINIC}/doctors`)[0]?.body).toEqual({ name: 'Dr. Iyer' })

  await user.click(screen.getByRole('button', { name: 'Rename Dr. Rao' }))
  await user.clear(screen.getByLabelText('Name'))
  await user.type(screen.getByLabelText('Name'), 'Dr. S. Rao')
  await user.click(screen.getByRole('button', { name: 'Save changes' }))
  expect(await screen.findByText('Changes saved')).toBeInTheDocument()
  expect(api.to(`PATCH ${DOCTOR}`)[0]?.body).toEqual({ name: 'Dr. S. Rao' })
})

it('shows staff the doctors without a way to change them', async () => {
  renderApp('/settings/doctors', {}, 'staff')
  expect(await screen.findByText('Dr. Rao')).toBeInTheDocument()
  expect(screen.getByText(/^Only the clinic's owner can add, rename or delete/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add doctor' })).toBeNull()
  expect(screen.queryByRole('button', { name: /Dr. Rao/ })).toBeNull()
})

it.each([
  ['Add doctor', 'Add doctor', `POST ${CLINIC}/doctors`],
  ['Rename Dr. Rao', 'Save changes', `PATCH ${DOCTOR}`],
])('handles a 403 from "%s" when the role changed on the server', async (open, submit, route) => {
  const { user } = renderApp('/settings/doctors', { [route]: { status: 403 } })
  await user.click(await screen.findByRole('button', { name: open }))
  const dialog = within(screen.getByRole('dialog'))
  await user.type(dialog.getByLabelText('Name'), 'Dr. Iyer')
  await user.click(dialog.getByRole('button', { name: submit }))
  expect(await dialog.findByRole('alert')).toHaveTextContent('Your login is not allowed to do this')
})

it.each(['/today', '/schedule'])('offers only the owner to add a first doctor on %s', async (path) => {
  const routes = {
    [`GET ${CLINIC}`]: { body: { ...clinic, doctors: [] } },
    [`GET ${CLINIC}/bookings`]: { body: [] },
  }
  const { unmount } = renderApp(path, routes)
  expect(await screen.findByRole('link', { name: 'Add a doctor' })).toBeInTheDocument()
  unmount()
  renderApp(path, routes, 'staff')
  expect(await screen.findByText(/Ask the clinic's owner to add one/)).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Add a doctor' })).toBeNull()
})

it('explains why a doctor cannot be deleted', async () => {
  const path = `${CLINIC}/doctors/${clinic.doctors[0]?.id}`
  const { user } = renderApp('/settings/doctors', { [`DELETE ${path}`]: { status: 409 } })
  await user.click(await screen.findByRole('button', { name: 'Delete Dr. Rao' }))
  await user.click(screen.getByRole('button', { name: 'Delete' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('This doctor has bookings')
})

it.each(['/settings/api-keys', '/settings/users'])('does not fetch %s for staff', async (path) => {
  const { api } = renderApp(path, {}, 'staff')
  expect(await screen.findByText("Only the clinic's owner can see this.")).toBeInTheDocument()
  expect(api.unexpected).toEqual([])
})

it('handles a 403 when the role changed on the server', async () => {
  renderApp('/settings/api-keys', { [`GET ${CLINIC}/api-keys`]: { status: 403 } })
  expect(await screen.findByRole('alert')).toHaveTextContent('Your login is not allowed to do this')
})

it('shows a new key once', async () => {
  const secret = 'dva_very-secret'
  const { user, queries } = renderApp('/settings/api-keys', {
    [`GET ${CLINIC}/api-keys`]: { body: [KEY] },
    [`POST ${CLINIC}/api-keys`]: { status: 201, body: { ...KEY, key: secret } },
  })
  await user.click(await screen.findByRole('button', { name: 'Create key' }))
  await user.type(screen.getByLabelText('Name'), 'Front desk line')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create key' }))
  expect(await screen.findByLabelText('API key')).toHaveValue(secret)
  await user.keyboard('{Escape}') // must not lose it by accident
  await user.click(screen.getByRole('button', { name: 'Copy key' }))
  expect(await screen.findByText('Copied')).toBeInTheDocument()
  expect(await navigator.clipboard.readText()).toBe(secret)

  await user.click(screen.getByRole('button', { name: 'I have saved it' }))
  expect(screen.queryByLabelText('API key')).toBeNull()
  const kept = () =>
    JSON.stringify([
      queries.getQueryCache().getAll().map((query) => query.state),
      queries.getMutationCache().getAll().map((mutation) => mutation.state),
      { ...localStorage },
    ])
  await waitFor(() => expect(kept()).not.toContain(secret))
})

it('manages staff logins, but not the owner', async () => {
  const { user, api } = renderApp('/settings/users', {
    [`GET ${CLINIC}/users`]: { body: [OWNER, STAFF] },
    [`POST ${CLINIC}/users`]: { status: 409 },
    [`PATCH ${CLINIC}/users/user-2`]: { body: { ...STAFF, is_active: false } },
    [`DELETE ${CLINIC}/users/user-2`]: { status: 204 },
  })
  await user.click(await screen.findByRole('button', { name: 'Deactivate staff@x.example' }))
  expect(screen.queryByRole('button', { name: /owner@x.example/ })).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Deactivate' }))
  await screen.findByText('Login deactivated')
  expect(api.to(`PATCH ${CLINIC}/users/user-2`)[0]?.body).toEqual({ is_active: false })

  await user.click(screen.getByRole('button', { name: 'Delete staff@x.example' }))
  await user.click(screen.getByRole('button', { name: 'Delete' }))
  await screen.findByText('Login deleted')

  await user.click(screen.getByRole('button', { name: 'Add staff login' }))
  await user.type(screen.getByLabelText('Email'), 'staff@x.example')
  await user.type(screen.getByLabelText('Password'), 'long-enough-password')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add staff login' }))
  expect(await screen.findByText('That email is already in use.')).toBeInTheDocument()
})

it('logs out everywhere', async () => {
  const everywhere = vi.fn(() => ({ status: 204 }))
  const { user } = renderApp('/settings/account', { 'POST /auth/logout-all': everywhere })
  await user.click(await screen.findByRole('button', { name: 'Log out everywhere' }))
  expect(await screen.findByText('You are logged out.')).toBeInTheDocument()
  expect(everywhere).toHaveBeenCalledOnce()
})

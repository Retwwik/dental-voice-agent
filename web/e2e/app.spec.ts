import { dateFromToday, expect, test } from './clinic'

test('log in, stay logged in after a reload, and log out in every tab', async ({ page, clinic, context }) => {
  await clinic.logIn(page, clinic.owner)
  await expect(page.getByRole('region', { name: 'Dr. Rao' })).toContainText('No bookings')
  const cookie = (await context.cookies(`${new URL(page.url()).origin}/auth`))[0]
  expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Strict', path: '/auth' })

  // Tabs that start together must take turns with the single-use refresh token.
  const others = await Promise.all([context.newPage(), context.newPage(), context.newPage()])
  await Promise.all([page.reload(), ...others.map((tab) => tab.goto('/today'))])
  for (const tab of [page, ...others]) {
    await expect(tab.getByRole('region', { name: 'Dr. Rao' })).toBeVisible()
  }
  await page.reload()
  await expect(page.getByRole('region', { name: 'Dr. Rao' })).toBeVisible()

  await page.goto('/settings/account')
  await page.getByRole('button', { name: 'Log out', exact: true }).click()
  for (const tab of [page, ...others]) {
    await expect(tab.getByText('You are logged out.')).toBeVisible()
  }
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
})

test('a wrong password is refused', async ({ page, clinic }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill(clinic.owner)
  await page.getByLabel('Password').fill('not-the-password')
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Wrong email or password.')
})

test('weekly hours create slots', async ({ page, clinic }) => {
  await clinic.logIn(page, clinic.staff)
  await page.goto('/schedule/hours')
  await page.getByRole('button', { name: 'Add hours' }).click()
  const dialog = page.getByRole('dialog')
  for (const day of ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']) {
    await dialog.getByLabel(day).check()
  }
  await dialog.getByLabel('Opens').fill('10:00')
  await dialog.getByLabel('Closes').fill('12:00')
  await dialog.getByLabel('Slot length in minutes').fill('30')
  await dialog.getByRole('button', { name: 'Add hours' }).click()
  await expect(page.getByText('Weekly hours saved')).toBeVisible()

  await page.goto(`/schedule?date=${dateFromToday(7)}`)
  await expect(page.getByRole('button', { name: /am\s*Open$/ })).toHaveCount(4)
  await expect(page.getByRole('button', { name: /^10:00/ })).toBeVisible()
})

test('block a day, call or cancel its bookings, and unblock it', async ({ page, clinic }) => {
  const day = dateFromToday(3)
  await clinic.book(day, '10:00', 'Asha Patel')
  await clinic.logIn(page, clinic.staff)
  await page.goto(`/schedule?date=${day}`)
  await expect(page.getByRole('button', { name: /Asha Patel/ })).toBeVisible()
  await page.getByRole('button', { name: 'Block day' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Block day' }).click()

  const result = page.getByRole('dialog')
  await expect(result).toContainText('1 booking is still on this day')
  await expect(result.getByRole('link', { name: /Call Asha Patel/ })).toHaveAttribute('href', 'tel:+919876543210')
  await result.getByRole('button', { name: /Cancel booking for Asha Patel/ }).click()
  await page.getByRole('button', { name: 'Cancel booking', exact: true }).click()
  await expect(result).toContainText('Cancelled')
  await result.getByRole('button', { name: 'Done' }).click()

  // Cancelling did not reopen the slot, because the day is blocked.
  await expect(page.getByText('Day blocked')).toBeVisible()
  await expect(page.getByRole('button', { name: /10:00.*Blocked/ })).toBeVisible()
  await page.getByRole('button', { name: 'Unblock day' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Unblock day' }).click()
  await expect(page.getByRole('button', { name: /10:00.*Open/ })).toBeVisible()
})

test('cancel a booking', async ({ page, clinic }) => {
  await clinic.book(dateFromToday(1), '11:00', 'Ravi Kumar')
  await clinic.logIn(page, clinic.staff)
  await page.getByRole('link', { name: 'Bookings' }).click()
  await page.getByRole('button', { name: /Cancel booking for Ravi Kumar/ }).click()
  await page.getByRole('button', { name: 'Cancel booking', exact: true }).click()
  await expect(page.getByText('Booking cancelled')).toBeVisible()
  await page.getByLabel('Status').selectOption('Cancelled')
  await expect(page.getByRole('listitem').filter({ hasText: 'Ravi Kumar' })).toContainText('Cancelled')
  await page.reload() // so that this is what the server says
  await expect(page.getByRole('listitem').filter({ hasText: 'Ravi Kumar' })).toContainText('Cancelled')
})

test('only the owner adds and renames doctors', async ({ page, clinic, browser }) => {
  await clinic.logIn(page, clinic.owner)
  await page.goto('/settings/doctors')
  await page.getByRole('button', { name: 'Add doctor' }).click()
  await page.getByLabel('Name', { exact: true }).fill('Dr. Iyer')
  await page.getByRole('dialog').getByRole('button', { name: 'Add doctor' }).click()
  await expect(page.getByText('Doctor added')).toBeVisible()
  await page.getByRole('button', { name: 'Rename Dr. Iyer' }).click()
  await page.getByLabel('Name', { exact: true }).fill('Dr. Menon')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('listitem').filter({ hasText: 'Dr. Menon' })).toBeVisible()

  const staffPage = await (await browser.newContext()).newPage()
  await clinic.logIn(staffPage, clinic.staff)
  await staffPage.goto('/settings/doctors')
  await expect(staffPage.getByRole('listitem').filter({ hasText: 'Dr. Menon' })).toBeVisible()
  await expect(staffPage.getByRole('button', { name: /Add doctor|Rename|Delete/ })).toHaveCount(0)
})

test('API keys are for the owner', async ({ page, clinic, browser }) => {
  await clinic.logIn(page, clinic.staff)
  await page.getByRole('link', { name: 'Settings' }).click()
  await expect(page.getByRole('link', { name: 'Doctors' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'API keys' })).toHaveCount(0)
  await page.goto('/settings/api-keys')
  await expect(page.getByText("Only the clinic's owner can see this.")).toBeVisible()

  const ownerPage = await (await browser.newContext()).newPage()
  await clinic.logIn(ownerPage, clinic.owner)
  await ownerPage.getByRole('link', { name: 'Settings' }).click()
  await ownerPage.getByRole('link', { name: 'API keys' }).click()
  await ownerPage.getByRole('button', { name: 'Create key' }).click()
  await ownerPage.getByLabel('Name').fill('Phone line')
  await ownerPage.getByRole('dialog').getByRole('button', { name: 'Create key' }).click()
  await expect(ownerPage.getByLabel('API key', { exact: true })).toHaveValue(/^dva_/)
  await ownerPage.getByRole('button', { name: 'I have saved it' }).click()
  await ownerPage.reload()
  await expect(ownerPage.getByText('Phone line')).toBeVisible()
  await expect(ownerPage.getByText(/dva_/)).toHaveCount(0)
})

test('offline, the app opens without any stored bookings', async ({ page, clinic, context }) => {
  await clinic.book(dateFromToday(1), '09:00', 'Meera Shah')
  await clinic.logIn(page, clinic.owner)
  await page.getByRole('link', { name: 'Bookings' }).click()
  await expect(page.getByText('Meera Shah')).toBeVisible()
  const cached = await page.evaluate(async () => {
    await navigator.serviceWorker.ready
    const caches_ = await Promise.all((await caches.keys()).map((name) => caches.open(name)))
    const requests = await Promise.all(caches_.map((cache) => cache.keys()))
    return requests.flat().map((request) => new URL(request.url).pathname)
  })
  expect(cached).toContain('/index.html')
  expect(cached.filter((path) => /^\/(auth|clinics)/.test(path))).toEqual([])

  await context.setOffline(true)
  await page.reload()
  await expect(page.getByRole('heading', { name: "Can't connect" })).toBeVisible()
  await expect(page.getByText('Meera Shah')).toHaveCount(0)
  await context.setOffline(false)
  await page.getByRole('button', { name: 'Try again' }).or(page.getByText('Meera Shah')).first().click()
  await expect(page.getByText('Meera Shah')).toBeVisible()
})

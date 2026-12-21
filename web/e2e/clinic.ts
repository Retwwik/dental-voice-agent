import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { promisify } from 'node:util'
import { test as base, expect, type Page } from '@playwright/test'
import { API_PORT, DATABASE_ENV, PYTHON, ROOT } from './python'

const PASSWORD = 'end-to-end-password'
const API = `http://127.0.0.1:${API_PORT}`

/** A new clinic with an owner, a staff login and one doctor. Uses the API like any other client. */
export class Clinic {
  readonly owner = `owner-${randomUUID()}@e2e.example`
  readonly staff = `staff-${randomUUID()}@e2e.example`
  doctorId = ''
  private url = ''
  private token = ''

  async create(): Promise<this> {
    const env = {
      ...process.env,
      ...DATABASE_ENV,
      CLINIC_NAME: 'E2E Dental',
      OWNER_EMAIL: this.owner,
      OWNER_PASSWORD: PASSWORD,
    }
    const { stdout } = await promisify(execFile)(PYTHON, ['-m', 'app.create_owner'], { cwd: ROOT, env })
    this.url = `/clinics/${/clinic_id=(\S+)/.exec(stdout)?.[1]}`
    const login = await this.send('POST', '/auth/login', { email: this.owner, password: PASSWORD })
    this.token = login.access_token as string
    await this.send('POST', `${this.url}/users`, { email: this.staff, password: PASSWORD })
    this.doctorId = (await this.send('POST', `${this.url}/doctors`, { name: 'Dr. Rao' })).id as string
    return this
  }

  private async send(method: string, path: string, body: unknown): Promise<Record<string, unknown>> {
    const response = await fetch(API + path, {
      method,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${this.token}` },
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new Error(`${method} ${path}: ${response.status}`)
    return (await response.json()) as Record<string, unknown>
  }

  /** Book half an hour for a patient. The time is at the clinic, in India. */
  async book(date: string, time: string, patient: string): Promise<void> {
    const start = `${date}T${time}:00+05:30`
    const end = new Date(Date.parse(start) + 30 * 60_000).toISOString()
    const slot = await this.send('POST', `${this.url}/doctors/${this.doctorId}/slots`, {
      start_ts: start,
      end_ts: end,
    })
    await this.send('POST', `${this.url}/bookings`, {
      slot_id: slot.id,
      patient_name: patient,
      patient_phone: '+919876543210',
    })
  }

  async logIn(page: Page, email: string): Promise<void> {
    await page.goto('/')
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Password').fill(PASSWORD)
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible()
  }
}

/** A date in India, `days` from now. */
export function dateFromToday(days: number): string {
  return new Date(Date.now() + 5.5 * 3_600_000 + days * 86_400_000).toISOString().slice(0, 10)
}

export const test = base.extend<{ clinic: Clinic }>({
  // eslint-disable-next-line no-empty-pattern
  clinic: async ({}, use) => use(await new Clinic().create()),
})

export { expect }

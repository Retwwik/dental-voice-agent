import { vi } from 'vitest'
import type { Role } from '../auth/session'

export const CLINIC_ID = '11111111-1111-4111-8111-111111111111'
export const DOCTOR_ID = '22222222-2222-4222-8222-222222222222'
export const CLINIC = `/clinics/${CLINIC_ID}`
export const DOCTOR = `${CLINIC}/doctors/${DOCTOR_ID}`

export interface Call {
  method: string
  path: string
  query: URLSearchParams
  body: unknown
  token: string | null
  request: Request
}

type Reply = { status?: number; body?: unknown; headers?: Record<string, string> } | 'offline'
export type Handler = (call: Call) => Reply | Promise<Reply>
export type Routes = Record<string, Handler | Reply>

export const REQUEST_ID = 'req-123'

export function token(role: Role = 'owner', id = 'user-1', n = 0): string {
  const claims = { sub: id, clinic_id: CLINIC_ID, role, n }
  return `header.${btoa(JSON.stringify(claims))}.signature`
}

export const clinic = {
  id: CLINIC_ID,
  name: 'Smile Dental',
  agent_name: 'Mira',
  languages: ['en'],
  timezone: 'Asia/Kolkata',
  max_concurrent_calls: 1,
  slot_window_weeks: 8,
  doctors: [{ id: DOCTOR_ID, name: 'Dr. Rao' }],
}

export function booking(fields: Record<string, unknown> = {}) {
  return {
    booking_id: 'booking-1',
    clinic_id: CLINIC_ID,
    doctor_id: DOCTOR_ID,
    slot_id: 'slot-1',
    start_ts: '2030-01-15T10:00:00+05:30',
    end_ts: '2030-01-15T10:30:00+05:30',
    patient_name: 'Asha Patel',
    patient_phone: '+919876543210',
    status: 'confirmed',
    language: 'en',
    created_at: '2030-01-01T10:00:00+05:30',
    ...fields,
  }
}

export function slot(fields: Record<string, unknown> = {}) {
  return {
    id: 'slot-1',
    clinic_id: CLINIC_ID,
    doctor_id: DOCTOR_ID,
    start_ts: '2030-01-15T10:00:00+05:30',
    end_ts: '2030-01-15T10:30:00+05:30',
    status: 'available',
    ...fields,
  }
}

/** Replaces fetch. Routes are 'METHOD /path'. A request without a route fails the test. */
export function fakeApi(routes: Routes) {
  const calls: Call[] = []
  const unexpected: string[] = []
  vi.stubGlobal('fetch', async (input: Request | string, init?: RequestInit) => {
    const request = new Request(
      typeof input === 'string' ? new URL(input, window.location.origin) : input,
      init,
    )
    const url = new URL(request.url)
    const text = await request.text()
    const call: Call = {
      method: request.method,
      path: url.pathname,
      query: url.searchParams,
      body: text ? JSON.parse(text) : null,
      token: request.headers.get('Authorization')?.replace('Bearer ', '') ?? null,
      request,
    }
    calls.push(call)
    const route = routes[`${call.method} ${call.path}`]
    if (!route) {
      unexpected.push(`${call.method} ${call.path}`)
      return new Response('{}', { status: 501 })
    }
    const reply = typeof route === 'function' ? await route(call) : route
    if (reply === 'offline') throw new TypeError('Failed to fetch')
    const { status = 200, body = null, headers = {} } = reply
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json', 'X-Request-ID': REQUEST_ID, ...headers },
    })
  })
  return {
    calls,
    unexpected,
    to: (route: string) => calls.filter((call) => `${call.method} ${call.path}` === route),
  }
}

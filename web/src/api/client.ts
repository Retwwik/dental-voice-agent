import createClient from 'openapi-fetch'
import { getAccessToken, refresh } from '../auth/session'
import { API_URL } from '../config'
import { NetworkError, toApiError } from './errors'
import type { paths } from './schema'

function send(request: Request, token: string | null): Promise<Response> {
  if (token) request.headers.set('Authorization', `Bearer ${token}`)
  return fetch(request).catch((error: unknown) => {
    // Cancelled by TanStack Query, because nobody is waiting for the answer any more.
    if (request.signal.aborted) throw error
    throw new NetworkError()
  })
}

/** Send with the access token. On 401, get a new one and try once more. */
async function authorizedFetch(request: Request): Promise<Response> {
  const again = request.clone()
  const token = getAccessToken()
  const response = await send(request, token)
  if (response.status !== 401) return response
  // If the token changed while this request was on its way, another request has already refreshed.
  if (getAccessToken() === token) await refresh()
  if (getAccessToken() === null) return response // signed out
  return send(again, getAccessToken())
}

const client = createClient<paths>({
  baseUrl: API_URL || window.location.origin,
  fetch: authorizedFetch,
  credentials: 'include', // for the cookie, when the API is on another subdomain
  cache: 'no-store', // responses hold patient data; keep them out of the browser's disk cache
})

export const api = client

/** The data of a response, or an ApiError. */
export async function read<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request
  if (response.ok) return data as T
  throw await toApiError(
    // openapi-fetch has already read the body.
    new Response(JSON.stringify(error ?? null), {
      status: response.status,
      headers: response.headers,
    }),
  )
}

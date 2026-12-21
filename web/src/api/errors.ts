/** The API answered with an error. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    /** The API's own English explanation, if it gave one. */
    readonly detail: string | null,
    readonly requestId: string | null,
    readonly retryAfterSeconds: number | null = null,
  ) {
    super(`API error ${status}`)
    this.name = 'ApiError'
  }
}

/** The API could not be reached at all. */
export class NetworkError extends Error {
  constructor() {
    super('network error')
    this.name = 'NetworkError'
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  let detail: string | null = null
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
      detail = body.detail
    }
  } catch {
    // Not JSON, such as an error page from a proxy.
  }
  const retryAfter = Number(response.headers.get('Retry-After'))
  return new ApiError(
    response.status,
    detail,
    response.headers.get('X-Request-ID'),
    retryAfter > 0 ? retryAfter : null,
  )
}

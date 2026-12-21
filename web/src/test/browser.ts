/** Stand-ins for what tabs share, which jsdom does not have. */

/** Delivers to every other channel, like the real one, but without waiting. */
export class FakeChannel {
  static all = new Set<FakeChannel>()
  onmessage: ((event: MessageEvent) => void) | null = null

  constructor() {
    FakeChannel.all.add(this)
  }

  postMessage(data: unknown): void {
    for (const channel of FakeChannel.all) {
      if (channel !== this) channel.onmessage?.(new MessageEvent('message', { data }))
    }
  }
}

export function fakeLocks() {
  let last: Promise<unknown> = Promise.resolve()
  return {
    request<T>(_: string, work: () => Promise<T>): Promise<T> {
      const result = last.then(work)
      last = result.catch(() => undefined)
      return result
    },
  }
}

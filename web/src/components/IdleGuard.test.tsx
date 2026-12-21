import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { recordActivity } from '../auth/activity'
import { signOut } from '../auth/session'
import { IDLE_LIMIT_MS, IDLE_WARNING_MS } from '../config'
import { IdleGuard } from './IdleGuard'

vi.mock(import('../auth/session'), async (original) => ({ ...(await original()), signOut: vi.fn() }))

beforeEach(() => {
  vi.useFakeTimers()
  vi.mocked(signOut).mockReset().mockResolvedValue()
  recordActivity()
  render(<IdleGuard />)
})

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const warning = () => screen.queryByRole('alertdialog', { name: 'Still there?' })

it('warns, then logs out after 30 minutes', async () => {
  expect(IDLE_LIMIT_MS).toBe(30 * 60_000)
  await pass(IDLE_LIMIT_MS - IDLE_WARNING_MS - 1000)
  expect(warning()).toBeNull()
  await pass(1000)
  expect(warning()).toHaveTextContent('logged out in 60 seconds')
  expect(signOut).not.toHaveBeenCalled()
  await pass(IDLE_WARNING_MS)
  expect(signOut).toHaveBeenCalledWith('idle')
})

it('starts again after activity', async () => {
  await pass(IDLE_LIMIT_MS / 2)
  fireEvent.keyDown(window, { key: 'a' })
  await pass(IDLE_LIMIT_MS / 2 + 1000)
  expect(warning()).toBeNull()
  expect(signOut).not.toHaveBeenCalled()
})

it('needs an answer once the warning shows', async () => {
  await pass(IDLE_LIMIT_MS - IDLE_WARNING_MS)
  fireEvent.pointerMove(window)
  await pass(1000)
  expect(warning()).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Stay logged in' }))
  expect(warning()).toBeNull()
  await pass(IDLE_WARNING_MS * 2)
  expect(signOut).not.toHaveBeenCalled()
})

it('goes away when another tab is active', async () => {
  await pass(IDLE_LIMIT_MS - IDLE_WARNING_MS)
  expect(warning()).toBeInTheDocument()
  recordActivity() // storage is shared
  await pass(1000)
  expect(warning()).toBeNull()
})

it('does not let the touch that wakes a sleeping phone extend an expired session', () => {
  vi.setSystemTime(Date.now() + IDLE_LIMIT_MS + 1000) // timers do not run while asleep
  fireEvent.pointerDown(window)
  expect(signOut).toHaveBeenCalledWith('idle')
})

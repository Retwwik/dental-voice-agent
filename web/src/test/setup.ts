import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import '../i18n'
import { FakeChannel, fakeLocks } from './browser'

vi.stubGlobal('BroadcastChannel', FakeChannel)
// jsdom has no layout, and Radix asks for these.
Element.prototype.scrollIntoView = () => undefined
Element.prototype.hasPointerCapture = () => false

beforeEach(() => {
  localStorage.clear()
  Object.defineProperty(navigator, 'locks', { value: fakeLocks(), configurable: true })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

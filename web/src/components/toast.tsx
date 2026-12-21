import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

const Toast = createContext<(message: string) => void>(() => undefined)

export const useToast = () => useContext(Toast)

/** One short confirmation at a time, also read out by screen readers. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ message: string } | null>(null)
  const show = useCallback((message: string) => setToast({ message }), [])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), 5000)
    return () => clearTimeout(timer)
  }, [toast])
  return (
    <Toast value={show}>
      {children}
      <div
        role="status"
        className="pointer-events-none fixed inset-x-0 bottom-24 z-60 flex justify-center px-4 lg:bottom-6"
      >
        {toast && (
          <p className="rounded-lg bg-petrol px-4 py-3 text-sm font-semibold text-white shadow-lg">
            {toast.message}
          </p>
        )}
      </div>
    </Toast>
  )
}

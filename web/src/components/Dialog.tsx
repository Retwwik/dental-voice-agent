import { AlertDialog, Dialog } from 'radix-ui'
import { useState, type ReactNode } from 'react'
import type { ErrorTexts } from './errorText'
import { Button, ErrorNotice } from './ui'

const OVERLAY = 'fixed inset-0 z-40 bg-petrol/50'
// A sheet at the bottom of a phone, within reach of a thumb. A centred box on larger screens.
const CONTENT =
  'fixed inset-x-0 bottom-0 z-50 grid max-h-[90dvh] gap-4 overflow-y-auto rounded-t-2xl bg-white p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-xl sm:inset-auto sm:top-1/2 sm:left-1/2 sm:w-full sm:max-w-md sm:-translate-1/2 sm:rounded-2xl sm:pb-5'
const TITLE = 'text-lg font-bold'

/** Render it only while it is open, so that its state starts afresh each time. */
export function Modal({
  title,
  description,
  onClose,
  closeOnOutsideClick = true,
  children,
}: {
  title: string
  description?: string
  onClose: () => void
  closeOnOutsideClick?: boolean
  children: ReactNode
}) {
  const keepOpen = (event: Event) => {
    if (!closeOnOutsideClick) event.preventDefault()
  }
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className={OVERLAY} />
        <Dialog.Content
          className={CONTENT}
          onPointerDownOutside={keepOpen}
          onEscapeKeyDown={keepOpen}
          {...(description ? {} : { 'aria-describedby': undefined })}
        >
          <Dialog.Title className={TITLE}>{title}</Dialog.Title>
          {description && (
            <Dialog.Description className="text-muted">{description}</Dialog.Description>
          )}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

export function DialogButtons({ children }: { children: ReactNode }) {
  return <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">{children}</div>
}

/** Asks before doing something. Stays open, with the reason, if it fails. */
export function Confirm({
  title,
  body,
  action,
  busy,
  keep,
  danger = true,
  errorTexts,
  onConfirm,
  onClose,
}: {
  title: string
  body: string
  action: string
  busy: string
  keep: string
  danger?: boolean
  errorTexts?: ErrorTexts
  onConfirm: () => Promise<unknown>
  onClose: () => void
}) {
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function run() {
    setWorking(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (reason) {
      setError(reason)
      setWorking(false)
    }
  }

  return (
    <AlertDialog.Root open onOpenChange={(open) => !open && !working && onClose()}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className={OVERLAY} />
        <AlertDialog.Content className={CONTENT}>
          <AlertDialog.Title className={TITLE}>{title}</AlertDialog.Title>
          <AlertDialog.Description className="text-muted">{body}</AlertDialog.Description>
          {error !== null && <ErrorNotice error={error} {...(errorTexts && { texts: errorTexts })} />}
          <DialogButtons>
            <AlertDialog.Cancel asChild>
              <Button disabled={working}>{keep}</Button>
            </AlertDialog.Cancel>
            <Button look={danger ? 'danger' : 'primary'} disabled={working} onClick={() => void run()}>
              {working ? busy : action}
            </Button>
          </DialogButtons>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}


import {
  useEffect,
  useId,
  useRef,
  type ComponentProps,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
} from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import { useErrorText, type ErrorTexts } from './errorText'

const BUTTONS = {
  primary: 'bg-accent text-white hover:bg-petrol',
  secondary: 'border border-line bg-white text-ink hover:border-accent hover:text-accent',
  danger: 'bg-danger text-white hover:brightness-90',
  quiet: 'text-accent hover:bg-accent-soft',
  quietDanger: 'text-danger hover:bg-danger-soft',
}

export function buttonClass(look: keyof typeof BUTTONS = 'secondary'): string {
  return `inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${BUTTONS[look]}`
}

export function Button({
  look = 'secondary',
  className = '',
  ...props
}: ComponentProps<'button'> & { look?: keyof typeof BUTTONS }) {
  return <button type="button" className={`${buttonClass(look)} ${className}`} {...props} />
}

interface FieldProps {
  label: string
  hint?: string | undefined
  error?: string | null | undefined
}

function useField({ hint, error }: FieldProps) {
  const id = useId()
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')
  return { id, 'aria-describedby': described || undefined, 'aria-invalid': error ? true : undefined }
}

const CONTROL =
  'block min-h-11 w-full rounded-lg border border-line bg-white px-3 text-base text-ink aria-invalid:border-danger disabled:bg-page disabled:text-muted'

function Labelled({ id, label, hint, error, children }: FieldProps & { id: string; children: ReactNode }) {
  return (
    <div className="grid gap-1">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      {children}
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

export function TextField({ label, hint, error, ...props }: FieldProps & InputHTMLAttributes<HTMLInputElement>) {
  const field = useField({ label, hint, error })
  return (
    <Labelled id={field.id} label={label} hint={hint} error={error}>
      <input className={CONTROL} {...props} {...field} />
    </Labelled>
  )
}

export function SelectField({ label, hint, error, ...props }: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const field = useField({ label, hint, error })
  return (
    <Labelled id={field.id} label={label} hint={hint} error={error}>
      <select className={CONTROL} {...props} {...field} />
    </Labelled>
  )
}

/** Several checkboxes under one question. */
export function CheckboxGroup({
  label,
  error,
  options,
  selected,
  onChange,
}: {
  label: string
  error?: string | null
  options: { value: string; label: string }[]
  selected: string[]
  onChange: (selected: string[]) => void
}) {
  const id = useId()
  return (
    <fieldset aria-describedby={error ? id : undefined} className="grid gap-1">
      <legend className="mb-1 text-sm font-semibold">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="flex min-h-11 items-center gap-2 rounded-lg border border-line bg-white px-3 text-sm has-checked:border-accent has-checked:bg-accent-soft"
          >
            <input
              type="checkbox"
              className="size-4 accent-accent"
              checked={selected.includes(option.value)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? [...selected, option.value]
                    : selected.filter((value) => value !== option.value),
                )
              }
            />
            {option.label}
          </label>
        ))}
      </div>
      {error && (
        <p id={id} className="text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </fieldset>
  )
}

const TONES = {
  good: 'bg-accent-soft text-accent',
  hold: 'bg-hold-soft text-hold',
  plain: 'bg-page text-muted',
}

export function Badge({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={`shrink-0 rounded-md px-2 py-0.5 text-xs font-semibold ${TONES[tone]}`}>
      {children}
    </span>
  )
}

/** Sets the document title, and moves focus here so that screen readers notice the new page. */
export function PageTitle({ children, aside }: { children: string; aside?: ReactNode }) {
  const { t } = useTranslation()
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])
  useEffect(() => {
    document.title = `${children} · ${t('app.name')}`
  }, [children, t])
  return (
    <div className="mb-4 flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-bold tracking-tight">
        {children}
      </h1>
      {aside}
    </div>
  )
}

export function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl border border-line bg-white ${className}`}>{children}</div>
  )
}

export function Loading() {
  const { t } = useTranslation()
  return (
    <p role="status" className="flex items-center gap-3 py-8 text-muted">
      <span
        aria-hidden
        className="size-5 animate-spin rounded-full border-2 border-line border-t-accent"
      />
      {t('app.loading')}
    </p>
  )
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid justify-items-start gap-3 rounded-xl border border-dashed border-line px-4 py-6 text-muted">
      <p>{children}</p>
      {action}
    </div>
  )
}

/** An error, with the API's request ID if it is one that support would have to look into. */
export function ErrorNotice({
  error,
  texts,
  lead,
  onRetry,
}: {
  error: unknown
  texts?: ErrorTexts
  /** Shown instead of the error's own text. */
  lead?: string | null
  onRetry?: () => void
}) {
  const { t } = useTranslation()
  const { text, unexpected } = useErrorText()(error, texts)
  return (
    <div role="alert" className="grid justify-items-start gap-2 rounded-lg bg-danger-soft px-4 py-3 text-sm">
      <p className="font-medium text-danger">{lead ?? text}</p>
      {unexpected && error instanceof ApiError && error.requestId && (
        <p className="break-all text-muted">{t('errors.reference', { id: error.requestId })}</p>
      )}
      {onRetry && (
        <Button onClick={onRetry}>{t('common.retry')}</Button>
      )}
    </div>
  )
}

/** The three states of anything fetched. Keeps showing old data if fetching it again fails. */
export function Fetched<T>({
  query,
  children,
}: {
  query: { data: T | undefined; error: unknown; refetch: () => unknown }
  children: (data: T) => ReactNode
}) {
  const retry = () => void query.refetch()
  return (
    <>
      {query.error ? (
        <div className="mb-4">
          <ErrorNotice error={query.error} onRetry={retry} />
        </div>
      ) : null}
      {query.data !== undefined ? children(query.data) : query.error ? null : <Loading />}
    </>
  )
}

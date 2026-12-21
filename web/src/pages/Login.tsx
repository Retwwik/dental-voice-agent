import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import { signIn } from '../auth/session'
import { useSession } from '../auth/useSession'
import { Button, ErrorNotice, PageTitle, TextField } from '../components/ui'

export function Login() {
  const { t } = useTranslation()
  const session = useSession()
  const reason = session.status === 'signed-out' ? session.reason : null
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError(null)
    try {
      await signIn(String(form.get('email')), String(form.get('password')))
    } catch (failure) {
      setError(failure)
      setBusy(false)
    }
  }

  const minutes =
    error instanceof ApiError && error.retryAfterSeconds
      ? Math.ceil(error.retryAfterSeconds / 60)
      : null

  return (
    <main className="mx-auto grid min-h-dvh max-w-sm content-center px-5 py-10">
      <p className="mb-6 text-sm font-semibold text-accent">{t('app.name')}</p>
      <PageTitle>{t('login.title')}</PageTitle>
      <p className="mb-6 text-muted">{reason ? t(`login.${reason}`) : t('login.intro')}</p>
      <form onSubmit={(event) => void submit(event)} className="grid gap-4">
        <TextField
          label={t('login.email')}
          name="email"
          type="email"
          autoComplete="username"
          autoCapitalize="none"
          required
          maxLength={254}
        />
        <TextField
          label={t('login.password')}
          name="password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={1024}
        />
        {error !== null && (
          <ErrorNotice
            error={error}
            texts={{
              401: t('login.wrong'),
              403: t('login.refused'),
              ...(minutes && { 429: t('login.tooMany', { count: minutes }) }),
            }}
          />
        )}
        <Button type="submit" look="primary" disabled={busy}>
          {busy ? t('login.submitting') : t('login.submit')}
        </Button>
      </form>
    </main>
  )
}

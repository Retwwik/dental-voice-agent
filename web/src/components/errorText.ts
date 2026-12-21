import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, NetworkError } from '../api/errors'

/** What a status means for one particular action, when the general text would be too vague. */
export type ErrorTexts = Partial<Record<number, string>>

export function useErrorText() {
  const { t } = useTranslation()
  return useCallback(
    (error: unknown, texts: ErrorTexts = {}): { text: string; unexpected: boolean } => {
      const known = (text: string) => ({ text, unexpected: false })
      if (error instanceof NetworkError) return known(t('errors.network'))
      if (error instanceof ApiError) {
        const specific = texts[error.status]
        if (specific) return known(specific)
        if (error.status === 401) return known(t('errors.expired'))
        if (error.status === 403) return known(t('errors.forbidden'))
        if (error.status === 404) return known(t('errors.missing'))
        if (error.status === 409) return known(t('errors.conflict'))
        if (error.status === 429) return known(t('errors.tooMany'))
        // The forms check their input, so the reference is worth having here too.
        if (error.status === 422) return { text: t('errors.invalid'), unexpected: true }
      }
      return { text: t('errors.unexpected'), unexpected: true }
    },
    [t],
  )
}

import i18next from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'

// To add a language, translate locales/en.json, add it here and choose `lng` from the user.
void i18next.use(initReactI18next).init({
  lng: 'en',
  fallbackLng: 'en',
  resources: { en: { translation: en } },
  interpolation: { escapeValue: false }, // React escapes
})

/** For dates and times. Indian English, for the 12-hour clock and day-first dates. */
export const LOCALE = 'en-IN'

export default i18next

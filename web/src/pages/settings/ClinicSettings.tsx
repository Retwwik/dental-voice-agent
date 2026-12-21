import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../../api/client'
import { useChange, useClinic, useClinicPath, type Clinic } from '../../api/queries'
import type { components } from '../../api/schema'
import { useUser } from '../../auth/useSession'
import { useToast } from '../../components/toast'
import {
  Button,
  CheckboxGroup,
  ErrorNotice,
  Fetched,
  Panel,
  SelectField,
  TextField,
} from '../../components/ui'
import { LOCALE } from '../../i18n'

const LANGUAGES = ['en', 'hi', 'bn', 'gu', 'kn', 'ml', 'mr', 'or', 'pa', 'ta', 'te', 'ur']

function languageName(code: string): string {
  return new Intl.DisplayNames(LOCALE, { type: 'language' }).of(code) ?? code
}

/** Browsers still list India under its old name. */
function timezones(current: string): string[] {
  const names = Intl.supportedValuesOf('timeZone').filter((name) => name !== 'Asia/Calcutta')
  return [...new Set([...names, 'Asia/Kolkata', 'UTC', current])].sort()
}

export function ClinicSettings() {
  const clinic = useClinic()
  const owner = useUser().role === 'owner'
  return (
    <Fetched query={clinic}>
      {(data) => (owner ? <ClinicForm clinic={data} /> : <ClinicDetails clinic={data} />)}
    </Fetched>
  )
}

function ClinicDetails({ clinic }: { clinic: Clinic }) {
  const { t } = useTranslation()
  const rows = [
    [t('clinic.name'), clinic.name],
    [t('clinic.agentName'), clinic.agent_name],
    [t('clinic.languages'), clinic.languages.map(languageName).join(', ')],
    [t('clinic.timezone'), clinic.timezone],
    [t('clinic.window'), t('clinic.weeks', { count: clinic.slot_window_weeks })],
  ]
  return (
    <>
      <p className="mb-4 text-muted">{t('clinic.readOnly')}</p>
      <Panel>
        <dl className="divide-y divide-line">
          {rows.map(([name, value]) => (
            <div key={name} className="grid gap-x-4 px-4 py-3 sm:grid-cols-2">
              <dt className="text-sm text-muted">{name}</dt>
              <dd className="font-semibold break-words">{value}</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </>
  )
}

function ClinicForm({ clinic }: { clinic: Clinic }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const [languages, setLanguages] = useState(clinic.languages)
  const [languageProblem, setLanguageProblem] = useState<string | null>(null)
  const save = useChange(
    (body: components['schemas']['ClinicUpdate']) =>
      read(api.PATCH('/clinics/{clinic_id}', { params: { path }, body })),
    ['clinic', 'schedule', 'bookings'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setLanguageProblem(languages.length ? null : t('clinic.pickLanguage'))
    if (!languages.length) return
    save.mutate(
      {
        name: String(form.get('name')),
        agent_name: String(form.get('agent')),
        languages,
        timezone: String(form.get('timezone')),
        slot_window_weeks: Number(form.get('window')),
      },
      { onSuccess: () => toast(t('common.saved')) },
    )
  }

  return (
    <form onSubmit={submit} className="grid gap-5">
      <TextField
        label={t('clinic.name')}
        name="name"
        defaultValue={clinic.name}
        maxLength={120}
        required
      />
      <TextField
        label={t('clinic.agentName')}
        hint={t('clinic.agentHint')}
        name="agent"
        defaultValue={clinic.agent_name}
        maxLength={120}
        required
      />
      <CheckboxGroup
        label={t('clinic.languages')}
        error={languageProblem}
        selected={languages}
        onChange={setLanguages}
        options={[...new Set([...LANGUAGES, ...clinic.languages])].map((code) => ({
          value: code,
          label: languageName(code),
        }))}
      />
      <SelectField
        label={t('clinic.timezone')}
        hint={t('clinic.timezoneHint')}
        name="timezone"
        defaultValue={clinic.timezone}
      >
        {timezones(clinic.timezone).map((name) => (
          <option key={name}>{name}</option>
        ))}
      </SelectField>
      <TextField
        label={t('clinic.window')}
        hint={t('clinic.windowHint')}
        name="window"
        type="number"
        inputMode="numeric"
        min={1}
        max={26}
        defaultValue={clinic.slot_window_weeks}
        required
      />
      {save.error && (
        <ErrorNotice error={save.error} texts={{ 409: t('clinic.timezoneConflict') }} />
      )}
      <Button type="submit" look="primary" className="justify-self-start" disabled={save.isPending}>
        {save.isPending ? t('common.saving') : t('common.save')}
      </Button>
    </form>
  )
}

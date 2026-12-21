import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../api/client'
import { useChange, useClinicPath, useRules, type Rule } from '../api/queries'
import { Confirm, DialogButtons, Modal } from '../components/Dialog'
import { useErrorText } from '../components/errorText'
import { useToast } from '../components/toast'
import {
  Button,
  CheckboxGroup,
  Empty,
  ErrorNotice,
  Fetched,
  Panel,
  SelectField,
  TextField,
} from '../components/ui'
import { LOCALE } from '../i18n'
import { formatClock, weekdayName } from '../lib/dates'
import { groupBy } from '../lib/groupBy'
import { useScheduleContext } from './Schedule'

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]
const RULE = '/clinics/{clinic_id}/doctors/{doctor_id}/rules/{rule_id}'

type Open = { kind: 'add' } | { kind: 'edit' | 'delete'; rule: Rule } | null

interface Hours {
  start_time: string
  end_time: string
  slot_minutes: number
}

function describe(rule: Rule) {
  return {
    day: weekdayName(rule.weekday, LOCALE),
    start: formatClock(rule.start_time, LOCALE),
    end: formatClock(rule.end_time, LOCALE),
  }
}

export function Rules() {
  const { t } = useTranslation()
  const { clinic, doctor } = useScheduleContext()
  const rules = useRules(doctor.id)
  const [open, setOpen] = useState<Open>(null)
  const close = () => setOpen(null)
  return (
    <div className="max-w-2xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted">{t('rules.intro', { count: clinic.slot_window_weeks })}</p>
        <Button look="primary" onClick={() => setOpen({ kind: 'add' })}>
          {t('rules.add')}
        </Button>
      </div>
      <Fetched query={rules}>
        {(found) =>
          found.length === 0 ? (
            <Empty>{t('rules.empty')}</Empty>
          ) : (
            <Panel className="divide-y divide-line">
              {groupBy(found, (rule) => rule.weekday).map(([weekday, own]) => (
                <section key={weekday} aria-labelledby={`weekday-${weekday}`} className="px-4 py-3">
                  <h2 id={`weekday-${weekday}`} className="font-bold">
                    {weekdayName(weekday, LOCALE)}
                  </h2>
                  <ul>
                    {own.map((rule) => {
                      const text = describe(rule)
                      return (
                        <li
                          key={rule.id}
                          className="flex flex-wrap items-center justify-between gap-x-3"
                        >
                          <p className="tabular-nums">
                            {text.start} – {text.end}
                            <span className="block text-sm text-muted">
                              {t('rules.slotLength', { count: rule.slot_minutes })}
                            </span>
                          </p>
                          <div className="-mr-2 flex">
                            <Button
                              look="quiet"
                              className="px-3!"
                              aria-label={t('rules.edit', text)}
                              onClick={() => setOpen({ kind: 'edit', rule })}
                            >
                              {t('rules.editShort')}
                            </Button>
                            <Button
                              look="quietDanger"
                              className="px-3!"
                              aria-label={t('rules.delete', text)}
                              onClick={() => setOpen({ kind: 'delete', rule })}
                            >
                              {t('common.delete')}
                            </Button>
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                </section>
              ))}
            </Panel>
          )
        }
      </Fetched>
      {open?.kind === 'add' && <AddRules doctorId={doctor.id} onClose={close} />}
      {open?.kind === 'edit' && <EditRule rule={open.rule} onClose={close} />}
      {open?.kind === 'delete' && <DeleteRule rule={open.rule} onClose={close} />}
    </div>
  )
}

/** Null if the hours are the wrong way round. */
function readHours(form: FormData): Hours | null {
  const hours = {
    start_time: String(form.get('start')),
    end_time: String(form.get('end')),
    slot_minutes: Number(form.get('minutes')),
  }
  return hours.end_time > hours.start_time ? hours : null
}

function HoursFields({ rule, problem }: { rule?: Rule; problem: string | null }) {
  const { t } = useTranslation()
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <TextField
          label={t('rules.start')}
          name="start"
          type="time"
          defaultValue={rule?.start_time.slice(0, 5) ?? '09:00'}
          required
        />
        <TextField
          label={t('rules.end')}
          name="end"
          type="time"
          defaultValue={rule?.end_time.slice(0, 5) ?? '13:00'}
          required
          error={problem}
        />
      </div>
      <TextField
        label={t('rules.minutes')}
        name="minutes"
        type="number"
        inputMode="numeric"
        min={5}
        max={480}
        defaultValue={rule?.slot_minutes ?? 30}
        required
      />
    </>
  )
}

/** The API takes one day at a time, so this sends one request per day and reports what failed. */
function AddRules({ doctorId, onClose }: { doctorId: string; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const errorText = useErrorText()
  const path = { ...useClinicPath(), doctor_id: doctorId }
  const [days, setDays] = useState<string[]>([])
  const [daysProblem, setDaysProblem] = useState<string | null>(null)
  const [timeProblem, setTimeProblem] = useState<string | null>(null)
  const [failure, setFailure] = useState<{ error: unknown; partial: string | null } | null>(null)

  const add = useChange(
    async (hours: Hours) => {
      const failed: string[] = []
      let error: unknown = null
      for (const day of [...days].sort()) {
        try {
          await read(
            api.POST('/clinics/{clinic_id}/doctors/{doctor_id}/rules', {
              params: { path },
              body: { weekday: Number(day), ...hours },
            }),
          )
        } catch (reason) {
          failed.push(day)
          error = reason
        }
      }
      return { failed, error, some: failed.length < days.length }
    },
    ['rules', 'schedule'],
  )

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const hours = readHours(new FormData(event.currentTarget))
    setDaysProblem(days.length ? null : t('rules.pickDay'))
    setTimeProblem(hours ? null : t('rules.order'))
    setFailure(null)
    if (!hours || !days.length) return
    const { failed, error, some } = await add.mutateAsync(hours)
    if (failed.length === 0) {
      toast(t('rules.saved'))
      onClose()
      return
    }
    // Leave only the failed days ticked, so that trying again does not repeat the others.
    setDays(failed)
    const names = failed.map((day) => weekdayName(Number(day), LOCALE)).join(', ')
    setFailure({
      error,
      partial: some ? t('rules.partial', { days: names, reason: errorText(error).text }) : null,
    })
  }

  return (
    <Modal title={t('rules.addTitle')} onClose={onClose}>
      <form onSubmit={(event) => void submit(event)} className="grid gap-4">
        <CheckboxGroup
          label={t('rules.days')}
          error={daysProblem}
          selected={days}
          onChange={setDays}
          options={WEEKDAYS.map((day) => ({
            value: String(day),
            label: weekdayName(day, LOCALE, 'short'),
          }))}
        />
        <HoursFields problem={timeProblem} />
        {failure && <ErrorNotice error={failure.error} lead={failure.partial} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={add.isPending}>
            {add.isPending ? t('common.saving') : t('rules.add')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

function useRulePath(rule: Rule) {
  return { ...useClinicPath(), doctor_id: rule.doctor_id, rule_id: rule.id }
}

function EditRule({ rule, onClose }: { rule: Rule; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useRulePath(rule)
  const [timeProblem, setTimeProblem] = useState<string | null>(null)
  const save = useChange(
    (body: Hours & { weekday: number }) => read(api.PATCH(RULE, { params: { path }, body })),
    ['rules', 'schedule'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const hours = readHours(form)
    setTimeProblem(hours ? null : t('rules.order'))
    if (!hours) return
    save.mutate(
      { weekday: Number(form.get('weekday')), ...hours },
      {
        onSuccess: () => {
          toast(t('rules.saved'))
          onClose()
        },
      },
    )
  }

  return (
    <Modal title={t('rules.editTitle')} description={t('rules.warning')} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-4">
        <SelectField label={t('rules.day')} name="weekday" defaultValue={rule.weekday}>
          {WEEKDAYS.map((day) => (
            <option key={day} value={day}>
              {weekdayName(day, LOCALE)}
            </option>
          ))}
        </SelectField>
        <HoursFields rule={rule} problem={timeProblem} />
        {save.error && <ErrorNotice error={save.error} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={save.isPending}>
            {save.isPending ? t('common.saving') : t('common.save')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

function DeleteRule({ rule, onClose }: { rule: Rule; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useRulePath(rule)
  const remove = useChange(
    () => read(api.DELETE(RULE, { params: { path } })),
    ['rules', 'schedule'],
  )
  return (
    <Confirm
      title={t('rules.deleteTitle')}
      body={t('rules.deleteBody', describe(rule))}
      action={t('common.delete')}
      busy={t('rules.deleting')}
      keep={t('rules.keep')}
      onClose={onClose}
      onConfirm={async () => {
        await remove.mutateAsync()
        toast(t('rules.deleted'))
      }}
    />
  )
}

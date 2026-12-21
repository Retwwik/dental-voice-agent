import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../../api/client'
import { useChange, useClinic, useClinicPath, useStaff, type StaffUser } from '../../api/queries'
import type { components } from '../../api/schema'
import { useUser } from '../../auth/useSession'
import { Confirm, DialogButtons, Modal } from '../../components/Dialog'
import { useToast } from '../../components/toast'
import {
  Badge,
  Button,
  ErrorNotice,
  Fetched,
  Panel,
  SelectField,
  TextField,
} from '../../components/ui'

const USER = '/clinics/{clinic_id}/users/{user_id}'
type Open = { kind: 'add' } | { kind: 'deactivate' | 'delete'; user: StaffUser } | null

export function Users() {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const self = useUser().id
  const users = useStaff()
  const clinic = useClinic()
  const [open, setOpen] = useState<Open>(null)
  const close = () => setOpen(null)
  const setActive = useChange(
    ({ user, active }: { user: StaffUser; active: boolean }) =>
      read(
        api.PATCH(USER, {
          params: { path: { ...path, user_id: user.id } },
          body: { is_active: active },
        }),
      ),
    ['users'],
  )
  const remove = useChange(
    (user: StaffUser) =>
      read(api.DELETE(USER, { params: { path: { ...path, user_id: user.id } } })),
    ['users'],
  )

  function describe(user: StaffUser): string {
    const parts = [user.role === 'owner' ? t('users.owner') : t('users.staff')]
    const doctor = clinic.data?.doctors.find((one) => one.id === user.doctor_id)
    if (doctor) parts.push(doctor.name)
    if (user.id === self) parts.push(t('users.you'))
    return parts.join(' · ')
  }

  return (
    <>
      <div className="mb-4">
        <Button look="primary" onClick={() => setOpen({ kind: 'add' })}>
          {t('users.add')}
        </Button>
      </div>
      {setActive.error && open === null && (
        <div className="mb-4">
          <ErrorNotice error={setActive.error} />
        </div>
      )}
      <Fetched query={users}>
        {(found) => (
          <Panel>
            <ul className="divide-y divide-line">
              {found.map((user) => (
                <li key={user.id} className="px-4 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <p className="min-w-0 font-semibold break-all">{user.email}</p>
                    <Badge tone={user.is_active ? 'good' : 'plain'}>
                      {user.is_active ? t('users.active') : t('users.inactive')}
                    </Badge>
                  </div>
                  <p className="text-sm text-muted">{describe(user)}</p>
                  {user.role === 'staff' && (
                    <div className="-ml-3 flex flex-wrap">
                      {user.is_active ? (
                        <Button
                          look="quiet"
                          className="px-3!"
                          aria-label={t('users.deactivateNamed', { email: user.email })}
                          onClick={() => setOpen({ kind: 'deactivate', user })}
                        >
                          {t('users.deactivate')}
                        </Button>
                      ) : (
                        <Button
                          look="quiet"
                          className="px-3!"
                          disabled={setActive.isPending}
                          aria-label={t('users.reactivateNamed', { email: user.email })}
                          onClick={() =>
                            setActive.mutate(
                              { user, active: true },
                              { onSuccess: () => toast(t('users.reactivated')) },
                            )
                          }
                        >
                          {t('users.reactivate')}
                        </Button>
                      )}
                      <Button
                        look="quietDanger"
                        className="px-3!"
                        aria-label={t('users.deleteNamed', { email: user.email })}
                        onClick={() => setOpen({ kind: 'delete', user })}
                      >
                        {t('common.delete')}
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </Fetched>
      {open?.kind === 'add' && <AddStaff doctors={clinic.data?.doctors ?? []} onClose={close} />}
      {open?.kind === 'deactivate' && (
        <Confirm
          title={t('users.deactivateTitle', { email: open.user.email })}
          body={t('users.deactivateBody')}
          action={t('users.deactivate')}
          busy={t('users.deactivating')}
          keep={t('users.keep')}
          onClose={close}
          onConfirm={async () => {
            await setActive.mutateAsync({ user: open.user, active: false })
            toast(t('users.deactivated'))
          }}
        />
      )}
      {open?.kind === 'delete' && (
        <Confirm
          title={t('users.deleteTitle', { email: open.user.email })}
          body={t('users.deleteBody')}
          action={t('common.delete')}
          busy={t('users.deleting')}
          keep={t('users.keep')}
          onClose={close}
          onConfirm={async () => {
            await remove.mutateAsync(open.user)
            toast(t('users.deleted'))
          }}
        />
      )}
    </>
  )
}

function AddStaff({
  doctors,
  onClose,
}: {
  doctors: { id: string; name: string }[]
  onClose: () => void
}) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const [visible, setVisible] = useState(false)
  const add = useChange(
    (body: components['schemas']['StaffCreate']) =>
      read(api.POST('/clinics/{clinic_id}/users', { params: { path }, body })),
    ['users'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    add.mutate(
      {
        email: String(form.get('email')),
        password: String(form.get('password')),
        doctor_id: String(form.get('doctor')) || null,
      },
      {
        onSuccess: () => {
          toast(t('users.added'))
          onClose()
        },
      },
    )
  }

  return (
    <Modal title={t('users.addTitle')} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-4">
        <TextField
          label={t('users.email')}
          name="email"
          type="email"
          autoComplete="off"
          autoCapitalize="none"
          maxLength={254}
          required
        />
        <div>
          <TextField
            label={t('users.password')}
            hint={t('users.passwordHint')}
            name="password"
            type={visible ? 'text' : 'password'}
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            required
          />
          <label className="flex min-h-11 items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-accent"
              checked={visible}
              onChange={(event) => setVisible(event.target.checked)}
            />
            {t('users.showPassword')}
          </label>
        </div>
        <SelectField label={t('users.doctor')} name="doctor" defaultValue="">
          <option value="">{t('users.noDoctor')}</option>
          {doctors.map((doctor) => (
            <option key={doctor.id} value={doctor.id}>
              {doctor.name}
            </option>
          ))}
        </SelectField>
        {add.error && <ErrorNotice error={add.error} texts={{ 409: t('users.taken') }} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={add.isPending}>
            {add.isPending ? t('common.saving') : t('users.add')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

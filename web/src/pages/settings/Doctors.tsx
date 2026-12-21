import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../../api/client'
import { useChange, useClinic, useClinicPath, type Clinic } from '../../api/queries'
import { useUser } from '../../auth/useSession'
import { Confirm, DialogButtons, Modal } from '../../components/Dialog'
import { useToast } from '../../components/toast'
import { Button, Empty, ErrorNotice, Fetched, Panel, TextField } from '../../components/ui'

type Doctor = Clinic['doctors'][number]
type Open = { kind: 'add' } | { kind: 'rename' | 'delete'; doctor: Doctor } | null

const DOCTOR = '/clinics/{clinic_id}/doctors/{doctor_id}'

export function Doctors() {
  const { t } = useTranslation()
  const clinic = useClinic()
  const owner = useUser().role === 'owner'
  const [open, setOpen] = useState<Open>(null)
  const close = () => setOpen(null)
  return (
    <>
      {owner ? (
        <div className="mb-4">
          <Button look="primary" onClick={() => setOpen({ kind: 'add' })}>
            {t('doctors.add')}
          </Button>
        </div>
      ) : (
        <p className="mb-4 text-muted">{t('doctors.readOnly')}</p>
      )}
      <Fetched query={clinic}>
        {({ doctors }) =>
          doctors.length === 0 ? (
            <Empty>{t('doctors.empty')}</Empty>
          ) : (
            <Panel>
              <ul className="divide-y divide-line">
                {doctors.map((doctor) => (
                  <li
                    key={doctor.id}
                    className="flex flex-wrap items-center justify-between gap-x-3 px-4 py-2"
                  >
                    <p className="min-w-0 font-semibold break-words">{doctor.name}</p>
                    {owner && (
                      <div className="-mr-2 flex">
                        <Button
                          look="quiet"
                          className="px-3!"
                          aria-label={t('doctors.renameNamed', { name: doctor.name })}
                          onClick={() => setOpen({ kind: 'rename', doctor })}
                        >
                          {t('doctors.rename')}
                        </Button>
                        <Button
                          look="quietDanger"
                          className="px-3!"
                          aria-label={t('doctors.deleteNamed', { name: doctor.name })}
                          onClick={() => setOpen({ kind: 'delete', doctor })}
                        >
                          {t('common.delete')}
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </Panel>
          )
        }
      </Fetched>
      {open?.kind === 'add' && <DoctorForm onClose={close} />}
      {open?.kind === 'rename' && <DoctorForm doctor={open.doctor} onClose={close} />}
      {open?.kind === 'delete' && <DeleteDoctor doctor={open.doctor} onClose={close} />}
    </>
  )
}

function DoctorForm({ doctor, onClose }: { doctor?: Doctor; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const save = useChange(
    (name: string) => {
      const body = { name }
      if (!doctor) return read(api.POST('/clinics/{clinic_id}/doctors', { params: { path }, body }))
      const params = { path: { ...path, doctor_id: doctor.id } }
      return read(api.PATCH(DOCTOR, { params, body }))
    },
    ['clinic'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    save.mutate(String(new FormData(event.currentTarget).get('name')), {
      onSuccess: () => {
        toast(doctor ? t('common.saved') : t('doctors.added'))
        onClose()
      },
    })
  }

  return (
    <Modal title={doctor ? t('doctors.editTitle') : t('doctors.addTitle')} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-4">
        <TextField
          label={t('doctors.name')}
          name="name"
          defaultValue={doctor?.name}
          maxLength={120}
          autoComplete="off"
          required
        />
        {save.error && <ErrorNotice error={save.error} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={save.isPending}>
            {save.isPending ? t('common.saving') : doctor ? t('common.save') : t('doctors.add')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

function DeleteDoctor({ doctor, onClose }: { doctor: Doctor; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const path = { ...useClinicPath(), doctor_id: doctor.id }
  const remove = useChange(
    () => read(api.DELETE(DOCTOR, { params: { path } })),
    ['clinic', 'users'],
  )
  return (
    <Confirm
      title={t('doctors.deleteTitle', { name: doctor.name })}
      body={t('doctors.deleteBody')}
      action={t('common.delete')}
      busy={t('doctors.deleting')}
      keep={t('doctors.keep')}
      errorTexts={{ 409: t('doctors.history') }}
      onClose={onClose}
      onConfirm={async () => {
        await remove.mutateAsync()
        toast(t('doctors.deleted'))
      }}
    />
  )
}

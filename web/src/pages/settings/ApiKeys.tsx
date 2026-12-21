import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, read } from '../../api/client'
import { useApiKeys, useChange, useClinic, useClinicPath, type ApiKey } from '../../api/queries'
import { Confirm, DialogButtons, Modal } from '../../components/Dialog'
import { useToast } from '../../components/toast'
import { Badge, Button, Empty, ErrorNotice, Fetched, Panel, TextField } from '../../components/ui'
import { LOCALE } from '../../i18n'
import { formatDateTime } from '../../lib/dates'

export function ApiKeys() {
  const { t } = useTranslation()
  const toast = useToast()
  const path = useClinicPath()
  const keys = useApiKeys()
  const timezone = useClinic().data?.timezone ?? 'UTC'
  const [adding, setAdding] = useState(false)
  const [revoking, setRevoking] = useState<ApiKey | null>(null)
  const revoke = useChange(
    (key: ApiKey) =>
      read(
        api.POST('/clinics/{clinic_id}/api-keys/{key_id}/revoke', {
          params: { path: { ...path, key_id: key.id } },
        }),
      ),
    ['api-keys'],
  )
  const when = (instant: string) => formatDateTime(instant, timezone, LOCALE)

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted">{t('keys.intro')}</p>
        <Button look="primary" onClick={() => setAdding(true)}>
          {t('keys.add')}
        </Button>
      </div>
      <Fetched query={keys}>
        {(found) =>
          found.length === 0 ? (
            <Empty>{t('keys.empty')}</Empty>
          ) : (
            <Panel>
              <ul className="divide-y divide-line">
                {found.map((key) => (
                  <li key={key.id} className="px-4 py-3">
                    <div className="flex items-start justify-between gap-3">
                      <p className="min-w-0 font-semibold break-words">{key.name}</p>
                      <Badge tone={key.revoked_at ? 'plain' : 'good'}>
                        {key.revoked_at ? t('keys.revoked') : t('keys.active')}
                      </Badge>
                    </div>
                    <p className="text-sm text-muted">
                      {t('keys.created', { date: when(key.created_at) })}
                      {' · '}
                      {key.last_used_at
                        ? t('keys.lastUsed', { date: when(key.last_used_at) })
                        : t('keys.neverUsed')}
                    </p>
                    {!key.revoked_at && (
                      <Button
                        look="quietDanger"
                        className="-ml-3 px-3!"
                        aria-label={t('keys.revokeNamed', { name: key.name })}
                        onClick={() => setRevoking(key)}
                      >
                        {t('keys.revoke')}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Panel>
          )
        }
      </Fetched>
      {adding && <CreateKey onClose={() => setAdding(false)} />}
      {revoking && (
        <Confirm
          title={t('keys.revokeTitle', { name: revoking.name })}
          body={t('keys.revokeBody')}
          action={t('keys.revoke')}
          busy={t('keys.revoking')}
          keep={t('keys.keep')}
          onClose={() => setRevoking(null)}
          onConfirm={async () => {
            await revoke.mutateAsync(revoking)
            toast(t('keys.revokedDone'))
          }}
        />
      )}
    </>
  )
}

/** The key is only ever held by this component's request, and is dropped once it closes. */
function CreateKey({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const path = useClinicPath()
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null)
  const create = useChange(
    (name: string) =>
      read(api.POST('/clinics/{clinic_id}/api-keys', { params: { path }, body: { name } })),
    ['api-keys'],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    create.mutate(String(new FormData(event.currentTarget).get('name')))
  }

  if (create.data) {
    const { key } = create.data
    const copy = () =>
      navigator.clipboard.writeText(key).then(
        () => setCopied('yes'),
        () => setCopied('failed'),
      )
    return (
      // It cannot be shown again, so a stray tap must not close it.
      <Modal
        title={t('keys.createdTitle')}
        description={t('keys.once')}
        onClose={onClose}
        closeOnOutsideClick={false}
      >
        <TextField
          label={t('keys.key')}
          readOnly
          value={key}
          autoComplete="off"
          onFocus={(event) => event.target.select()}
        />
        <p role="status" className="text-sm font-semibold text-accent">
          {copied === 'yes' && t('keys.copied')}
          {copied === 'failed' && t('keys.copyFailed')}
        </p>
        <DialogButtons>
          <Button onClick={onClose}>{t('keys.done')}</Button>
          <Button look="primary" onClick={() => void copy()}>
            {t('keys.copy')}
          </Button>
        </DialogButtons>
      </Modal>
    )
  }

  return (
    <Modal title={t('keys.addTitle')} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-4">
        <TextField
          label={t('keys.name')}
          hint={t('keys.nameHint')}
          name="name"
          maxLength={120}
          autoComplete="off"
          required
        />
        {create.error && <ErrorNotice error={create.error} />}
        <DialogButtons>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" look="primary" disabled={create.isPending}>
            {create.isPending ? t('keys.creating') : t('keys.add')}
          </Button>
        </DialogButtons>
      </form>
    </Modal>
  )
}

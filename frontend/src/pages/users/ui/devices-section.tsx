import { useState } from 'react'

import { useDevicesQuery, useSetDeviceOwnerMutation } from '@/entities/user'
import type { Device, UserAccount } from '@/entities/user'
import { Button, Label, ListBox, Select, Spinner, StatusPill } from '@/shared/ui'

const DATE_TIME = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

/** Сначала телефоны, которые ждут закрепления, в конце — отозванные. */
function order(device: Device): number {
  if (device.revoked_at) return 2
  return device.owner ? 1 : 0
}

function ownerPill(device: Device) {
  if (device.revoked_at) return <StatusPill tone="neutral">Отозван</StatusPill>
  if (!device.owner) return <StatusPill tone="warning">Без владельца</StatusPill>
  return <StatusPill tone="success">Закреплён</StatusPill>
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-1.5">
      <dt className="shrink-0 text-muted">{label}:</dt>
      <dd className="min-w-0 break-words text-foreground">{value}</dd>
    </div>
  )
}

/** Телефон: по чему его узнать и за кем он закреплён. Можно сменить или снять владельца. */
function DeviceRow({ device, geologists }: { device: Device; geologists: UserAccount[] }) {
  const [picked, setPicked] = useState('')
  const setOwner = useSetDeviceOwnerMutation()

  const owner = device.owner
  const target = picked || owner?.id || ''
  const changed = !!target && target !== owner?.id

  function save(userId: string | null) {
    setOwner.mutate({ deviceId: device.id, userId }, { onSuccess: () => setPicked('') })
  }

  return (
    <li className="flex flex-col gap-3 p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="font-medium text-foreground">
            {device.model ? `${device.model} · ${device.label}` : device.label}
          </div>
          <div className="break-all font-mono text-xs text-muted">{device.id}</div>
        </div>
        {ownerPill(device)}
      </div>
      <dl className="flex flex-col gap-1 text-[13px]">
        <Fact
          label="Владелец"
          value={owner ? `@${owner.login}${owner.is_active ? '' : ' (учётка отключена)'}` : 'нет'}
        />
        <Fact
          label="Последний обмен"
          value={
            device.last_exchange_at
              ? DATE_TIME.format(new Date(device.last_exchange_at))
              : 'ещё не было'
          }
        />
        <Fact label="Проекты" value={device.projects.map((p) => p.name).join(', ') || 'нет'} />
        <Fact label="Исполнители с него" value={device.executors.join(', ') || 'нет'} />
      </dl>
      <div className="flex flex-wrap items-end gap-2">
        {device.revoked_at ? null : (
          <>
            <div className="min-w-[200px] max-w-sm flex-1">
              <Select
                selectedKey={target || null}
                onSelectionChange={(k) => setPicked(k ? String(k) : '')}
                isDisabled={geologists.length === 0}
                placeholder={geologists.length === 0 ? 'Нет учёток геологов' : 'Выберите геолога'}
              >
                <Label>Закрепить за геологом</Label>
                <Select.Trigger>
                  <Select.Value />
                  <Select.Indicator />
                </Select.Trigger>
                <Select.Popover>
                  <ListBox>
                    {geologists.map((u) => (
                      <ListBox.Item key={u.id} id={u.id} textValue={`@${u.login}`}>
                        @{u.login}
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                    ))}
                  </ListBox>
                </Select.Popover>
              </Select>
            </div>
            <Button isDisabled={!changed || setOwner.isPending} onPress={() => save(target)}>
              {setOwner.isPending ? <Spinner size="sm" color="current" /> : null}
              {owner ? 'Сменить' : 'Закрепить'}
            </Button>
          </>
        )}
        {owner ? (
          <Button
            variant="secondary"
            isDisabled={setOwner.isPending}
            onPress={() => save(null)}
          >
            Снять
          </Button>
        ) : null}
      </div>
      {setOwner.isError ? <p className="text-sm text-danger">{setOwner.error.message}</p> : null}
    </li>
  )
}

/** Телефоны сервера и их закрепление за геологами. Только на странице старшего геолога. */
export function DevicesSection({ geologists }: { geologists: UserAccount[] }) {
  const { data, isPending, isError, error, refetch, isFetching } = useDevicesQuery()

  const devices = [...(data ?? [])].sort((a, b) => order(a) - order(b))
  const unowned = devices.filter((d) => order(d) === 0).length

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
          Телефоны{data ? ` · ${data.length}` : ''}
        </h2>
        {unowned > 0 ? <StatusPill tone="warning">Без владельца: {unowned}</StatusPill> : null}
      </div>
      <p className="-mt-1 text-[13px] text-muted">
        Закрепите телефон за геологом — он сможет сам разбирать новых исполнителей из проектов
        этого телефона. Идентификатор показан и на самом телефоне, на экране проектов сервера.
      </p>
      {isPending ? (
        <div className="flex justify-center py-6">
          <Spinner size="sm" color="accent" />
        </div>
      ) : isError ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-danger">{error.message}</p>
          <Button
            size="sm"
            variant="secondary"
            onPress={() => refetch()}
            isDisabled={isFetching}
          >
            Повторить
          </Button>
        </div>
      ) : devices.length === 0 ? (
        <p className="px-1 py-4 text-sm text-muted">
          Телефонов пока нет. Они появятся после первого обмена с сервером.
        </p>
      ) : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">
          {devices.map((d) => (
            <DeviceRow key={d.id} device={d} geologists={geologists} />
          ))}
        </ul>
      )}
    </section>
  )
}

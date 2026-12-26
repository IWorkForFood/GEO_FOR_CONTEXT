import { useState } from 'react'

import { useEmployeesQuery } from '@/entities/employee'
import type { Employee } from '@/entities/employee'
import { Alert, Button, Icon, Input, Spinner, StatusPill, TextField } from '@/shared/ui'

import type { PendingExecutor, Resolution, useResolveExecutorMutation } from '../model/queries'

type ResolveMutation = ReturnType<typeof useResolveExecutorMutation>

/** Должность и доступные пользователю проекты: по ним различают тёзок. */
function describe(e: Employee): string {
  const projects = e.projects.map((p) => p.name).join(', ')
  return `${e.position ?? 'должность не указана'} · ${projects || 'нет в доступных вам проектах'}`
}

/** Выбор исполнителя из общего списка: поиск, совпавшие по ФИО — первыми. */
function MergeForm({
  person,
  isBusy,
  onMerge,
  onCancel,
}: {
  person: PendingExecutor
  isBusy: boolean
  onMerge: (targetId: string) => void
  onCancel: () => void
}) {
  const roster = useEmployeesQuery()
  const [query, setQuery] = useState('')
  const [targetId, setTargetId] = useState<string | null>(null)

  const sameName = new Set(person.same_name_ids)
  // Совпало всё, что видно, — остаётся показать начало ID.
  const seen = new Map<string, number>()
  for (const e of roster.data ?? []) {
    const key = `${e.full_name}\n${describe(e)}`
    seen.set(key, (seen.get(key) ?? 0) + 1)
  }
  const isAmbiguous = (e: Employee) => (seen.get(`${e.full_name}\n${describe(e)}`) ?? 0) > 1
  const q = query.trim().toLowerCase()
  const options = (roster.data ?? [])
    .filter((e) => e.status === 'confirmed')
    .filter((e) => !q || `${e.full_name} ${e.position ?? ''}`.toLowerCase().includes(q))
    .sort((a, b) => Number(sameName.has(b.id)) - Number(sameName.has(a.id)))
  // Отфильтрованный поиском выбор не отправляем: пользователь его не видит.
  const target = options.find((e) => e.id === targetId)

  return (
    <div className="mt-3 flex flex-col gap-2 border-t border-border pt-3">
      <TextField value={query} onChange={setQuery} aria-label="Поиск исполнителя">
        <Input placeholder="Поиск по ФИО или должности" />
      </TextField>
      {roster.isPending ? (
        <Spinner size="sm" color="accent" />
      ) : roster.isError ? (
        <p className="text-sm text-danger">{roster.error.message}</p>
      ) : options.length === 0 ? (
        <p className="text-sm text-muted">Никого не нашлось.</p>
      ) : (
        <div
          role="radiogroup"
          aria-label={`С кем объединить: ${person.full_name}`}
          className="flex max-h-44 flex-col gap-1 overflow-y-auto"
        >
          {options.map((e) => (
            <label
              key={e.id}
              className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm transition has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent ${
                e.id === targetId
                  ? 'border-accent bg-accent-soft'
                  : 'border-border bg-surface hover:bg-surface-secondary'
              }`}
            >
              <input
                type="radio"
                name={`merge-${person.id}`}
                className="sr-only"
                checked={e.id === targetId}
                onChange={() => setTargetId(e.id)}
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium text-foreground">{e.full_name}</span>
                <span className="block break-words text-xs text-muted">
                  {describe(e)}
                  {isAmbiguous(e) ? ` · ID ${e.id.slice(0, 8)}` : null}
                </span>
              </span>
              {sameName.has(e.id) ? <StatusPill tone="success">то же ФИО</StatusPill> : null}
            </label>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          isDisabled={!target || isBusy}
          onPress={() => target && onMerge(target.id)}
        >
          Объединить
        </Button>
        <Button size="sm" variant="ghost" isDisabled={isBusy} onPress={onCancel}>
          Отмена
        </Button>
      </div>
    </div>
  )
}

/** Новоприбывшие исполнители с выбором решения по каждому. */
export function PendingExecutorsList({
  people,
  resolve,
}: {
  people: PendingExecutor[]
  resolve: ResolveMutation
}) {
  const [mergingId, setMergingId] = useState<string | null>(null)

  function decide(resolution: Resolution) {
    resolve.mutate(resolution, { onSuccess: () => setMergingId(null) })
  }

  return (
    <div className="flex flex-col gap-2">
      {resolve.isError ? (
        <Alert status="danger">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Description>{resolve.error.message}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}
      <ul className="flex flex-col gap-2">
        {people.map((person) => (
          <li key={person.id} className="rounded-lg border border-border bg-surface p-3">
            <div className="text-sm font-medium text-foreground">{person.full_name}</div>
            <div className="text-xs text-muted">
              {person.position ?? 'должность не указана'}
              {person.projects.length > 0
                ? ` · ${person.projects.map((p) => p.name).join(', ')}`
                : null}
            </div>
            {person.same_name_ids.length > 0 ? (
              <p className="mt-1 text-xs text-warning">В общем списке уже есть такое ФИО.</p>
            ) : null}
            {person.reason ? (
              <p className="mt-2 flex items-start gap-1.5 text-xs text-muted">
                <Icon name="lock" size={14} className="mt-0.5 shrink-0" />
                {person.reason}
              </p>
            ) : null}
            {mergingId === person.id && person.can_merge ? (
              <MergeForm
                person={person}
                isBusy={resolve.isPending}
                onMerge={(targetId) => decide({ employeeId: person.id, targetId })}
                onCancel={() => setMergingId(null)}
              />
            ) : (
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  isDisabled={!person.can_merge || resolve.isPending}
                  onPress={() => setMergingId(person.id)}
                >
                  Объединить с имеющимся
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  isDisabled={!person.can_confirm || resolve.isPending}
                  onPress={() => decide({ employeeId: person.id })}
                >
                  Создать нового
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

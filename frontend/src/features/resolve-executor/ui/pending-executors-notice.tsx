import { useState } from 'react'

import { Icon } from '@/shared/ui'

import { usePendingExecutorsQuery, useResolveExecutorMutation } from '../model/queries'

import { PendingExecutorsList } from './pending-executors-list'

/**
 * Плашка поверх любой страницы: с телефона пришли новые исполнители — объединить с
 * имеющимися или создать новых. Закрытая плашка больше не показывает тех же людей (до
 * перезапуска), но появится для следующих; решение остаётся в списках исполнителей.
 */
export function PendingExecutorsNotice() {
  const { data } = usePendingExecutorsQuery()
  const resolve = useResolveExecutorMutation()
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set())

  const people = (data ?? []).filter((p) => !dismissed.has(p.id))
  if (people.length === 0 && !resolve.isError) return null

  function close() {
    setDismissed(new Set([...dismissed, ...people.map((p) => p.id)]))
    resolve.reset()
  }

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-20 flex justify-center px-3">
      <section
        aria-label="Новые исполнители"
        className="pointer-events-auto flex max-h-[60dvh] w-full max-w-[440px] flex-col rounded-xl border border-border bg-surface shadow-[var(--geo-shadow-popover)]"
      >
        <header className="flex items-start gap-3 border-b border-border px-4 py-3">
          <Icon name="users" size={18} className="mt-0.5 shrink-0 text-accent" />
          <div className="min-w-0 flex-1" role="status">
            <h2 className="text-sm font-semibold text-foreground">
              Новые исполнители{people.length > 0 ? ` · ${people.length}` : ''}
            </h2>
            <p className="text-xs text-muted">
              Пришли с телефона. Объединить с имеющимся или создать нового?
            </p>
          </div>
          <button
            type="button"
            onClick={close}
            aria-label="Закрыть и решить позже"
            title="Решить позже"
            className="flex size-8 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-surface-secondary hover:text-foreground"
          >
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="min-h-0 overflow-y-auto p-3">
          <PendingExecutorsList people={people} resolve={resolve} />
        </div>
      </section>
    </div>
  )
}

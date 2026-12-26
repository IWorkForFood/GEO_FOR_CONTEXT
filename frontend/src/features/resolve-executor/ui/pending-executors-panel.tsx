import { usePendingExecutorsQuery, useResolveExecutorMutation } from '../model/queries'

import { PendingExecutorsList } from './pending-executors-list'

/** Тот же разбор внутри страницы: весь реестр либо только участники `projectId`. */
export function PendingExecutorsPanel({ projectId }: { projectId?: string }) {
  const { data, isError, error } = usePendingExecutorsQuery()
  const resolve = useResolveExecutorMutation()

  if (isError) return <p className="text-sm text-danger">{error.message}</p>
  const people = (data ?? []).filter(
    (p) => !projectId || p.projects.some((project) => project.id === projectId),
  )
  if (people.length === 0 && !resolve.isError) return null

  return (
    <div className="rounded-xl border border-warning/40 bg-warning/5 p-4">
      <div className="mb-1 text-sm font-semibold text-foreground">
        Ожидают решения · {people.length}
      </div>
      <p className="mb-3 text-[13px] text-muted">
        Пришли с телефонов и уже в составе проектов. Объедините с имеющимся исполнителем или
        создайте нового.
      </p>
      <PendingExecutorsList people={people} resolve={resolve} />
    </div>
  )
}

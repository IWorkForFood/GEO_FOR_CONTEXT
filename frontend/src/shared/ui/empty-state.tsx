import type { ReactNode } from 'react'

/**
 * Пустое состояние GEO (DESIGN.md §8): центр, круглая иконка-плашка на тинте,
 * заголовок и поясняющий текст. Для списков/разделов без данных и заглушек.
 */
export function EmptyState({
  icon,
  title,
  description,
}: {
  icon: ReactNode
  title: ReactNode
  description?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-14 text-center">
      <div className="flex size-14 items-center justify-center rounded-2xl bg-accent-soft text-accent">
        {icon}
      </div>
      <h3 className="text-lg font-semibold text-foreground">{title}</h3>
      {description ? (
        <p className="max-w-md text-sm text-muted">{description}</p>
      ) : null}
    </div>
  )
}

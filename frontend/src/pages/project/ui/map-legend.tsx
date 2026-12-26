import { Icon } from '@/shared/ui'

const markers = {
  planned: 'bg-[var(--pt-projected)]',
  in_progress: 'bg-[var(--map-profile)]',
  observation: 'bg-[var(--map-profile)]',
  sampled: 'bg-[var(--pt-sampled)] text-[var(--map-ink)]',
  not_sampled: 'bg-[var(--pt-impossible)] text-on-inverse',
}

export function PointMarker({ status }: { status: string }) {
  const color = markers[status as keyof typeof markers] ?? markers.planned
  return (
    <span aria-hidden="true" className={`inline-flex size-4 shrink-0 items-center justify-center rounded-full ${color}`}>
      {status === 'sampled' && <Icon name="check" size={12} strokeWidth={3} />}
      {status === 'not_sampled' && <Icon name="close" size={12} strokeWidth={3} />}
    </span>
  )
}

export function MapLegend({ geology }: { geology: boolean }) {
  const items = geology ? [['observation', 'Наблюдение']] : [
    ['planned', 'Проектная'], ['in_progress', 'В работе'],
    ['sampled', 'Отобрана'], ['not_sampled', 'Отбор невозможен'],
  ]
  return (
    <div className="pointer-events-none absolute bottom-3 left-3 right-12 flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <div className="flex w-fit flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl bg-surface/95 px-3 py-2 text-xs text-foreground shadow-[var(--geo-shadow-sm)]">
        {items.map(([status, title]) => (
          <span key={status} className="flex items-center gap-1.5"><PointMarker status={status} />{title}</span>
        ))}
        {geology && <span className="flex items-center gap-1.5"><span className="h-1 w-5 rounded-full bg-accent" />Трек маршрута</span>}
      </div>
    </div>
  )
}

import type { ReactNode } from 'react'

import { Card, Icon } from '@/shared/ui'

import { CRS_LABEL, formatDate, plannedPointCount } from '../model/labels'
import type { ProjectOverview } from '../model/queries'

/** Декоративные горизонтали и река, как в ProjectThumbnail мобильного клиента. */
function ProjectThumbnail({ id }: { id: string }) {
  const seed = id.charCodeAt(0) % 5
  return (
    <svg aria-hidden="true" viewBox="0 0 88 88" className="size-16 shrink-0 rounded-xl bg-[var(--map-forest)] sm:size-20">
      <g fill="none" transform={`rotate(${seed * 18 - 36} 44 44)`}>
        {Array.from({ length: 10 }, (_, i) => {
          const y = i * 14 - 18
          return <path key={i} d={`M-24 ${y} C20 ${y - 16} 48 ${y + 18} 112 ${y - 8}`} stroke="var(--map-contour)" strokeWidth="1.5" />
        })}
        <path d={`M-24 ${8 + seed * 9} C38 12 32 78 112 ${84 - seed * 8}`} stroke="var(--map-water)" fill="none" strokeWidth="8" />
      </g>
    </svg>
  )
}

export function ProjectCard({ project, onOpen, actions }: {
  project: ProjectOverview
  onOpen: () => void
  actions?: ReactNode
}) {
  const sampling = project.mode === 'geochemical'
  const count = sampling ? plannedPointCount(project) : project.entities.filter((e) => e.type === 'track').length
  const employees = project.entities.filter((e) => e.type === 'employee').length

  return (
    <Card className="@container flex-row items-center gap-2 rounded-2xl border border-transparent p-3 transition hover:border-border hover:shadow-[var(--geo-shadow-card-hover)] sm:gap-4 sm:p-4">
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Открыть проект «${project.name}»`}
        className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-xl text-left focus-visible:outline-accent sm:gap-4"
      >
        <ProjectThumbnail id={project.id} />
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="break-words text-base font-semibold leading-snug text-foreground sm:text-lg">{project.name}</span>
          <span className="truncate text-sm text-muted">{[project.site_name, CRS_LABEL[project.crs]].filter(Boolean).join(' · ')}</span>
          <span className="text-xs text-muted @2xl:hidden">{sampling ? 'Точек' : 'Треков'}: {count} · Исполнителей: {employees}</span>
        </span>
        <span className="hidden w-28 flex-col gap-1 @2xl:flex">
          <span className="text-xs text-muted">{sampling ? 'Проектные точки' : 'Треки'}</span>
          <span className="text-sm font-semibold tabular-nums">{count.toLocaleString('ru-RU')}</span>
        </span>
        <span className="hidden w-28 flex-col gap-1 @2xl:flex">
          <span className="text-xs text-muted">Исполнители</span>
          <span className="flex items-center gap-1.5 text-sm font-semibold tabular-nums"><Icon name="users" size={16} className="text-muted" />{employees}</span>
        </span>
        <span className="hidden w-28 flex-col gap-1 @4xl:flex">
          <span className="text-xs text-muted">Создан</span>
          <span className="text-sm font-medium tabular-nums">{formatDate(project.created_at)}</span>
        </span>
      </button>
      {actions}
    </Card>
  )
}

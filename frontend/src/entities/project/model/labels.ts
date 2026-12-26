import type { ProjectOverview } from './queries'

/** Человекочитаемые подписи режима и системы координат проекта. */
export const MODE_LABEL: Record<ProjectOverview['mode'], string> = {
  geochemical: 'Геохимический маршрут',
  geological: 'Геологический маршрут',
}

export const CRS_LABEL: Record<ProjectOverview['crs'], string> = {
  WGS84_DEG: 'WGS 84',
  WGS84_UTM: 'WGS 84 · UTM',
  GSK2011: 'ГСК-2011',
}

/** Число проектных точек в обзоре проекта. */
export function plannedPointCount(project: ProjectOverview): number {
  return project.entities.filter((e) => e.type === 'planned_point').length
}

export function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    })
  } catch {
    return ''
  }
}

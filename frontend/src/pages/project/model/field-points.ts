import type { ProjectGeoJson } from '@/widgets/project-map'

import type { Georoute, Observation, PlannedPoint, SamplingRecord } from './queries'

/** Телефон передаёт служебные данные отдельно от пользовательских полей карточки. */
export function phoneDetails(record: SamplingRecord | Observation): Record<string, unknown> {
  const details = record.values?._prognoz
  return details && typeof details === 'object' && !Array.isArray(details)
    ? (details as Record<string, unknown>)
    : {}
}

export function actualPosition(record: SamplingRecord | Observation): [number, number] | null {
  const details = phoneDetails(record)
  // Геометрия сервера учитывает переносы после импорта. Не смешиваем разные пары.
  const [lon, lat] = record.lon != null && record.lat != null
    ? [record.lon, record.lat]
    : [details.longitude, details.latitude]
  return typeof lon === 'number' && Math.abs(lon) <= 180 &&
    typeof lat === 'number' && Math.abs(lat) <= 90 ? [lon, lat] : null
}

export function observationName(point: Observation) {
  const name = phoneDetails(point).name
  return typeof name === 'string' && name.trim() ? name : `Наблюдение №${point.point_no}`
}

export function observationCrew(point: Observation, route: Georoute) {
  return point.executors.length ? point.executors : route.executors
}

/** На обзоре проекта показываем наблюдения всех доступных маршрутов. */
export function observationMap(routes: Georoute[]): ProjectGeoJson {
  return {
    type: 'FeatureCollection',
    features: routes.flatMap((route) => route.observations.flatMap((point) => {
      const coordinates = actualPosition(point)
      return coordinates ? [{
        type: 'Feature' as const,
        properties: { kind: 'observation', id: point.id },
        geometry: { type: 'Point', coordinates },
      }] : []
    })),
  }
}

/** При нескольких пробах карта и панель должны показывать одну карточку. */
export function byPlannedPoint(records: SamplingRecord[] = []) {
  const byPoint = new Map<string, SamplingRecord>()
  const priority = (r: SamplingRecord) => r.status === 'sampled' ? 2 : r.status === 'not_sampled' ? 1 : 0
  for (const r of records) {
    const current = byPoint.get(r.planned_point_id)
    if (!current || priority(r) > priority(current) ||
      (priority(r) === priority(current) && r.sample_no > current.sample_no)) {
      byPoint.set(r.planned_point_id, r)
    }
  }
  return byPoint
}

/** Соединяем соседние пикеты одного профиля по проектным, а не фактическим координатам. */
export function withProfiles(geo: ProjectGeoJson | undefined, points: PlannedPoint[] | undefined) {
  if (!geo || !points?.length) return geo
  const positions = new Map<string, number[]>()
  for (const f of geo.features) {
    const coords = f.geometry.coordinates
    if (f.properties.kind === 'point' && Array.isArray(coords)) positions.set(String(f.properties.id), coords)
  }
  const lines: number[][][] = []
  let line: number[][] = []
  let previous: PlannedPoint | undefined
  for (const point of [...points].sort((a, b) => a.profile_no - b.profile_no || a.picket_no - b.picket_no)) {
    const coords = positions.get(point.id)
    if (!coords) continue
    if (!previous || previous.profile_no !== point.profile_no || point.picket_no !== previous.picket_no + 1) {
      if (line.length > 1) lines.push(line)
      line = []
    }
    line.push(coords)
    previous = point
  }
  if (line.length > 1) lines.push(line)
  if (!lines.length) return geo
  const profiles: ProjectGeoJson['features'][number] = {
    type: 'Feature', properties: { kind: 'profile' },
    geometry: { type: 'MultiLineString', coordinates: lines },
  }
  return { ...geo, features: [...geo.features, profiles] }
}

/** Применяем только доступные пользователю карточки. Саму проектную сетку не меняем. */
export function withActualPositions(geo: ProjectGeoJson | undefined, records: Map<string, SamplingRecord>) {
  if (!geo || !records.size) return geo
  return {
    ...geo,
    features: geo.features.map((feature) => {
      if (feature.properties.kind !== 'point') return feature
      const record = records.get(String(feature.properties.id))
      const coordinates = record && actualPosition(record)
      if (!record) return feature
      return {
        ...feature,
        properties: { ...feature.properties, status: record.status },
        geometry: coordinates ? { type: 'Point', coordinates } : feature.geometry,
      }
    }),
  }
}

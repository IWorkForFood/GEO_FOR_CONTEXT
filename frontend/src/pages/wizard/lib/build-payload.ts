import type { components } from '@/shared/api'
import type { CardModel } from '@/widgets/card-editor'

import type { ContourKind } from './contour'
import type { NetworkPoint } from './network'

export type DesktopProjectStructure = components['schemas']['DesktopProjectStructure']
export type ProjectMode = 'geochemical' | 'geological'
export type ProjectCrs = 'GSK2011' | 'WGS84_UTM'

export type BuildArgs = {
  name: string
  prefix: string
  mode: ProjectMode
  crs: ProjectCrs
  timezone: string
  editCode: string
  ring: [number, number][]
  contourKind: ContourKind
  sourceName: string
  grid: { profileStepM: number; picketStepM: number; azimuthDeg: number; start: [number, number] }
  network: NetworkPoint[]
  card: CardModel
}

const uuid = () => crypto.randomUUID()

function utmZone(lon: number): number {
  return Math.min(60, Math.max(1, Math.floor((lon + 180) / 6) + 1))
}

/** Собрать тело POST /projects из состояния мастера (портировано из wizard.js). */
export function buildProjectPayload(a: BuildArgs): DesktopProjectStructure {
  const projectId = uuid()
  const contourId = uuid()
  const gridId = uuid()
  const formId = uuid()

  const profileIds: Record<number, string> = {}
  for (const p of a.network) {
    if (!profileIds[p.profileNo]) profileIds[p.profileNo] = uuid()
  }

  // Геологический проект — это маршруты, а не сеть опробования: ни сетки/профилей/плановых
  // точек, ни формы опробования. Точки наблюдения ставятся в поле (scope observation_point).
  const isGeo = a.mode === 'geological'
  const utm = a.crs === 'WGS84_UTM'
  return {
    project: {
      id: projectId,
      name: a.name,
      mode: a.mode,
      site_name: a.prefix,
      timezone: a.timezone,
      crs: a.crs,
      utm_zone: utm ? utmZone(a.grid.start[0]) : null,
      work_day_start: '07:00',
      edit_code: a.editCode,
    },
    form_definitions: [
      {
        id: formId,
        scope: isGeo ? 'observation_point' : 'sampling_point',
        version_no: 1,
        fields: a.card.fields.map((f, i) => ({
          id: f.id,
          name: f.name,
          type: f.type,
          // Справочники как отдельные сущности бэкенд пока не публикует: для поля-списка
          // разворачиваем значения привязанного справочника в inline-варианты (коды опускаем).
          options:
            f.type === 'list'
              ? f.dictionaryId
                ? (a.card.dictionaries.find((d) => d.id === f.dictionaryId)?.values ?? [])
                    .filter((v) => v.isEnabled)
                    .map((v) => v.value)
                : f.options
              : [],
          allow_custom: f.allowCustom,
          required: f.required,
          order: i,
        })),
        sampled_rule: { required: a.card.sampledRequired },
      },
    ],
    basemaps: [],
    contours: [
      {
        id: contourId,
        geom: { type: 'MultiPolygon', coordinates: [[a.ring]] },
        source: a.contourKind,
        source_file: a.sourceName,
      },
    ],
    grids: isGeo
      ? []
      : [
          {
            id: gridId,
            contour_id: contourId,
            profile_step_m: a.grid.profileStepM,
            picket_step_m: a.grid.picketStepM,
            azimuth_deg: a.grid.azimuthDeg,
            start_point: { type: 'Point', coordinates: a.grid.start },
            algorithm_version: 'v1',
          },
        ],
    profiles: isGeo
      ? []
      : Object.entries(profileIds).map(([no, id]) => ({
          id,
          grid_id: gridId,
          upload_id: null,
          profile_no: Number(no),
          name: 'ПР-' + no,
        })),
    planned_points: isGeo
      ? []
      : a.network.map((p) => ({
          id: uuid(),
          profile_id: profileIds[p.profileNo],
          name: p.name,
          profile_no: p.profileNo,
          picket_no: p.picketNo,
          origin: 'grid',
          geom: { type: 'Point', coordinates: [p.lon, p.lat] },
        })),
  }
}

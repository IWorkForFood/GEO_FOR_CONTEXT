import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'
import type { ProjectGeoJson } from '@/widgets/project-map'

import { byPlannedPoint } from './field-points'

export type PlannedPoint = components['schemas']['PlannedPointView']
export type SamplingRecord = components['schemas']['SamplingRecordSummary']
export type Georoute = components['schemas']['GeorouteView']
export type Observation = components['schemas']['ObservationPointSummary']
export type ProjectEmployee = components['schemas']['EmployeeOut']
export type CardField = components['schemas']['CardFieldView']
export type RecordHistoryEntry = components['schemas']['RecordHistoryEntryOut']

/** GeoJSON проекта (контур + точки) для карты. */
export function useProjectGeojson(projectId: string) {
  return useQuery({
    queryKey: ['project-geojson', projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/planning/projects/{project_id}/geojson', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить карту проекта')
      return data as unknown as ProjectGeoJson
    },
  })
}

/** Проектные точки проекта. */
export function usePlannedPoints(projectId: string) {
  return useQuery({
    queryKey: ['planned-points', projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/planning/projects/{project_id}/planned-points', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить точки')
      return data
    },
  })
}

/** Правка проектной точки (имя и/или перенос по координатам), с инвалидацией точек и карты. */
export function useUpdatePlannedPoint(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      pointId,
      recordId,
      name,
      lon,
      lat,
    }: {
      pointId: string
      recordId?: string
      name?: string
      lon?: number
      lat?: number
    }) => {
      if (recordId && lon != null && lat != null) {
        const { data, error } = await apiClient.POST('/field-data/records/{record_id}/move', {
          params: { path: { record_id: recordId } },
          body: { lon, lat },
        })
        if (error || !data) throw new Error('Не удалось перенести фактическую точку')
        return data
      }
      const { data, error } = await apiClient.PATCH('/planning/planned-points/{point_id}', {
        params: { path: { point_id: pointId } },
        body: { name, lon, lat },
      })
      if (error || !data) throw new Error('Не удалось сохранить точку')
      return data
    },
    onSuccess: (_, { recordId }) => {
      if (recordId) {
        qc.invalidateQueries({ queryKey: ['records', projectId] })
        qc.invalidateQueries({ queryKey: ['record-history', recordId] })
        return
      }
      qc.invalidateQueries({ queryKey: ['planned-points', projectId] })
      qc.invalidateQueries({ queryKey: ['project-geojson', projectId] })
    },
  })
}

/** Карточки точек опробования проекта. */
export function useRecords(projectId: string) {
  return useQuery({
    queryKey: ['records', projectId],
    select: byPlannedPoint,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/field-data/projects/{project_id}/records', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить карточки')
      return data
    },
  })
}

/** Снимки неизменяемы и адресуются по хешу. После закрытия карточки освобождаем байты. */
export function usePhoto(sha256: string) {
  return useQuery({
    queryKey: ['photo', sha256],
    gcTime: 0,
    staleTime: Infinity,
    retry: false,
    queryFn: async ({ signal }) => {
      const { data, error } = await apiClient.GET('/api/v1/sync/files/{sha256}', {
        params: { path: { sha256 } },
        parseAs: 'blob',
        signal,
      })
      if (error || !data?.size) throw new Error('Снимок недоступен')
      return data.slice(0, data.size, 'image/jpeg')
    },
  })
}

/** Геомаршруты проекта (история маршрутов с телефона: шапка + исполнители). */
export function useRoutes(projectId: string) {
  return useQuery({
    queryKey: ['georoutes', projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/field-data/projects/{project_id}/georoutes', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить маршруты')
      return data
    },
  })
}

/** Геометрия одного маршрута (точки наблюдения + линия пути) для карты. */
export function useRouteGeojson(routeId: string | null) {
  return useQuery({
    queryKey: ['route-geojson', routeId],
    enabled: routeId != null,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/field-data/georoutes/{route_id}/geojson', {
        params: { path: { route_id: routeId as string } },
      })
      if (error || !data) throw new Error('Не удалось загрузить геометрию маршрута')
      return data as unknown as ProjectGeoJson
    },
  })
}

/** Поля формы карточки (id → подпись/тип) для показа значений карточки. */
export function useCardForm(projectId: string) {
  return useQuery({
    queryKey: ['card-form', projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/projects/{project_id}/card-form', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить форму карточки')
      return data
    },
  })
}

/** История версий карточки (кто/когда/что). Запрос включается, когда выбрана карточка. */
export function useRecordHistory(recordId: string | null) {
  return useQuery({
    queryKey: ['record-history', recordId],
    enabled: recordId != null,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/field-data/records/{record_id}/history', {
        params: { path: { record_id: recordId as string } },
      })
      if (error || !data) throw new Error('Не удалось загрузить историю карточки')
      return data
    },
  })
}

/** Действующие исполнители проекта. */
export function useProjectEmployees(projectId: string) {
  return useQuery({
    queryKey: ['project-employees', projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/projects/{project_id}/employees', {
        params: { path: { project_id: projectId } },
      })
      if (error || !data) throw new Error('Не удалось загрузить исполнителей проекта')
      return data
    },
  })
}

/**
 * Добавить исполнителя на проект: из реестра (`employee_id`) или нового (`full_name`). Нового
 * заводим одним запросом: геологу нельзя добавить уже созданного человека без проектов.
 */
export function useAddProjectEmployee(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: components['schemas']['EmployeeIn']) => {
      const { data, error } = await apiClient.POST('/projects/{project_id}/employees', {
        params: { path: { project_id: projectId } },
        body,
      })
      if (error || !data) {
        // Отказ в праве сервер объясняет в `detail.message` (`403 add_forbidden`).
        const detail = (error as { detail?: { message?: string } } | undefined)?.detail
        throw new Error(detail?.message ?? 'Не удалось добавить исполнителя')
      }
      return data
    },
    // И после ошибки: ответ мог потеряться, когда человек уже создан. ['employees'] — это и
    // реестр, и список ждущих решения.
    onSettled: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: ['project-employees', projectId] }),
        qc.invalidateQueries({ queryKey: ['employees'] }),
      ]),
  })
}

/** Правка шапки проекта (name/site_name), с инвалидацией списка проектов. */
export function useUpdateProjectHeader(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: { name?: string; site_name?: string }) => {
      const { data, error } = await apiClient.PATCH('/projects/{project_id}', {
        params: { path: { project_id: projectId } },
        body,
      })
      if (error || !data) throw new Error('Не удалось сохранить проект')
      return data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['projects'] }),
  })
}

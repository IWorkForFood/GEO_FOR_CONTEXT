import { useMutation, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'

import type { DesktopProjectStructure } from '../lib/build-payload'

/** Ошибка «контур невалиден» (422 contour_invalid) — наверх для UI-подтверждения починки. */
export class ContourInvalidError extends Error {
  constructor() {
    super('contour_invalid')
    this.name = 'ContourInvalidError'
  }
}

function isContourInvalid(error: unknown): boolean {
  if (error && typeof error === 'object' && 'detail' in error) {
    const detail = (error as { detail: unknown }).detail
    return (
      !!detail &&
      typeof detail === 'object' &&
      (detail as { code?: unknown }).code === 'contour_invalid'
    )
  }
  return false
}

/**
 * Публикация проекта (`POST /projects`). При `repair=true` шлём `?repair_geometry=true`
 * (чинить контур). 422 contour_invalid без починки → `ContourInvalidError` (UI спросит
 * согласие). Прочие 409/422 → обычная ошибка с текстом.
 */
export function usePublishProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      body,
      repair,
    }: {
      body: DesktopProjectStructure
      repair: boolean
    }) => {
      const { data, error, response } = await apiClient.POST('/projects', {
        body,
        params: { query: repair ? { repair_geometry: true } : {} },
      })
      if (data) return data
      if (response.status === 422 && isContourInvalid(error)) throw new ContourInvalidError()
      const detail = (error as { detail?: unknown } | undefined)?.detail
      if (detail && typeof detail === 'object' && 'code' in detail) {
        throw new Error(String((detail as { code: unknown }).code))
      }
      throw new Error(typeof detail === 'string' ? detail : 'Не удалось создать проект')
    },
    // refetchType: 'all' — список проектов на экране мастера неактивен (нет
    // наблюдателей), поэтому дефолтный invalidate его НЕ перезапросил бы, и экран
    // проекта после перехода видел бы устаревший список без только что созданного
    // проекта → «Проект не найден». Форсируем перезапрос и ждём его (onSuccess
    // возвращает промис — RQ дождётся до navigate в вызывающем коде).
    onSuccess: () => qc.invalidateQueries({ queryKey: ['projects'], refetchType: 'all' }),
  })
}

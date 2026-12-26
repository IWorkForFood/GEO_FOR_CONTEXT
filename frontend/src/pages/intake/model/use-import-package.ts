import { useMutation, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'

export type PackageResult = components['schemas']['PackageResponse']

/** Человекочитаемая ошибка импорта по коду бэкенда (409/422). */
function importError(status: number, detail: unknown): string {
  const code =
    detail && typeof detail === 'object' && 'code' in detail
      ? String((detail as { code: unknown }).code)
      : null
  if (code === 'project_exists') {
    return 'Проект с таким идентификатором уже создан на десктопе — пакетом его не перезаписать.'
  }
  if (code === 'missing_files') {
    return 'В пакете не хватает файлов (подложки/медиа). Нужен самодостаточный ZIP со всеми файлами.'
  }
  if (code === 'counts_mismatch') {
    return 'Пакет повреждён: заявленное в манифесте число записей не совпадает с содержимым.'
  }
  // Прочие 422 от ридера несут текст причины в detail — показываем его, а не глушим
  // обобщённым «неверный формат ZIP» (это сбивало с толку при расхождении counts).
  if (status === 422) {
    const message =
      detail && typeof detail === 'object' && 'message' in detail
        ? String((detail as { message: unknown }).message)
        : typeof detail === 'string'
          ? detail
          : null
    return message ? `Пакет не принят: ${message}` : 'Пакет не принят: неверный формат пакета.'
  }
  return 'Не удалось принять пакет.'
}

/**
 * Импорт ZIP-пакета проекта (`POST /api/v1/sync/package.zip`): создаёт новый проект или
 * обновляет существующий полевыми данными. Идемпотентно по `package_id` (повтор того же
 * пакета ничего не меняет → `already_applied`). Тело — сам ZIP (`application/zip`).
 * На успехе инвалидируем список проектов и исполнителей (общий реестр и списки проектов):
 * пакет может принести и новый проект, и новых людей.
 */
export function useImportPackage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (file: File): Promise<PackageResult> => {
      const { data, error, response } = await apiClient.POST('/api/v1/sync/package.zip', {
        body: file as unknown as string,
        bodySerializer: () => file,
        headers: { 'Content-Type': 'application/zip' },
      })
      if (data) return data
      const detail = (error as { detail?: unknown } | undefined)?.detail
      throw new Error(importError(response.status, detail))
    },
    onSuccess: () =>
      Promise.all(
        [
          'projects', 'employees', 'project-employees', 'records', 'record-history',
          'planned-points', 'project-geojson', 'georoutes', 'route-geojson', 'card-form', 'photo',
        ].map((key) =>
          qc.invalidateQueries({ queryKey: [key] }),
        ),
      ),
  })
}

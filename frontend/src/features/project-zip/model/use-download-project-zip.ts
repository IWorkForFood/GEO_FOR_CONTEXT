import { useMutation } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'

/** Запускает скачивание blob в браузере (через временную ссылку с object URL). */
function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

/**
 * Скачивание ZIP-пакета проекта (`GET /api/v1/sync/package.zip`, format_v1:
 * `manifest.json` + `structure.json`). `X-Device-Id` обязателен — генерируем разовый
 * UUID (пишется только в manifest экспорта). Ответ — бинарный ZIP (`parseAs: 'blob'`).
 */
export function useDownloadProjectZip() {
  return useMutation({
    mutationFn: async ({ projectId, filename }: { projectId: string; filename: string }) => {
      const { data, error } = await apiClient.GET('/api/v1/sync/package.zip', {
        params: {
          query: { project_id: projectId },
          header: { 'X-Device-Id': crypto.randomUUID() },
        },
        parseAs: 'blob',
      })
      if (error || !data) throw new Error('Не удалось скачать ZIP проекта')
      saveBlob(data as unknown as Blob, filename)
    },
  })
}

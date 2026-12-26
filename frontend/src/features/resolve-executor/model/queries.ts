import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'

export type PendingExecutor = components['schemas']['PendingEmployeeOut']

/** Решение по исполнителю: `targetId` — объединить с ним, без него — создать нового. */
export type Resolution = { employeeId: string; targetId?: string }

// Пакет может прийти с телефона по сети, без действий на десктопе: опрашиваем сервер.
const POLL_MS = 15_000
const PENDING_KEY = ['employees', 'pending']

function ids(people: PendingExecutor[] | undefined): string {
  return (people ?? []).map((p) => p.id).join()
}

/** Исполнители с телефонов, ждущие решения (`GET /employees/pending`). */
export function usePendingExecutorsQuery() {
  const qc = useQueryClient()
  return useQuery({
    queryKey: PENDING_KEY,
    refetchInterval: POLL_MS,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/employees/pending')
      if (error || !data) throw new Error('Не удалось загрузить новых исполнителей')
      // Состав изменился — реестр тоже: обновляем его вместе с этим списком. `exact`, иначе
      // запрос перезапустит сам себя.
      if (ids(data) !== ids(qc.getQueryData<PendingExecutor[]>(PENDING_KEY))) {
        void qc.invalidateQueries({ queryKey: ['employees'], exact: true })
      }
      return data
    },
  })
}

/** Текст отказа сервера: `detail.message` (см. `project/resolution.py`). */
function errorMessage(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (detail && typeof detail === 'object' && 'message' in detail) {
    return String((detail as { message: unknown }).message)
  }
  return 'Не удалось сохранить решение'
}

/**
 * Сохранить решение. Списки и имена обновляем и после отказа: чаще всего он значит, что
 * исполнителя уже разобрали на другом компьютере.
 */
export function useResolveExecutorMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ employeeId, targetId }: Resolution) => {
      const params = { path: { employee_id: employeeId } }
      const { error } = targetId
        ? await apiClient.POST('/employees/{employee_id}/merge', {
            params,
            body: { target_id: targetId },
          })
        : await apiClient.POST('/employees/{employee_id}/confirm', { params })
      if (error) throw new Error(errorMessage(error))
    },
    onSettled: () =>
      Promise.all(
        ['employees', 'project-employees', 'projects'].map((key) =>
          qc.invalidateQueries({ queryKey: [key] }),
        ),
      ),
  })
}

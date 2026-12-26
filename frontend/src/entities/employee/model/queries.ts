import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'

export type Employee = components['schemas']['EmployeeOut']
export type EmployeeCreate = components['schemas']['EmployeeCreate']

/** Общий реестр исполнителей сервера (`GET /employees`). */
export function useEmployeesQuery() {
  return useQuery({
    queryKey: ['employees'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/employees')
      if (error || !data) throw new Error('Не удалось загрузить исполнителей')
      return data
    },
  })
}

/** Завести исполнителя в реестр (`POST /employees`). */
export function useCreateEmployeeMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: EmployeeCreate) => {
      const { data, error } = await apiClient.POST('/employees', { body })
      if (error || !data) throw new Error('Не удалось создать исполнителя')
      return data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['employees'] }),
  })
}

/**
 * Привязать исполнителя к веб-учётке геолога (`PUT /employees/{id}/user`). Связь 1:1:
 * сервер снимает привязку с прежнего исполнителя пользователя. Инвалидируем реестр и
 * список проектов (видимость геолога зависит от привязки). 204 — тело пустое.
 */
export function useSetEmployeeUserMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ employeeId, userId }: { employeeId: string; userId: string }) => {
      const { error } = await apiClient.PUT('/employees/{employee_id}/user', {
        params: { path: { employee_id: employeeId } },
        body: { user_id: userId },
      })
      if (error) throw new Error('Не удалось привязать исполнителя')
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

/** Снять привязку исполнителя к веб-учётке (`DELETE /employees/{id}/user`, 204). */
export function useClearEmployeeUserMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (employeeId: string) => {
      const { error } = await apiClient.DELETE('/employees/{employee_id}/user', {
        params: { path: { employee_id: employeeId } },
      })
      if (error) throw new Error('Не удалось снять привязку')
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

import { useQuery } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'
import type { components } from '@/shared/api'

export type ProjectOverview = components['schemas']['ProjectOverview']

/** Список всех проектов сервера (`GET /projects`). */
export function useProjectsQuery() {
  return useQuery({
    queryKey: ['projects'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/projects')
      if (error || !data) throw new Error('Не удалось загрузить проекты')
      return data
    },
  })
}

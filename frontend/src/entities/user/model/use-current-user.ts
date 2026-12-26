import { useQuery } from '@tanstack/react-query'

import { apiClient } from '@/shared/api'

const ROLE_LABEL: Record<string, string> = {
  senior_geologist: 'Старший геолог',
  geologist: 'Геолог',
}

export function roleLabel(roleCode: string): string {
  return ROLE_LABEL[roleCode] ?? roleCode
}

/** Общий запрос для профиля и навигации, без административных прав на список пользователей. */
export function useCurrentUserQuery() {
  return useQuery({
    queryKey: ['current-user'],
    queryFn: async ({ signal }) => {
      const { data, error } = await apiClient.GET('/auth/me', { signal })
      if (error || !data) throw new Error('Не удалось получить пользователя')
      return data
    },
  })
}

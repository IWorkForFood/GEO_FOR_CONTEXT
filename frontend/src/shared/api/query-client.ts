import { QueryClient } from '@tanstack/react-query'

/**
 * Единый QueryClient TanStack Query. Данные локального сервера меняются нечасто,
 * окно одно — умеренный staleTime и без рефетча по фокусу, чтобы не дёргать API.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 30_000,
    },
  },
})

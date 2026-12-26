import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { queryClient } from '@/shared/api'

/**
 * Глобальные провайдеры приложения. HeroUI v3 собственного провайдера не требует,
 * поэтому здесь только серверное состояние (TanStack Query). Роутер подключается
 * отдельно в composition root (main.tsx).
 */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

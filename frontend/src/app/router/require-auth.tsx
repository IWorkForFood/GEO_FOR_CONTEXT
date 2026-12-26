import { Navigate, Outlet } from 'react-router'

import { getToken } from '@/shared/api'

/** Гвард: без токена сессии уводим на /login, иначе рендерим вложенные маршруты. */
export function RequireAuth() {
  return getToken() ? <Outlet /> : <Navigate to="/login" replace />
}

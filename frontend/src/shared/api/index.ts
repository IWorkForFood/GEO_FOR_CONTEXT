/** Публичный API слоя shared/api — единая точка доступа к бэкенду. */
export { apiClient } from './client'
export { queryClient } from './query-client'
export { getToken, setToken, clearToken } from './auth'
export type { paths, components } from './schema.gen'

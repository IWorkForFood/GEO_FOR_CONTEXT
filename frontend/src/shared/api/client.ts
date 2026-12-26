import createClient from 'openapi-fetch'

import { apiBaseUrl } from '@/shared/config'

import { clearToken, getToken } from './auth'
import type { paths } from './schema.gen'

/**
 * Единственный HTTP-клиент приложения (правило проекта: все запросы через один
 * клиент в shared/api). Типизирован сгенерированными из /openapi.json типами
 * (`paths`), поэтому пути, параметры и форма ответов проверяются компилятором.
 *
 * Новых фич на бэкенде не вводим — клиент лишь зеркалит существующий контракт.
 */
export const apiClient = createClient<paths>({ baseUrl: apiBaseUrl })

// Подставляем Bearer-токен в каждый запрос, если он есть.
apiClient.use({
  onRequest({ request }) {
    const token = getToken()
    if (token) {
      request.headers.set('Authorization', `Bearer ${token}`)
    }
    return request
  },
  onResponse({ response }) {
    // Токен протух/недействителен — сбрасываем, UI уведёт на вход.
    if (response.status === 401) {
      clearToken()
    }
    return response
  },
})

/**
 * Хранение токена веб-сессии (JWT Bearer, см. docs/INVENTORY.md §Авторизация).
 *
 * Токен кладётся после `POST /auth/login` и подставляется в каждый запрос
 * middleware клиента (client.ts). Держим в `localStorage`, чтобы переживать
 * перезагрузку окна Electron, плюс кэш в памяти ради синхронного доступа.
 */
const TOKEN_KEY = 'geo.auth.token'

let cachedToken: string | null = readInitialToken()

function readInitialToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function getToken(): string | null {
  return cachedToken
}

export function setToken(token: string): void {
  cachedToken = token
  try {
    localStorage.setItem(TOKEN_KEY, token)
  } catch {
    // приватный режим / недоступный storage — остаёмся на кэше в памяти
  }
}

export function clearToken(): void {
  cachedToken = null
  try {
    localStorage.removeItem(TOKEN_KEY)
  } catch {
    // ignore
  }
}

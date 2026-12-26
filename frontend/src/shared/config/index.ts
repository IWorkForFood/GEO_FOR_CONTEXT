/**
 * Конфигурация окружения фронта.
 *
 * `apiBaseUrl` пуст по умолчанию — запросы идут относительными путями на тот же
 * origin. В dev их на FastAPI перенаправляет прокси Vite (см. vite.config.ts), в
 * проде (этап 6) фронт раздаёт сам бэкенд, origin тот же. Переопределяется через
 * `VITE_API_BASE_URL`, если фронт и API разведены по разным адресам.
 */
export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? ''

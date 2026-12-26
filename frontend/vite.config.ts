import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// У бэкенда нет единого префикса `/api` (см. docs/INVENTORY.md): ресурсы висят в
// корне (`/auth`, `/projects`, …) и под `/api`. Поэтому dev-прокси на FastAPI
// перечисляет ВСЕ префиксы API явно. То же множество используется на этапе 6 для
// SPA-fallback (эти пути отдаёт бэкенд, остальное — index.html).
const API_PREFIXES = [
  '/auth',
  '/projects',
  '/employees',
  '/planning',
  '/field-data',
  '/reports',
  '/api',
  '/openapi.json',
  '/docs',
  '/redoc',
]

const BACKEND = process.env.VITE_BACKEND_URL ?? 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: Object.fromEntries(
      API_PREFIXES.map((prefix) => [
        prefix,
        { target: BACKEND, changeOrigin: true },
      ]),
    ),
  },
})

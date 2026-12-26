import { RouterProvider } from 'react-router'

import { AppProviders } from './providers'
import { router } from './router'

/** Корневой компонент: глобальные провайдеры + роутер. */
export function App() {
  return (
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  )
}

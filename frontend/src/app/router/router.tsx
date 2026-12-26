import { createBrowserRouter, Navigate } from 'react-router'

import { CardPage } from '@/pages/card'
import { EmployeesPage } from '@/pages/employees'
import { IntakePage } from '@/pages/intake'
import { LoginPage } from '@/pages/login'
import { ProfilePage } from '@/pages/profile'
import { ProjectPage } from '@/pages/project'
import { ProjectsPage } from '@/pages/projects'
import { StubPage } from '@/pages/stub'
import { UiKitPage } from '@/pages/ui-kit'
import { UsersPage } from '@/pages/users'
import { WizardPage } from '@/pages/wizard'
import { AppShell } from '@/widgets/app-shell'

import { RequireAuth } from './require-auth'

/**
 * Маршруты приложения (этап 5). Публичные: /login и /ui-kit. Остальное — под
 * гвардом аутентификации и в оболочке с боковым меню.
 */
export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  { path: '/ui-kit', element: <UiKitPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: '/', element: <ProjectsPage /> },
          { path: '/projects/:id', element: <ProjectPage /> },
          { path: '/wizard', element: <WizardPage /> },
          { path: '/employees', element: <EmployeesPage /> },
          { path: '/users', element: <UsersPage /> },
          { path: '/profile', element: <ProfilePage /> },
          { path: '/card', element: <CardPage /> },
          { path: '/intake', element: <IntakePage /> },
          { path: '/exports', element: <StubPage title="Выгрузки" icon="upload" /> },
          { path: '/journal', element: <StubPage title="Журнал и обслуживание" icon="clipboard" /> },
        ],
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

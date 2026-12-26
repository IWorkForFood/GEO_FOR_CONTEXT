import { useState } from 'react'
import { Outlet, useLocation } from 'react-router'

import { PendingExecutorsNotice } from '@/features/resolve-executor'
import { Icon } from '@/shared/ui'

import { Sidebar } from './sidebar'

/**
 * Оболочка аутентифицированных страниц: БЕЗ верхнего хедера. На десктопе боковое меню
 * всегда в потоке — развёрнутое (иконки + подписи) или свёрнутое в узкий рельс из значков.
 * На мобильном меню — выезжающая панель-оверлей; когда она закрыта, показываем плавающую
 * кнопку-бургер слева-сверху. По умолчанию развёрнуто на десктопе и закрыто на узких экранах.
 */
export function AppShell() {
  const [open, setOpen] = useState(
    () => typeof window !== 'undefined' && window.innerWidth >= 768,
  )
  const { pathname } = useLocation()

  function closeOnMobile() {
    if (typeof window !== 'undefined' && window.innerWidth < 768) setOpen(false)
  }

  return (
    <div className="relative flex min-h-dvh bg-background">
      {open ? (
        <button
          type="button"
          aria-label="Закрыть меню"
          onClick={() => setOpen(false)}
          className="fixed inset-0 z-20 bg-black/40 md:hidden"
        />
      ) : null}

      <Sidebar open={open} onNavigate={closeOnMobile} onToggle={() => setOpen((o) => !o)} />

      {!open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Развернуть меню"
          aria-expanded={false}
          className="fixed left-3 top-3 z-40 flex size-9 items-center justify-center rounded-lg border border-border bg-surface text-muted shadow-[var(--geo-shadow-sm)] transition hover:bg-surface-secondary hover:text-foreground md:hidden"
        >
          <Icon name="menu" />
        </button>
      ) : null}

      <main className="min-w-0 flex-1">
        <Outlet />
      </main>

      {/* На /employees разбор встроен в страницу, в профиле не перекрываем форму пароля. */}
      <div hidden={pathname === '/employees' || pathname === '/profile'}>
        <PendingExecutorsNotice />
      </div>
    </div>
  )
}

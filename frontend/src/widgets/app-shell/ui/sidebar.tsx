import { NavLink, useNavigate } from 'react-router'

import { roleLabel, useCurrentUserQuery } from '@/entities/user'
import { clearToken, queryClient } from '@/shared/api'
import { Avatar, Button, Icon, type IconName } from '@/shared/ui'

const NAV: { to: string; label: string; icon: IconName }[] = [
  { to: '/', label: 'Проекты', icon: 'folder' },
  { to: '/employees', label: 'Исполнители', icon: 'users' },
  { to: '/users', label: 'Пользователи', icon: 'shield' },
  { to: '/card', label: 'Карточка и справочники', icon: 'list' },
  { to: '/intake', label: 'Приём данных', icon: 'inbox' },
  { to: '/exports', label: 'Выгрузки', icon: 'upload' },
  { to: '/journal', label: 'Журнал и обслуживание', icon: 'clipboard' },
]

export function Sidebar({ open, onNavigate, onToggle }: {
  open: boolean
  onNavigate: () => void
  onToggle: () => void
}) {
  const navigate = useNavigate()
  const { data: user } = useCurrentUserQuery()
  const login = user?.login ?? 'Мой профиль'

  function logout() {
    clearToken()
    queryClient.clear()
    navigate('/login', { replace: true })
  }

  return (
    <aside
      className={[
        'fixed inset-y-0 left-0 z-30 flex w-66 flex-col border-r border-border bg-surface transition-[width,translate] duration-200',
        'md:sticky md:bottom-auto md:z-auto md:h-dvh md:shrink-0 md:translate-x-0',
        open ? 'translate-x-0' : 'invisible -translate-x-full md:visible md:w-18',
      ].join(' ')}
    >
      <div className={`flex min-h-18 items-center gap-3 ${open ? 'px-4' : 'justify-center'}`}>
        {open && (
          <>
            <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
              <Icon name="mountain" size={26} />
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <b className="block text-lg tracking-tight text-foreground">GEO</b>
              <span className="block text-xs text-muted">Полевой сервер</span>
            </div>
          </>
        )}
        <Button isIconOnly variant="ghost" onPress={onToggle} aria-label={open ? 'Свернуть меню' : 'Развернуть меню'}
          className="shrink-0 text-muted hover:bg-surface-secondary">
          <Icon name="menu" />
        </Button>
      </div>

      <nav aria-label="Разделы" className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto p-3">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === '/'}
            onClick={onNavigate}
            aria-label={item.label}
            title={open ? undefined : item.label}
            className={({ isActive }) => [
              'flex min-h-11 shrink-0 items-center rounded-xl text-sm font-medium transition-colors focus-visible:outline-accent',
              open ? 'gap-2.5 px-3 py-2.5' : 'justify-center',
              isActive ? 'bg-accent-soft font-semibold text-accent' : 'text-muted hover:bg-surface-secondary hover:text-foreground',
            ].join(' ')}
          >
            <Icon name={item.icon} className="shrink-0" />
            {open && <span>{item.label}</span>}
          </NavLink>
        ))}
      </nav>

      <div className={`mx-3 flex shrink-0 items-center gap-1 border-t border-border py-3 ${open ? '' : 'flex-col'}`}>
        <NavLink
          to="/profile"
          onClick={onNavigate}
          aria-label={`Мой профиль: ${login}`}
          title={`Мой профиль · ${login}`}
          className={({ isActive }) => [
            'flex min-w-0 items-center gap-2.5 rounded-xl transition-colors focus-visible:outline-accent',
            open ? 'flex-1 p-2' : 'p-1.5',
            isActive ? 'bg-accent-soft text-accent' : 'text-foreground hover:bg-surface-secondary',
          ].join(' ')}
        >
          <Avatar className="size-9 shrink-0" aria-hidden="true">
            <Avatar.Fallback className="bg-accent text-sm font-semibold text-accent-foreground">
              {login.trim().charAt(0).toUpperCase()}
            </Avatar.Fallback>
          </Avatar>
          {open && (
            <>
              <span className="min-w-0 flex-1">
                <b className="block truncate text-sm font-semibold">{login}</b>
                <span className="block truncate text-xs text-muted">{user && roleLabel(user.role_code)}</span>
              </span>
              <Icon name="chevronDown" size={16} className="shrink-0 -rotate-90 text-muted" />
            </>
          )}
        </NavLink>
        <Button isIconOnly variant="ghost" onPress={logout} aria-label="Выйти"
          className="shrink-0 text-muted hover:bg-surface-secondary hover:text-foreground">
          <Icon name="logout" size={18} />
        </Button>
      </div>
    </aside>
  )
}

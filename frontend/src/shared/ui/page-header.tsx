import type { ReactNode } from 'react'

/** Заголовок раздела. На узком экране слева остаётся место под кнопку меню. */
export function PageHeader({ title, description, children }: {
  title: string
  description?: string
  children?: ReactNode
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 px-4 pt-4 sm:px-6 md:min-h-18 md:px-8 md:pt-8">
      <div className="min-w-0 pl-10 md:pl-0">
        <h1 className="text-2xl font-bold tracking-tight text-foreground md:text-3xl">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  )
}

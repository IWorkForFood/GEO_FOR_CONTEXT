import { Chip } from '@heroui/react'
import type { ReactNode } from 'react'

/**
 * Статус-пилюля GEO (DESIGN.md §8). Тонкая обёртка над HeroUI Chip, фиксирующая
 * соответствие «тон → цвет» для статусов во всём приложении (подтверждён/ожидает/
 * отключён/ошибка), чтобы страницы не задавали цвета руками.
 */
export type StatusTone = 'success' | 'warning' | 'danger' | 'neutral'

const TONE_COLOR = {
  success: 'success',
  warning: 'warning',
  danger: 'danger',
  neutral: 'default',
} as const

export function StatusPill({
  tone = 'neutral',
  children,
}: {
  tone?: StatusTone
  children: ReactNode
}) {
  return (
    <Chip color={TONE_COLOR[tone]} variant="soft" size="sm">
      {children}
    </Chip>
  )
}

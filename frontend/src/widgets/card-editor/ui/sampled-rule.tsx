import { Checkbox } from '@/shared/ui'

import type { CardField } from '../model/types'

/** Легенда статусов точки (строго функциональные цвета, DESIGN.md §1). */
const LEGEND: { label: string; token: string }[] = [
  { label: 'в работе', token: 'var(--pt-projected)' },
  { label: 'отобрана', token: 'var(--pt-sampled)' },
  { label: 'не отобрана', token: 'var(--pt-impossible)' },
]

/**
 * Правило «проба отобрана»: какие поля должны быть заполнены, чтобы точка стала
 * жёлтой (`sampled_rule.required`). Отдельно от обязательности — это разные вещи.
 */
export function SampledRule({
  fields,
  selected,
  onToggle,
}: {
  fields: CardField[]
  selected: string[]
  onToggle: (id: string, on: boolean) => void
}) {
  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-surface p-5">
      <h2 className="text-base font-semibold text-foreground">Правило «проба отобрана»</h2>
      <p className="text-[13px] text-muted">
        Точка становится «отобрана» (жёлтая), когда заполнены все отмеченные поля:
      </p>

      <div className="flex flex-col gap-2">
        {fields.map((f) => (
          <Checkbox
            key={f.id}
            isSelected={selected.includes(f.id)}
            onChange={(on) => onToggle(f.id, on)}
          >
            <Checkbox.Content>
              <Checkbox.Control>
                <Checkbox.Indicator />
              </Checkbox.Control>
              {f.name}
            </Checkbox.Content>
          </Checkbox>
        ))}
        {fields.length === 0 ? (
          <p className="text-sm text-muted">Добавьте поля, чтобы задать правило.</p>
        ) : null}
      </div>

      <div className="flex flex-wrap gap-4 border-t border-border pt-3">
        {LEGEND.map((l) => (
          <span key={l.label} className="flex items-center gap-1.5 text-[12px] text-muted">
            <span className="size-2.5 rounded-full" style={{ background: l.token }} />
            {l.label}
          </span>
        ))}
      </div>
    </div>
  )
}

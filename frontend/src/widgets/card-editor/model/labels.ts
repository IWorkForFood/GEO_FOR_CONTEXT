import type { CardField, DictKind, FieldType } from './types'

/** Ключ выбора типа в UI: `список + свой вариант` — это list+allowCustom. */
export type TypeChoice = 'text' | 'number' | 'list' | 'list_custom'

export const TYPE_CHOICES: { key: TypeChoice; label: string }[] = [
  { key: 'text', label: 'текст' },
  { key: 'number', label: 'число' },
  { key: 'list', label: 'список' },
  { key: 'list_custom', label: 'список + свой вариант' },
]

/** (type, allowCustom) → ключ выбора. */
export function toTypeChoice(type: FieldType, allowCustom: boolean): TypeChoice {
  if (type === 'list') return allowCustom ? 'list_custom' : 'list'
  return type
}

/** Ключ выбора → (type, allowCustom). */
export function fromTypeChoice(choice: TypeChoice): Pick<CardField, 'type' | 'allowCustom'> {
  if (choice === 'list') return { type: 'list', allowCustom: false }
  if (choice === 'list_custom') return { type: 'list', allowCustom: true }
  return { type: choice, allowCustom: false }
}

/** Подпись типа поля (чип в строке). */
export function typeLabel(field: Pick<CardField, 'type' | 'allowCustom'>): string {
  return TYPE_CHOICES.find((c) => c.key === toTypeChoice(field.type, field.allowCustom))!.label
}

export const DICT_KIND_LABEL: Record<DictKind, string> = {
  field_values: 'значения полей',
  not_sampled_reason: 'причины',
}

/** «6 значений» / «1 значение» — склонение по числу. */
export function valuesCountLabel(n: number): string {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return `${n} значение`
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return `${n} значения`
  return `${n} значений`
}

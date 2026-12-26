import type { CardField, CardModel } from '../model/types'
import { DictionariesPanel } from './dictionaries-panel'
import { FieldsPanel } from './fields-panel'
import { SampledRule } from './sampled-rule'

/** Новое предметное поле по умолчанию (текст, необязательное). */
function newField(): CardField {
  return {
    id: `f_${crypto.randomUUID().slice(0, 8)}`,
    name: 'Новое поле',
    type: 'text',
    required: false,
    allowCustom: false,
    dictionaryId: null,
    options: [],
  }
}

/**
 * Режим редактора:
 * - `library` (раздел `/card`) — ведём библиотеку: отдельная панель справочников
 *   (создание/значения/включение) рядом с полями.
 * - `project` (мастер создания) — библиотекой не управляем: поля и справочники «в одной
 *   плашке», у каждого поля-списка справочник выбирается из готовых (инлайн-селект в строке).
 */
export type CardEditorVariant = 'library' | 'project'

/**
 * Редактор карточки точки и справочников (Figma node 21:166). Контролируемый:
 * владеет только раскладкой и правилами обновления модели, данные — снаружи
 * (`value`/`onChange`). Используется в разделе `/card` и шагом мастера.
 */
export function CardEditor({
  value,
  onChange,
  variant = 'library',
}: {
  value: CardModel
  onChange: (next: CardModel) => void
  variant?: CardEditorVariant
}) {
  const showLibrary = variant === 'library'
  return (
    // @container на обёртке: вложенный grid решает про колонки по ширине РЕДАКТОРА (не
    // вьюпорта — слева сайдбар). Container query действует на потомков контейнера, поэтому
    // @container и @5xl: должны быть на разных элементах. Ниже @5xl строки «Предметных
    // полей» начинают переносить контролы — в этот момент схлопываемся в один столбец:
    // справочники и правило уходят вниз во всю ширину.
    <div className="@container">
      <div className="grid gap-4 @5xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <FieldsPanel
          fields={value.fields}
          dictionaries={value.dictionaries}
          onFieldsChange={(fields) => onChange({ ...value, fields })}
          onAdd={() => onChange({ ...value, fields: [...value.fields, newField()] })}
        />

        <div className="flex flex-col gap-4">
          {showLibrary ? (
            <DictionariesPanel
              dictionaries={value.dictionaries}
              onChange={(dictionaries) => {
                // Снимаем привязку у полей, чей справочник удалён.
                const ids = new Set(dictionaries.map((d) => d.id))
                const fields = value.fields.map((f) =>
                  f.dictionaryId && !ids.has(f.dictionaryId) ? { ...f, dictionaryId: null } : f,
                )
                onChange({ ...value, dictionaries, fields })
              }}
            />
          ) : null}
          <SampledRule
            fields={value.fields}
            selected={value.sampledRequired}
            onToggle={(id, on) =>
              onChange({
                ...value,
                sampledRequired: on
                  ? [...value.sampledRequired, id]
                  : value.sampledRequired.filter((x) => x !== id),
              })
            }
          />
        </div>
      </div>
    </div>
  )
}

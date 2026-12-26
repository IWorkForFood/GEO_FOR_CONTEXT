/**
 * Модель редактора «Карточка и справочники» (DESIGN.md, Figma node 21:166).
 *
 * Чистые типы без привязки к API: редактор контролируемый (`value` + `onChange`),
 * один и тот же используется и в разделе `/card` (базовый скелет), и шагом мастера
 * создания проекта. Поля ложатся на серверный контракт `app/project/forms.py`
 * (`FormField`: type/options/dictionary_id/allow_custom/required/order), справочники —
 * на `project.dictionary` / `dictionary_value`.
 */

/** Тип предметного поля карточки (совпадает с `FormField.type`). */
export type FieldType = 'number' | 'text' | 'list'

/** Вид справочника (совпадает с enum `project.dict_kind`). */
export type DictKind = 'field_values' | 'not_sampled_reason'

/** Значение справочника (строка `dictionary_value`). */
export interface DictValue {
  id: string
  code: string | null // код быстрого ввода (может не быть)
  value: string
  isEnabled: boolean
}

/** Справочник библиотеки: значения + вид + мягкое включение. */
export interface Dictionary {
  id: string
  name: string
  kind: DictKind
  isEnabled: boolean
  values: DictValue[]
}

/** Предметное поле карточки (настраивается пользователем). */
export interface CardField {
  id: string
  name: string
  type: FieldType
  required: boolean
  allowCustom: boolean // для type=list: разрешить своё значение помимо списка
  dictionaryId: string | null // привязка к справочнику (type=list)
  options: string[] // inline-варианты, если без справочника
}

/** Полная модель редактора: предметные поля + библиотека справочников + правило отбора. */
export interface CardModel {
  fields: CardField[] // порядок массива = порядок полей (order)
  dictionaries: Dictionary[]
  sampledRequired: string[] // id полей для статуса «проба отобрана»
}

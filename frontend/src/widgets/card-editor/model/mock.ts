import type { CardModel, DictValue } from './types'

/** Значения справочника из кодов/строк (все включены). */
function values(items: (string | [string, string])[]): DictValue[] {
  return items.map((it) => {
    const [code, value] = Array.isArray(it) ? it : [null, it]
    return { id: crypto.randomUUID(), code, value, isEnabled: true }
  })
}

/**
 * Базовый скелет карточки (Figma node 21:166) — стартовый набор, который раздел
 * `/card` предлагает при создании любого проекта. Используется как мок, пока нет
 * серверного `/catalog/*`.
 */
export function mockCardModel(): CardModel {
  const dOprob = crypto.randomUUID()
  const dLito = crypto.randomUUID()
  const dColor = crypto.randomUUID()
  const dReason = crypto.randomUUID()

  const fOprob = 'tip_oprobovaniya'
  const fLito = 'litologiya'
  const fPower = 'moshchnost'

  return {
    fields: [
      { id: fOprob, name: 'Тип опробования', type: 'list', required: true, allowCustom: false, dictionaryId: dOprob, options: [] },
      { id: fLito, name: 'Литология', type: 'list', required: true, allowCustom: true, dictionaryId: dLito, options: [] },
      { id: fPower, name: 'Мощность, м', type: 'number', required: true, allowCustom: false, dictionaryId: null, options: [] },
      { id: 'cvet_porody', name: 'Цвет породы', type: 'list', required: false, allowCustom: false, dictionaryId: dColor, options: [] },
      { id: 'opisanie', name: 'Описание обнажения', type: 'text', required: false, allowCustom: false, dictionaryId: null, options: [] },
      { id: 'krutizna', name: 'Крутизна склона', type: 'number', required: false, allowCustom: false, dictionaryId: null, options: [] },
    ],
    dictionaries: [
      {
        id: dOprob,
        name: 'Тип опробования',
        kind: 'field_values',
        isEnabled: true,
        values: values(['штуфное', 'бороздовое', 'точечное', 'задирковое', 'керновое', 'шлиховое']),
      },
      {
        id: dLito,
        name: 'Литология',
        kind: 'field_values',
        isEnabled: true,
        values: values(['песчаник', 'алевролит', 'аргиллит', 'известняк', 'доломит', 'гранит', 'диорит', 'базальт']),
      },
      {
        id: dColor,
        name: 'Цвет породы',
        kind: 'field_values',
        isEnabled: true,
        values: values(['серый', 'тёмно-серый', 'бурый', 'красно-бурый', 'зеленоватый', 'чёрный']),
      },
      {
        id: dReason,
        name: 'Причины неотбора',
        kind: 'not_sampled_reason',
        isEnabled: true,
        values: values(['нет коренных', 'задерновано', 'обводнено', 'осыпь', 'недоступно']),
      },
    ],
    sampledRequired: [fOprob, fLito, fPower],
  }
}

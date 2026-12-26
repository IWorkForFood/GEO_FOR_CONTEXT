import { useState } from 'react'

import { PageHeader } from '@/shared/ui'
import { CardEditor, mockCardModel } from '@/widgets/card-editor'
import type { CardModel } from '@/widgets/card-editor'

/**
 * Раздел «Карточка и справочники» — базовый скелет карточки точки и библиотека
 * справочников, которые предлагаются при создании любого проекта. Пока на моках
 * (локальное состояние); серверный `/catalog/*` подключим следующим шагом.
 */
export function CardPage() {
  const [model, setModel] = useState<CardModel>(mockCardModel)

  return (
    <div className="flex flex-col">
      <PageHeader title="Карточка и справочники" description="Базовый скелет точки - предлагается при создании проекта" />

      <div className="w-full px-4 py-6 sm:px-6 md:px-8">
        <CardEditor value={model} onChange={setModel} />
      </div>
    </div>
  )
}

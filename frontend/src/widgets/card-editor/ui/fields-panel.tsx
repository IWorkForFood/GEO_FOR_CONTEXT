import { useState } from 'react'

import { Button, Checkbox, Dropdown, Icon, Input, ListBox, Select, TextField } from '@/shared/ui'

import { fromTypeChoice, toTypeChoice, TYPE_CHOICES, typeLabel } from '../model/labels'
import type { CardField, Dictionary } from '../model/types'

/** Контроллер drag-and-drop перестановки полей (нативный HTML5 DnD, без зависимостей). */
type DragApi = {
  fromIndex: number | null
  overIndex: number | null
  start: (index: number) => void
  over: (index: number) => void
  drop: () => void
  end: () => void
}

/**
 * Прозрачная 1×1 картинка вместо дефолтного «снимка» строки, который браузер тащит за
 * курсором при нативном DnD. Порядок виден по подсветке строк, полупрозрачный призрак не нужен.
 */
let dragGhost: HTMLImageElement | null = null
function emptyDragImage(): HTMLImageElement {
  if (!dragGhost) {
    dragGhost = new Image()
    dragGhost.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
  }
  return dragGhost
}

/** Инлайн-выбор справочника для поля-списка (отдельный контрол, не пункт меню). */
function DictionarySelect({
  field,
  dictionaries,
  onChange,
}: {
  field: CardField
  dictionaries: Dictionary[]
  onChange: (next: CardField) => void
}) {
  const bound = dictionaries.find((d) => d.id === field.dictionaryId)
  return (
    <div className="flex items-center gap-2 pl-7">
      <span className="shrink-0 text-[12px] text-muted">Справочник</span>
      <Select
        selectedKey={field.dictionaryId ?? 'none'}
        onSelectionChange={(k) => onChange({ ...field, dictionaryId: k === 'none' ? null : String(k) })}
        aria-label="Справочник поля"
      >
        <Select.Trigger className="w-56">
          <Select.Value>{bound?.name ?? 'Без справочника'}</Select.Value>
          <Select.Indicator />
        </Select.Trigger>
        <Select.Popover>
          <ListBox>
            <ListBox.Item id="none" textValue="Без справочника">
              Без справочника
              <ListBox.ItemIndicator />
            </ListBox.Item>
            {dictionaries.map((d) => (
              <ListBox.Item key={d.id} id={d.id} textValue={d.name}>
                {d.name}
                <ListBox.ItemIndicator />
              </ListBox.Item>
            ))}
          </ListBox>
        </Select.Popover>
      </Select>
    </div>
  )
}

/** Строка предметного поля: drag-ручка, имя, тип, справочник, обязательность, меню. */
function FieldRow({
  field,
  index,
  dictionaries,
  drag,
  onChange,
  onDelete,
}: {
  field: CardField
  index: number
  dictionaries: Dictionary[]
  drag: DragApi
  onChange: (next: CardField) => void
  onDelete: () => void
}) {
  const [grabbed, setGrabbed] = useState(false)
  const isList = field.type === 'list'
  const isOver = drag.overIndex === index && drag.fromIndex !== index
  const isSource = drag.fromIndex === index

  return (
    <div
      draggable={grabbed}
      onDragStart={(e) => {
        e.dataTransfer.effectAllowed = 'move'
        e.dataTransfer.setDragImage(emptyDragImage(), 0, 0)
        drag.start(index)
      }}
      onDragOver={(e) => {
        e.preventDefault()
        drag.over(index)
      }}
      onDrop={(e) => {
        e.preventDefault()
        drag.drop()
      }}
      onDragEnd={() => {
        setGrabbed(false)
        drag.end()
      }}
      className={`flex flex-col gap-2 rounded-xl border bg-surface p-3 transition ${
        isSource ? 'opacity-50 ' : ''
      }${isOver ? 'border-accent ring-1 ring-accent' : 'border-border'}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span
          className="shrink-0 cursor-grab touch-none text-muted active:cursor-grabbing"
          title="Перетащите, чтобы изменить порядок"
          onPointerDown={() => setGrabbed(true)}
          onPointerUp={() => setGrabbed(false)}
        >
          <Icon name="grip" size={18} />
        </span>

        <div className="min-w-[140px] flex-1">
          <TextField
            value={field.name}
            onChange={(name) => onChange({ ...field, name })}
            aria-label="Название поля"
          >
            <Input />
          </TextField>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          <Select
            selectedKey={toTypeChoice(field.type, field.allowCustom)}
            onSelectionChange={(k) => onChange({ ...field, ...fromTypeChoice(String(k) as never) })}
            aria-label="Тип поля"
          >
            <Select.Trigger className="w-44">
              <Select.Value>{typeLabel(field)}</Select.Value>
              <Select.Indicator />
            </Select.Trigger>
            <Select.Popover>
              <ListBox>
                {TYPE_CHOICES.map((c) => (
                  <ListBox.Item key={c.key} id={c.key} textValue={c.label}>
                    {c.label}
                    <ListBox.ItemIndicator />
                  </ListBox.Item>
                ))}
              </ListBox>
            </Select.Popover>
          </Select>

          <Checkbox
            isSelected={field.required}
            onChange={(required) => onChange({ ...field, required })}
          >
            <Checkbox.Content>
              <Checkbox.Control>
                <Checkbox.Indicator />
              </Checkbox.Control>
              Обязательное
            </Checkbox.Content>
          </Checkbox>

          <Dropdown>
            <Dropdown.Trigger
              aria-label="Действия с полем"
              className="flex size-8 shrink-0 items-center justify-center rounded-lg text-muted outline-none transition hover:bg-surface-secondary hover:text-foreground data-[pressed]:bg-surface-secondary"
            >
              <Icon name="more" />
            </Dropdown.Trigger>
            <Dropdown.Popover>
              <Dropdown.Menu onAction={(key) => key === 'delete' && onDelete()}>
                <Dropdown.Item id="delete" textValue="Удалить поле" className="text-danger">
                  <Icon name="trash" size={16} />
                  Удалить поле
                </Dropdown.Item>
              </Dropdown.Menu>
            </Dropdown.Popover>
          </Dropdown>
        </div>
      </div>

      {isList ? (
        <DictionarySelect field={field} dictionaries={dictionaries} onChange={onChange} />
      ) : null}
    </div>
  )
}

/** Левая панель: предметные поля (настраиваются, порядок — перетаскиванием за ручку). */
export function FieldsPanel({
  fields,
  dictionaries,
  onFieldsChange,
  onAdd,
}: {
  fields: CardField[]
  dictionaries: Dictionary[]
  onFieldsChange: (next: CardField[]) => void
  onAdd: () => void
}) {
  const listDicts = dictionaries.filter((d) => d.kind === 'field_values')

  const [fromIndex, setFromIndex] = useState<number | null>(null)
  const [overIndex, setOverIndex] = useState<number | null>(null)

  const drag: DragApi = {
    fromIndex,
    overIndex,
    start: (i) => setFromIndex(i),
    over: (i) => setOverIndex((prev) => (prev === i ? prev : i)),
    drop: () => {
      if (fromIndex !== null && overIndex !== null && fromIndex !== overIndex) {
        const next = [...fields]
        const [moved] = next.splice(fromIndex, 1)
        next.splice(overIndex, 0, moved)
        onFieldsChange(next)
      }
    },
    end: () => {
      setFromIndex(null)
      setOverIndex(null)
    },
  }

  function patch(id: string, next: CardField) {
    onFieldsChange(fields.map((f) => (f.id === id ? next : f)))
  }

  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-surface p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-foreground">Поля карточки точки</h2>
        <Button variant="outline" size="sm" onPress={onAdd}>
          <Icon name="plus" size={16} />
          Добавить поле
        </Button>
      </div>

      <div className="flex flex-col gap-2">
        {fields.map((f, i) => (
          <FieldRow
            key={f.id}
            field={f}
            index={i}
            dictionaries={listDicts}
            drag={drag}
            onChange={(next) => patch(f.id, next)}
            onDelete={() => onFieldsChange(fields.filter((x) => x.id !== f.id))}
          />
        ))}
        {fields.length === 0 ? (
          <p className="px-1 py-2 text-sm text-muted">Пока нет предметных полей.</p>
        ) : null}
      </div>
    </div>
  )
}

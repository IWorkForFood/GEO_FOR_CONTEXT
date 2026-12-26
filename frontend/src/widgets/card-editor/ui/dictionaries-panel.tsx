import { useState } from 'react'

import {
  Button,
  Icon,
  Input,
  Label,
  ListBox,
  Modal,
  Select,
  Switch,
  TextField,
} from '@/shared/ui'

import { DICT_KIND_LABEL, valuesCountLabel } from '../model/labels'
import type { DictKind, Dictionary, DictValue } from '../model/types'

/** Тумблер (Switch) без подписи — для строки справочника/значения. */
function Toggle({
  isSelected,
  onChange,
  label,
}: {
  isSelected: boolean
  onChange: (v: boolean) => void
  label: string
}) {
  return (
    <Switch isSelected={isSelected} onChange={onChange} aria-label={label}>
      <Switch.Content>
        <Switch.Control>
          <Switch.Thumb />
        </Switch.Control>
      </Switch.Content>
    </Switch>
  )
}

/** Модалка значений справочника: код + значение + мягкое включение. */
function ValuesModal({
  dict,
  onChange,
  onClose,
}: {
  dict: Dictionary
  onChange: (next: Dictionary) => void
  onClose: () => void
}) {
  function patchValue(id: string, next: Partial<DictValue>) {
    onChange({ ...dict, values: dict.values.map((v) => (v.id === id ? { ...v, ...next } : v)) })
  }

  return (
    <Modal isOpen onOpenChange={(o) => (o ? null : onClose())}>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[520px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>{dict.name}</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <div className="flex flex-col gap-2">
                {dict.values.map((v) => (
                  <div key={v.id} className="flex items-center gap-2 rounded-xl border border-border p-2">
                    <div className="w-24 shrink-0">
                      <TextField
                        value={v.code ?? ''}
                        onChange={(code) => patchValue(v.id, { code: code.trim() === '' ? null : code })}
                        aria-label="Код"
                      >
                        <Input placeholder="код" />
                      </TextField>
                    </div>
                    <div className="min-w-0 flex-1">
                      <TextField
                        value={v.value}
                        onChange={(value) => patchValue(v.id, { value })}
                        aria-label="Значение"
                      >
                        <Input placeholder="значение" />
                      </TextField>
                    </div>
                    <Toggle
                      isSelected={v.isEnabled}
                      onChange={(isEnabled) => patchValue(v.id, { isEnabled })}
                      label="Включить значение"
                    />
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label="Удалить значение"
                      onPress={() =>
                        onChange({ ...dict, values: dict.values.filter((x) => x.id !== v.id) })
                      }
                    >
                      <Icon name="close" size={16} />
                    </Button>
                  </div>
                ))}
                {dict.values.length === 0 ? (
                  <p className="px-1 py-2 text-sm text-muted">Значений пока нет.</p>
                ) : null}
              </div>
            </Modal.Body>
            <Modal.Footer>
              <Button
                variant="outline"
                onPress={() =>
                  onChange({
                    ...dict,
                    values: [
                      ...dict.values,
                      { id: crypto.randomUUID(), code: null, value: '', isEnabled: true },
                    ],
                  })
                }
              >
                <Icon name="plus" size={16} />
                Добавить значение
              </Button>
              <Button slot="close">Готово</Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

/** Модалка создания нового справочника (имя + вид). */
function NewDictModal({
  onCreate,
  onClose,
}: {
  onCreate: (name: string, kind: DictKind) => void
  onClose: () => void
}) {
  const [name, setName] = useState('')
  const [kind, setKind] = useState<DictKind>('field_values')

  return (
    <Modal isOpen onOpenChange={(o) => (o ? null : onClose())}>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[420px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>Новый справочник</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <div className="flex flex-col gap-4">
                <TextField value={name} onChange={setName} autoFocus>
                  <Label>Название</Label>
                  <Input placeholder="Например, Литология" />
                </TextField>
                <Select selectedKey={kind} onSelectionChange={(k) => setKind(String(k) as DictKind)}>
                  <Label>Вид</Label>
                  <Select.Trigger>
                    <Select.Value />
                    <Select.Indicator />
                  </Select.Trigger>
                  <Select.Popover>
                    <ListBox>
                      <ListBox.Item id="field_values" textValue={DICT_KIND_LABEL.field_values}>
                        {DICT_KIND_LABEL.field_values}
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                      <ListBox.Item id="not_sampled_reason" textValue={DICT_KIND_LABEL.not_sampled_reason}>
                        {DICT_KIND_LABEL.not_sampled_reason}
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                    </ListBox>
                  </Select.Popover>
                </Select>
              </div>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">
                Отмена
              </Button>
              <Button
                isDisabled={name.trim() === ''}
                onPress={() => {
                  onCreate(name.trim(), kind)
                  onClose()
                }}
              >
                Создать
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

/** Правая панель: библиотека справочников с мягким включением и правкой значений. */
export function DictionariesPanel({
  dictionaries,
  onChange,
}: {
  dictionaries: Dictionary[]
  onChange: (next: Dictionary[]) => void
}) {
  const [editId, setEditId] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const editing = dictionaries.find((d) => d.id === editId) ?? null

  function patch(id: string, next: Dictionary) {
    onChange(dictionaries.map((d) => (d.id === id ? next : d)))
  }

  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-surface p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-foreground">Справочники</h2>
        <Button variant="outline" size="sm" onPress={() => setAdding(true)}>
          <Icon name="plus" size={16} />
          Новый
        </Button>
      </div>

      <div className="flex flex-col gap-2">
        {dictionaries.map((d) => (
          <div
            key={d.id}
            className="flex items-center gap-3 rounded-xl border border-border p-3"
          >
            <button
              type="button"
              onClick={() => setEditId(d.id)}
              className="min-w-0 flex-1 text-left outline-none"
            >
              <p className={`truncate text-sm font-medium ${d.isEnabled ? 'text-foreground' : 'text-muted'}`}>
                {d.name}
              </p>
              <p className="truncate text-[12px] text-muted">
                {DICT_KIND_LABEL[d.kind]} · {valuesCountLabel(d.values.length)}
              </p>
            </button>
            <Toggle
              isSelected={d.isEnabled}
              onChange={(isEnabled) => patch(d.id, { ...d, isEnabled })}
              label={`Включить справочник «${d.name}»`}
            />
          </div>
        ))}
        {dictionaries.length === 0 ? (
          <p className="px-1 py-2 text-sm text-muted">Справочников пока нет.</p>
        ) : null}
      </div>

      <p className="text-[12px] text-muted">
        Отключённые значения не предлагаются на телефоне, но остаются в заполненных карточках.
      </p>

      {editing ? (
        <ValuesModal
          dict={editing}
          onChange={(next) => patch(next.id, next)}
          onClose={() => setEditId(null)}
        />
      ) : null}
      {adding ? (
        <NewDictModal
          onClose={() => setAdding(false)}
          onCreate={(name, kind) =>
            onChange([
              ...dictionaries,
              { id: crypto.randomUUID(), name, kind, isEnabled: true, values: [] },
            ])
          }
        />
      ) : null}
    </div>
  )
}

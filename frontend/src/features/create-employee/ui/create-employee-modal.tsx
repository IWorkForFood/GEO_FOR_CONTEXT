import { useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { useEmployeesQuery } from '@/entities/employee'
import type { EmployeeCreate } from '@/entities/employee'
import {
  Alert,
  Button,
  Icon,
  Input,
  Label,
  Modal,
  Spinner,
  TextField,
} from '@/shared/ui'

/** Мутация TanStack Query, которой хватает данных нового человека. */
type CreateMutation = {
  mutateAsync: (body: EmployeeCreate) => Promise<unknown>
  reset: () => void
  isPending: boolean
  isError: boolean
  error: Error | null
}

/** ФИО к сравнимому виду, как на сервере (`project/executors.py`, `_normalize`). */
function normalizeName(name: string): string {
  return name.replaceAll('.', ' ').trim().toLowerCase().replace(/\s+/g, ' ')
}

/**
 * Модалка «Новый исполнитель» (управляемая, закрывается при успехе). Куда попадёт человек —
 * в реестр или сразу в проект, — решает переданная мутация `create`. Полный тёзка не мешает
 * создать нового, но о нём предупреждаем.
 */
export function CreateEmployeeModal({
  create,
  trigger,
  hint,
}: {
  create: CreateMutation
  trigger: string
  hint: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const [fullName, setFullName] = useState('')
  const [position, setPosition] = useState('')
  const roster = useEmployeesQuery()
  // `isPending` доходит до кнопки только со следующей отрисовкой: второе нажатие ловим сразу.
  const isSending = useRef(false)

  const name = normalizeName(fullName)
  const sameName = name ? (roster.data ?? []).filter((e) => normalizeName(e.full_name) === name) : []

  async function submit() {
    if (!fullName.trim() || isSending.current) return
    isSending.current = true
    try {
      await create.mutateAsync({ full_name: fullName.trim(), position: position.trim() || null })
      setOpen(false)
      setFullName('')
      setPosition('')
      create.reset()
    } catch {
      // Текст ошибки показывает форма (`create.error`).
    } finally {
      isSending.current = false
    }
  }

  return (
    <Modal isOpen={open} onOpenChange={setOpen}>
      <Button>
        <Icon name="plus" size={16} />
        {trigger}
      </Button>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[420px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>Новый исполнитель</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <form
                id="create-employee"
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault()
                  void submit()
                }}
              >
                <p className="text-[13px] text-muted">{hint}</p>
                <TextField value={fullName} onChange={setFullName} autoFocus isRequired>
                  <Label>ФИО</Label>
                  <Input placeholder="Иванов Иван Иванович" />
                </TextField>
                <TextField value={position} onChange={setPosition}>
                  <Label>Должность</Label>
                  <Input placeholder="геолог" />
                </TextField>
                {sameName.length > 0 ? (
                  <Alert status="warning">
                    <Alert.Indicator />
                    <Alert.Content>
                      <Alert.Title>Такое ФИО уже есть в общем списке</Alert.Title>
                      <Alert.Description>
                        {sameName.map((e) => (
                          <span key={e.id} className="block break-words">
                            {e.full_name} · {e.position ?? 'должность не указана'}
                            {e.projects.length > 0
                              ? ` · ${e.projects.map((p) => p.name).join(', ')}`
                              : null}
                          </span>
                        ))}
                        Создавайте нового, только если это другой человек.
                      </Alert.Description>
                    </Alert.Content>
                  </Alert>
                ) : null}
                {create.isError ? (
                  <Alert status="danger">
                    <Alert.Indicator />
                    <Alert.Content>
                      <Alert.Description>{create.error?.message}</Alert.Description>
                    </Alert.Content>
                  </Alert>
                ) : null}
              </form>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">
                Отмена
              </Button>
              <Button
                type="submit"
                form="create-employee"
                isDisabled={!fullName.trim() || create.isPending}
              >
                {create.isPending ? <Spinner size="sm" color="current" /> : null}
                Добавить
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

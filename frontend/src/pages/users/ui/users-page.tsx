import { useState } from 'react'

import {
  useClearEmployeeUserMutation,
  useEmployeesQuery,
  useSetEmployeeUserMutation,
} from '@/entities/employee'
import type { Employee } from '@/entities/employee'
import {
  useCreateUserMutation,
  useResetPasswordMutation,
  useUsersQuery,
} from '@/entities/user'
import type { UserAccount } from '@/entities/user'
import {
  Alert,
  Button,
  EmptyState,
  Icon,
  Input,
  Label,
  ListBox,
  Modal,
  PageHeader,
  Select,
  Spinner,
  StatusPill,
  Table,
  TextField,
} from '@/shared/ui'

import { DevicesSection } from './devices-section'

function statusPill(user: UserAccount) {
  if (!user.is_active) return <StatusPill tone="neutral">Отключён</StatusPill>
  if (user.must_change_pw) return <StatusPill tone="warning">Временный пароль</StatusPill>
  return <StatusPill tone="success">Активен</StatusPill>
}

function UsersTable({ users, empty }: { users: UserAccount[]; empty: string }) {
  if (users.length === 0) {
    return <p className="px-1 py-4 text-sm text-muted">{empty}</p>
  }
  return (
    <div className="rounded-xl border border-border bg-surface">
      <Table>
        <Table.ScrollContainer>
          <Table.Content aria-label="Учётки">
            <Table.Header>
              <Table.Column isRowHeader>Учётка</Table.Column>
              <Table.Column>Статус</Table.Column>
            </Table.Header>
            <Table.Body>
              {users.map((u) => (
                <Table.Row key={u.id}>
                  <Table.Cell>@{u.login}</Table.Cell>
                  <Table.Cell>{statusPill(u)}</Table.Cell>
                </Table.Row>
              ))}
            </Table.Body>
          </Table.Content>
        </Table.ScrollContainer>
      </Table>
    </div>
  )
}

/** Модалка сброса пароля геолога старшим геологом (задаёт временный пароль ≥ 8). */
function ResetPasswordModal({ user }: { user: UserAccount }) {
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const reset = useResetPasswordMutation()

  const tooShort = password.length > 0 && password.length < 8
  const canSubmit = password.length >= 8

  function submit() {
    reset.mutate(
      { userId: user.id, newPassword: password },
      {
        onSuccess: () => {
          setOpen(false)
          setPassword('')
          reset.reset()
        },
      },
    )
  }

  return (
    <Modal isOpen={open} onOpenChange={setOpen}>
      <Button variant="ghost" size="sm">
        <Icon name="shield" size={16} />
        Сбросить пароль
      </Button>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[420px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>Сброс пароля · @{user.login}</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <form
                id="reset-pw"
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (canSubmit) submit()
                }}
              >
                <p className="text-sm text-muted">
                  Задайте временный пароль. При следующем входе геолог должен будет его
                  сменить.
                </p>
                <TextField value={password} onChange={setPassword} autoFocus isInvalid={tooShort}>
                  <Label>Новый пароль</Label>
                  <Input type="password" placeholder="не короче 8 символов" autoComplete="new-password" />
                </TextField>
                {reset.isError ? (
                  <Alert status="danger">
                    <Alert.Indicator />
                    <Alert.Content>
                      <Alert.Description>{reset.error.message}</Alert.Description>
                    </Alert.Content>
                  </Alert>
                ) : null}
              </form>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">
                Отмена
              </Button>
              <Button type="submit" form="reset-pw" isDisabled={!canSubmit || reset.isPending}>
                {reset.isPending ? <Spinner size="sm" color="current" /> : null}
                Сбросить
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

/**
 * Строка геолога с привязкой исполнителя. Геолог видит проекты, где числится
 * привязанный исполнитель (1:1, `employee.user_id`). Можно сменить или отвязать.
 */
function GeologistRow({ user, employees }: { user: UserAccount; employees: Employee[] }) {
  const bound = employees.find((e) => e.user_id === user.id)
  const [picked, setPicked] = useState('')
  const setUser = useSetEmployeeUserMutation()
  const clearUser = useClearEmployeeUserMutation()

  const pending = setUser.isPending || clearUser.isPending
  const target = picked || bound?.id || ''
  const changed = !!target && target !== bound?.id
  const error = setUser.error ?? clearUser.error

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="min-w-0 truncate font-medium text-foreground">@{user.login}</span>
        <div className="flex shrink-0 items-center gap-1.5">
          {statusPill(user)}
          <ResetPasswordModal user={user} />
        </div>
      </div>
      <p className="text-sm">
        <span className="text-muted">Исполнитель: </span>
        {bound ? (
          <span className="font-medium text-foreground">{bound.full_name}</span>
        ) : (
          <span className="text-muted">не привязан</span>
        )}
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-[200px] flex-1">
          <Select
            selectedKey={target || null}
            onSelectionChange={(k) => setPicked(k ? String(k) : '')}
            placeholder="Выберите исполнителя"
          >
            <Label>Привязать исполнителя</Label>
            <Select.Trigger>
              <Select.Value />
              <Select.Indicator />
            </Select.Trigger>
            <Select.Popover>
              <ListBox>
                {employees.map((e) => (
                  <ListBox.Item key={e.id} id={e.id} textValue={e.full_name}>
                    {e.full_name}
                    {e.user_id && e.user_id !== user.id ? ' · у другого геолога' : ''}
                    <ListBox.ItemIndicator />
                  </ListBox.Item>
                ))}
              </ListBox>
            </Select.Popover>
          </Select>
        </div>
        <Button
          isDisabled={!changed || pending}
          onPress={() => {
            if (target) setUser.mutate({ employeeId: target, userId: user.id })
          }}
        >
          {setUser.isPending ? <Spinner size="sm" color="current" /> : null}
          Привязать
        </Button>
        {bound ? (
          <Button
            variant="secondary"
            isDisabled={pending}
            onPress={() => {
              setPicked('')
              clearUser.mutate(bound.id)
            }}
          >
            Отвязать
          </Button>
        ) : null}
      </div>
      {error ? <p className="text-sm text-danger">{error.message}</p> : null}
    </div>
  )
}

/** Список геологов с управлением их привязкой к исполнителям (видимость проектов). */
function GeologistAccessList({ geologists }: { geologists: UserAccount[] }) {
  const employees = useEmployeesQuery()

  if (geologists.length === 0) {
    return <p className="px-1 py-4 text-sm text-muted">Учётки геологов пока нет.</p>
  }
  if (employees.isPending) {
    return (
      <div className="flex justify-center py-6">
        <Spinner size="sm" color="accent" />
      </div>
    )
  }
  if (employees.isError) {
    return <p className="px-1 py-4 text-sm text-danger">Не удалось загрузить исполнителей.</p>
  }
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {geologists.map((u) => (
        <GeologistRow key={u.id} user={u} employees={employees.data} />
      ))}
    </div>
  )
}

/** Модалка «Новая учётка» (логин, пароль ≥ 8, роль). */
function AddUserModal() {
  const [open, setOpen] = useState(false)
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('senior_geologist')
  const create = useCreateUserMutation()

  const tooShort = password.length > 0 && password.length < 8
  const canSubmit = login.trim().length > 0 && password.length >= 8

  function submit() {
    create.mutate(
      { login: login.trim(), password, role_code: role },
      {
        onSuccess: () => {
          setOpen(false)
          setLogin('')
          setPassword('')
          create.reset()
        },
      },
    )
  }

  return (
    <Modal isOpen={open} onOpenChange={setOpen}>
      <Button>
        <Icon name="plus" size={16} />
        Добавить учётку
      </Button>
      <Modal.Backdrop>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[420px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>Новая учётка</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <form
                id="add-user"
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (canSubmit) submit()
                }}
              >
                <TextField value={login} onChange={setLogin} autoFocus isRequired>
                  <Label>Логин</Label>
                  <Input placeholder="geolog2" autoComplete="off" />
                </TextField>
                <TextField
                  value={password}
                  onChange={setPassword}
                  isInvalid={tooShort}
                >
                  <Label>Пароль</Label>
                  <Input type="password" placeholder="не короче 8 символов" autoComplete="new-password" />
                </TextField>
                <Select
                  selectedKey={role}
                  onSelectionChange={(k) => setRole(String(k))}
                >
                  <Label>Роль</Label>
                  <Select.Trigger>
                    <Select.Value />
                    <Select.Indicator />
                  </Select.Trigger>
                  <Select.Popover>
                    <ListBox>
                      <ListBox.Item id="senior_geologist" textValue="Старший геолог">
                        Старший геолог
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                      <ListBox.Item id="geologist" textValue="Геолог">
                        Геолог
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                    </ListBox>
                  </Select.Popover>
                </Select>
                {create.isError ? (
                  <Alert status="danger">
                    <Alert.Indicator />
                    <Alert.Content>
                      <Alert.Description>{create.error.message}</Alert.Description>
                    </Alert.Content>
                  </Alert>
                ) : null}
              </form>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">
                Отмена
              </Button>
              <Button type="submit" form="add-user" isDisabled={!canSubmit || create.isPending}>
                {create.isPending ? <Spinner size="sm" color="current" /> : null}
                Создать
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </Modal>
  )
}

/** Управление учётными записями, доступом геологов и привязкой телефонов. */
export function UsersPage() {
  const { data, isPending, isError, refetch, isFetching } = useUsersQuery()

  const seniors = data?.filter((u) => u.role_code === 'senior_geologist') ?? []
  const geologists = data?.filter((u) => u.role_code !== 'senior_geologist') ?? []

  return (
    <div className="flex flex-col">
      <PageHeader title="Пользователи" description="Учётные записи и права доступа">
        <AddUserModal />
      </PageHeader>

      <div className="flex w-full flex-col gap-6 px-4 py-6 sm:px-6 md:px-8">
        {isPending ? (
          <div className="flex items-center justify-center gap-3 py-24 text-muted">
            <Spinner color="accent" />
            Загрузка…
          </div>
        ) : isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Нет доступа к списку пользователей</Alert.Title>
              <Alert.Description>
                Нужны права старшего геолога.
              </Alert.Description>
              <Button
                className="mt-2"
                size="sm"
                variant="secondary"
                onPress={() => refetch()}
                isDisabled={isFetching}
              >
                Повторить
              </Button>
            </Alert.Content>
          </Alert>
        ) : data.length === 0 ? (
          <div className="rounded-xl border border-border bg-surface">
            <EmptyState
              icon={<Icon name="shield" />}
              title="Учёток нет"
              description="Создайте первого старшего геолога."
            />
          </div>
        ) : (
          <>
            <section className="flex flex-col gap-3">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
                Старшие геологи · {seniors.length}
              </h2>
              <UsersTable users={seniors} empty="Нет старших геологов." />
            </section>
            <section className="flex flex-col gap-3">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
                Геологи · {geologists.length}
              </h2>
              <p className="-mt-1 text-[13px] text-muted">
                Привяжите исполнителя к геологу — он будет видеть проекты, где этот
                исполнитель числится.
              </p>
              <GeologistAccessList geologists={geologists} />
            </section>
            <DevicesSection geologists={geologists.filter((u) => u.is_active)} />
          </>
        )}
      </div>
    </div>
  )
}

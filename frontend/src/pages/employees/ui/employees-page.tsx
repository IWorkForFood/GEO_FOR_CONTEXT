import { useState } from 'react'

import {
  useCreateEmployeeMutation,
  useEmployeesQuery,
} from '@/entities/employee'
import type { Employee } from '@/entities/employee'
import { CreateEmployeeModal } from '@/features/create-employee'
import { PendingExecutorsPanel } from '@/features/resolve-executor'
import {
  Alert,
  Button,
  EmptyState,
  Icon,
  PageHeader,
  SearchField,
  Spinner,
  StatusPill,
  Table,
} from '@/shared/ui'

function statusPill(status: Employee['status']) {
  return status === 'confirmed' ? (
    <StatusPill tone="success">Подтверждён</StatusPill>
  ) : (
    <StatusPill tone="warning">Ожидает</StatusPill>
  )
}

/**
 * Реестр исполнителей (INVENTORY: /ui/employees). Поиск, разбор пришедших с телефона
 * (объединить или создать нового), добавление. Состояния: загрузка/ошибка/пустое.
 */
export function EmployeesPage() {
  const [query, setQuery] = useState('')
  const { data, isPending, isError, refetch, isFetching } = useEmployeesQuery()
  const create = useCreateEmployeeMutation()

  const q = query.trim().toLowerCase()
  const rows =
    data?.filter(
      (e) => !q || `${e.full_name} ${e.position ?? ''}`.toLowerCase().includes(q),
    ) ?? []

  return (
    <div className="flex flex-col">
      <PageHeader title="Исполнители" description="Общий реестр исполнителей сервера">
        <CreateEmployeeModal
          create={create}
          trigger="Добавить"
          hint="Попадёт только в общий список. Чтобы сразу включить человека в проект, создайте его на странице проекта, в разделе «Исполнители»."
        />
      </PageHeader>

      <div className="w-full px-4 py-6 sm:px-6 md:px-8">
        {isPending ? (
          <div className="flex items-center justify-center gap-3 py-24 text-muted">
            <Spinner color="accent" />
            Загрузка…
          </div>
        ) : isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Не удалось загрузить исполнителей</Alert.Title>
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
              icon={<Icon name="users" />}
              title="Реестр пуст"
              description="Добавьте первого исполнителя."
            />
          </div>
        ) : (
          <div className="flex flex-col gap-5">
            <PendingExecutorsPanel />

            <div className="flex items-center justify-between gap-3">
              <SearchField className="min-w-0 flex-1 max-w-sm" value={query} onChange={setQuery} aria-label="Поиск исполнителей">
                <SearchField.Group className="h-11">
                  <SearchField.SearchIcon />
                  <SearchField.Input placeholder="Поиск по ФИО или должности" />
                  <SearchField.ClearButton aria-label="Очистить поиск" />
                </SearchField.Group>
              </SearchField>
              <span className="text-[13px] text-muted">Всего: {data.length}</span>
            </div>

            {rows.length === 0 ? (
              <p className="px-1 py-6 text-sm text-muted">Ничего не найдено.</p>
            ) : (
              <div className="rounded-xl border border-border bg-surface">
                <Table>
                  <Table.ScrollContainer>
                    <Table.Content aria-label="Исполнители">
                      <Table.Header>
                        <Table.Column isRowHeader>ФИО</Table.Column>
                        <Table.Column>Должность</Table.Column>
                        <Table.Column>Статус</Table.Column>
                      </Table.Header>
                      <Table.Body>
                        {rows.map((e) => (
                          <Table.Row key={e.id}>
                            <Table.Cell>{e.full_name}</Table.Cell>
                            <Table.Cell>{e.position ?? '—'}</Table.Cell>
                            <Table.Cell>{statusPill(e.status)}</Table.Cell>
                          </Table.Row>
                        ))}
                      </Table.Body>
                    </Table.Content>
                  </Table.ScrollContainer>
                </Table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

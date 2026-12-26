import { Fragment, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router'

import { useProjectsQuery } from '@/entities/project'
import { useEmployeesQuery } from '@/entities/employee'
import { CreateEmployeeModal } from '@/features/create-employee'
import { PendingExecutorsPanel } from '@/features/resolve-executor'
import {
  Alert,
  Button,
  Chip,
  Icon,
  Input,
  Label,
  ListBox,
  Select,
  Spinner,
  StatusPill,
  TextField,
} from '@/shared/ui'
import type { IconName } from '@/shared/ui'
import { ProjectMap } from '@/widgets/project-map'

import {
  actualPosition, observationCrew, observationMap, observationName, phoneDetails, withActualPositions, withProfiles,
} from '../model/field-points'
import { PointPhotos } from './point-photos'
import {
  useAddProjectEmployee,
  useCardForm,
  usePlannedPoints,
  useProjectEmployees,
  useProjectGeojson,
  useRecordHistory,
  useRecords,
  useRouteGeojson,
  useRoutes,
  useUpdatePlannedPoint,
} from '../model/queries'
import { MapLegend, PointMarker } from './map-legend'
import { ProjectHeader } from './project-header'
import type {
  CardField,
  Georoute,
  Observation,
  PlannedPoint,
  ProjectEmployee,
  RecordHistoryEntry,
  SamplingRecord,
} from '../model/queries'

const POINT_STATUS: Record<string, string> = {
  sampled: 'отобрана',
  not_sampled: 'отбор невозможен',
  in_progress: 'в работе',
  planned: 'проектная',
  observation: 'наблюдение',
}

type StatusTone = 'success' | 'warning' | 'danger' | 'neutral'

function statusTone(status: string): StatusTone {
  if (status === 'sampled') return 'success'
  if (status === 'not_sampled') return 'danger'
  if (status === 'in_progress') return 'warning'
  return 'neutral'
}

function statusLabel(status: string): string {
  return POINT_STATUS[status] ?? status
}

/** Статусы геомаршрута (RouteStatus на бэке). */
const ROUTE_STATUS: Record<string, string> = {
  processing: 'в работе',
  moderation: 'на проверке',
  closed: 'завершён',
}

function routeStatusTone(status: string): StatusTone {
  if (status === 'closed') return 'success'
  if (status === 'moderation') return 'neutral'
  return 'warning'
}

const DATE = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium' })

function formatDate(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : DATE.format(d)
}

/** Подписи служебных полей в истории (остальные — из формы карточки). */
const HISTORY_FIELD_LABELS: Record<string, string> = {
  status: 'Статус',
  not_sampled_reason: 'Причина неотбора',
  executors: 'Исполнители',
  _prognoz: 'Полевые данные',
}

const DATE_TIME = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

function formatWhen(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : DATE_TIME.format(d)
}

/** Значение поля карточки в читаемый вид (булево → да/нет, пусто → прочерк). */
function formatValue(v: unknown): string {
  if (typeof v === 'boolean') return v ? 'да' : 'нет'
  if (v == null || v === '') return '—'
  if (Array.isArray(v)) return v.map(formatValue).join(', ')
  if (typeof v === 'object') {
    return Object.entries(v).map(([key, value]) => `${key}: ${formatValue(value)}`).join('; ')
  }
  return String(v)
}

/** Кто сделал правку: десктоп — логин, телефон — метка устройства. */
function actorLabel(h: RecordHistoryEntry): string {
  if (h.source === 'desktop') return `Десктоп · ${h.user_login ?? 'неизвестно'}`
  return `Телефон · ${h.device_label ?? 'неизвестно'}`
}

/** Боковая панель: уровень навигации (меню → список/исполнители → деталь точки). */
type PanelView =
  | { kind: 'menu' }
  | { kind: 'points' }
  | { kind: 'routes' }
  | { kind: 'employees' }
  | { kind: 'point'; pointId: string }

/** Все UUID, которыми исполнитель подписан в полевых данных: `employee.id` и alias телефонов. */
function executorIds(e: ProjectEmployee): string[] {
  return [e.id, ...e.alias_ids]
}

/**
 * ФИО по UUID из полевых данных (незнакомый → «—»). Одного человека, подписанного двумя
 * своими ID (после объединения исполнителей), показываем один раз, однофамильцев — обоих.
 */
function executorNames(ids: string[], employees: ProjectEmployee[]): string[] {
  const names = new Map<string, string>()
  for (const id of ids) {
    const person = employees.find((e) => executorIds(e).includes(id))
    names.set(person?.id ?? id, person?.full_name ?? '—')
  }
  return [...names.values()]
}

type PointRow = { status: string; executorNames: string[] } & (
  | { point: PlannedPoint; record?: SamplingRecord; route?: never }
  | { point: { id: string; name: string }; record: Observation; route: Georoute }
)

function observationRow(record: Observation, route: Georoute, employees: ProjectEmployee[]): PointRow {
  return {
    point: { id: record.id, name: observationName(record) },
    record,
    route,
    status: 'observation',
    executorNames: executorNames(observationCrew(record, route), employees),
  }
}

function PointButton({ row, onOpen }: { row: PointRow; onOpen: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(row.point.id)}
      className="flex w-full items-center gap-3 rounded-xl px-2 py-3 text-left transition hover:bg-surface-secondary"
    >
      <PointMarker status={row.status} />
      <span className="min-w-0 flex-1">
        <span className="block break-words text-sm font-medium text-foreground">{row.point.name}</span>
        <span className="block break-words text-xs text-muted">
          {row.executorNames.join(', ') || 'Исполнитель не указан'}
          {!row.route && ` · пикет ${row.point.picket_no}`}
        </span>
        {row.route && (
          <span className="block text-xs text-muted">{formatWhen(row.record.documented_at)}</span>
        )}
      </span>
      {row.route ? <Icon name="chevronDown" size={16} className="-rotate-90 text-muted" /> : (
        <StatusPill tone={statusTone(row.status)}>{statusLabel(row.status)}</StatusPill>
      )}
    </button>
  )
}

/**
 * Собирает проектные точки с их карточками и именами исполнителей. Статус и
 * исполнители берём из карточки опробования (нет карточки — точка «проектная»).
 * UUID исполнителя (`employee.id` или alias телефона) разрешаем в ФИО по списку
 * исполнителей проекта (незнакомый → «—»).
 */
function usePointModel(projectId: string) {
  const points = usePlannedPoints(projectId)
  const records = useRecords(projectId)
  const employees = useProjectEmployees(projectId)
  const routes = useRoutes(projectId)

  const rows = useMemo<PointRow[]>(() => {
    const planned = (points.data ?? []).map((point) => {
      const record = records.data?.get(point.id)
      const names = executorNames(record?.executors ?? [], employees.data ?? [])
      // Ранние версии телефона писали ФИО вместо UUID. Это подпись, не связь с реестром.
      const legacy = record && phoneDetails(record).executor
      if (!names.length && typeof legacy === 'string') {
        for (const name of legacy.split(/[,;\n]/).map((s) => s.trim())) {
          if (name && !/^[\da-f-]{36}$/i.test(name)) names.push(name)
        }
      }
      return {
        point,
        record,
        status: record?.status ?? 'planned',
        executorNames: names,
      }
    })
    const observations = (routes.data ?? []).flatMap((route) =>
      route.observations.map((point) => observationRow(point, route, employees.data ?? [])),
    )
    return [...planned, ...observations]
  }, [points.data, records.data, employees.data, routes.data])

  return {
    rows,
    employees,
    isPending: points.isPending || records.isPending || routes.isPending,
    isError: !rows.length && (points.isError || records.isError || routes.isError),
  }
}

/** Шапка панели: кнопка «назад» (на вложенных уровнях) + заголовок. */
function PanelHeader({ title, onBack }: { title: string; onBack?: () => void }) {
  return (
    <div className="flex min-h-16 shrink-0 items-center gap-2 border-b border-border px-4 py-3">
      {onBack && (
        <Button isIconOnly variant="ghost" size="sm" className="rounded-full bg-surface-secondary" onPress={onBack} aria-label="Назад">
          <Icon name="chevronDown" size={18} className="rotate-90" />
        </Button>
      )}
      <h2 className="truncate text-lg font-semibold tracking-tight text-foreground" title={title}>{title}</h2>
    </div>
  )
}

/** Корневое меню панели: пункты «Проектные точки» и «Исполнители». */
function MenuView({
  projectId,
  mode,
  onOpen,
}: {
  projectId: string
  mode: string
  onOpen: (view: PanelView) => void
}) {
  const points = usePlannedPoints(projectId)
  const employees = useProjectEmployees(projectId)
  const routes = useRoutes(projectId)
  const records = useRecords(projectId)
  const geology = mode === 'geological'
  const latestRoute = routes.data?.at(-1)
  const counts = useMemo(() => {
    const result: Record<string, number> = {}
    for (const point of points.data ?? []) {
      const status = records.data?.get(point.id)?.status ?? 'planned'
      result[status] = (result[status] ?? 0) + 1
    }
    return result
  }, [points.data, records.data])
  const items: { view: PanelView; icon: IconName; label: string; count?: number }[] = [
    {
      view: { kind: 'points' }, icon: 'map', label: geology ? 'Точки наблюдения' : 'Проектные точки',
      count: points.data && (routes.data || !geology)
        ? points.data.length + (routes.data ?? []).reduce((n, route) => n + route.observations.length, 0)
        : undefined,
    },
    ...(geology ? [{ view: { kind: 'routes' } as const, icon: 'route' as const, label: 'Маршруты', count: routes.data?.length }] : []),
    { view: { kind: 'employees' }, icon: 'users', label: 'Исполнители', count: employees.data?.length },
  ]

  return (
    <div className="flex min-h-0 flex-col">
      <PanelHeader title="Обзор проекта" />
      <div className="min-h-0 overflow-y-auto p-3">
        <nav className="flex flex-col gap-1" aria-label="Разделы проекта">
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              onClick={() => onOpen(item.view)}
              className="flex items-center gap-3 rounded-xl px-2 py-2.5 text-left transition hover:bg-surface-secondary"
            >
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent">
                <Icon name={item.icon} />
              </span>
              <span className="min-w-0 flex-1 text-sm font-semibold text-foreground">{item.label}</span>
              <span className="text-sm tabular-nums text-muted">{item.count ?? '…'}</span>
              <Icon name="chevronDown" size={16} className="-rotate-90 text-muted" />
            </button>
          ))}
        </nav>
        {!geology && points.isSuccess && records.isSuccess && (
          <section className="mt-4 rounded-xl bg-background p-4">
            <h3 className="mb-3 text-sm font-semibold">Состояние точек</h3>
            {['planned', 'in_progress', 'sampled', 'not_sampled'].map((status) => (
              <div key={status} className="flex items-center gap-2 py-1.5 text-sm">
                <PointMarker status={status} />
                <span className="flex-1 text-muted first-letter:uppercase">{statusLabel(status)}</span>
                <span className="font-medium tabular-nums">{counts[status] ?? 0}</span>
              </div>
            ))}
          </section>
        )}
        {geology && routes.data?.length ? (
          <section className="mt-4 rounded-xl bg-background p-4">
            <h3 className="mb-3 text-sm font-semibold">Последний маршрут</h3>
            <p className="break-words text-sm font-medium">{routes.data.at(-1)?.route_no}</p>
            <p className="mt-1 text-xs text-muted">{routePeriod(routes.data[routes.data.length - 1])}</p>
            <p className="mt-2 text-sm text-muted">
              {executorNames(routes.data.at(-1)?.executors ?? [], employees.data ?? []).join(', ') || 'Исполнители не указаны'}
            </p>
          </section>
        ) : null}
      </div>
    </div>
  )
}

/** Список точек с фильтрами по исполнителю/статусу и поиском по имени. */
function PointsView({
  projectId,
  onBack,
  onOpenPoint,
}: {
  projectId: string
  onBack: () => void
  onOpenPoint: (pointId: string) => void
}) {
  const { rows, employees, isPending, isError } = usePointModel(projectId)
  const [query, setQuery] = useState('')
  const [executor, setExecutor] = useState('')
  const [status, setStatus] = useState('')

  const statusOptions = useMemo(() => {
    const present = new Set(rows.map((r) => r.status))
    return Object.keys(POINT_STATUS).filter((s) => present.has(s))
  }, [rows])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    const selected = employees.data?.find((e) => e.id === executor)
    const ids = selected ? executorIds(selected) : [executor]
    return rows.filter((r) => {
      if (q && !r.point.name.toLowerCase().includes(q)) return false
      if (status && r.status !== status) return false
      const crew = r.route ? observationCrew(r.record, r.route) : r.record?.executors ?? []
      if (executor && !crew.some((id) => ids.includes(id))) return false
      return true
    })
  }, [rows, employees.data, query, status, executor])

  return (
    <div className="flex min-h-0 flex-col">
      <PanelHeader title="Проектные точки" onBack={onBack} />

      <div className="flex flex-col gap-2 border-b border-border p-3">
        <TextField value={query} onChange={setQuery} aria-label="Поиск по имени">
          <Input placeholder="Поиск по имени" />
        </TextField>
        <div className="flex gap-2">
          <div className="min-w-0 flex-1">
            <Select
              selectedKey={executor || 'all'}
              onSelectionChange={(k) => setExecutor(k === 'all' ? '' : String(k))}
              aria-label="Исполнитель"
            >
              <Select.Trigger>
                <Select.Value />
                <Select.Indicator />
              </Select.Trigger>
              <Select.Popover>
                <ListBox>
                  <ListBox.Item id="all" textValue="Все исполнители">
                    Все исполнители
                    <ListBox.ItemIndicator />
                  </ListBox.Item>
                  {(employees.data ?? []).map((e) => (
                    <ListBox.Item key={e.id} id={e.id} textValue={e.full_name}>
                      {e.full_name}
                      <ListBox.ItemIndicator />
                    </ListBox.Item>
                  ))}
                </ListBox>
              </Select.Popover>
            </Select>
          </div>
          <div className="min-w-0 flex-1">
            <Select
              selectedKey={status || 'all'}
              onSelectionChange={(k) => setStatus(k === 'all' ? '' : String(k))}
              aria-label="Статус"
            >
              <Select.Trigger>
                <Select.Value />
                <Select.Indicator />
              </Select.Trigger>
              <Select.Popover>
                <ListBox>
                  <ListBox.Item id="all" textValue="Все статусы">
                    Все статусы
                    <ListBox.ItemIndicator />
                  </ListBox.Item>
                  {statusOptions.map((s) => (
                    <ListBox.Item key={s} id={s} textValue={statusLabel(s)}>
                      {statusLabel(s)}
                      <ListBox.ItemIndicator />
                    </ListBox.Item>
                  ))}
                </ListBox>
              </Select.Popover>
            </Select>
          </div>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {isPending ? (
          <div className="flex justify-center py-8">
            <Spinner size="sm" color="accent" />
          </div>
        ) : isError ? (
          <p className="text-sm text-danger">Ошибка загрузки точек.</p>
        ) : filtered.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">Ничего не найдено.</p>
        ) : (
          <ul className="flex flex-col gap-1.5">
            {filtered.map((r) => (
              <li key={r.point.id}>
                <PointButton row={r} onOpen={onOpenPoint} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

/** Подпись поля в истории/карточке: из формы по id, иначе служебная или сам ключ. */
function labelOf(fields: CardField[] | undefined, key: string): string {
  const field = fields?.find((f) => f.id === key)
  return field?.name ?? HISTORY_FIELD_LABELS[key] ?? key
}

/** Значения карточки опробования, подписанные полями формы. */
function CardValuesSection({
  record,
  fields,
}: {
  record: SamplingRecord | Observation
  fields: CardField[] | undefined
}) {
  const details = phoneDetails(record)
  const entries = Object.entries(record.values ?? {}).filter(
    ([key, v]) => key !== '_prognoz' && v != null && v !== '',
  )
  const description = 'point_no' in record ? record.description ?? details.description : details.description
  if (typeof description === 'string' && description.trim()) {
    entries.push(['Описание', description])
  }
  if (typeof details.altitude === 'number') entries.push(['Высота, м', details.altitude])
  if (typeof details.accuracy === 'number') entries.push(['Точность, м', details.accuracy])
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">Карточка</h3>
      {entries.length === 0 ? (
        <p className="text-sm text-muted">Поля карточки не заполнены.</p>
      ) : (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 rounded-xl border border-border bg-surface p-3 text-sm">
          {entries.map(([key, v]) => (
            <Fragment key={key}>
              <dt className="text-muted">{labelOf(fields, key)}</dt>
              <dd className="break-words text-right text-foreground">{formatValue(v)}</dd>
            </Fragment>
          ))}
        </dl>
      )}
    </section>
  )
}

/** История версий карточки: кто, когда и какие поля изменил. */
function HistorySection({
  history,
  fields,
}: {
  history: {
    data?: RecordHistoryEntry[]
    isPending: boolean
    isError: boolean
  }
  fields: CardField[] | undefined
}) {
  const entries = history.data ?? []
  return (
    <section className="flex flex-col gap-2 border-t border-border pt-3">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">История изменений</h3>
      {history.isPending ? (
        <div className="flex justify-center py-3">
          <Spinner size="sm" color="accent" />
        </div>
      ) : history.isError ? (
        <p className="text-sm text-danger">Не удалось загрузить историю.</p>
      ) : entries.length === 0 ? (
        <p className="text-sm text-muted">Пока нет изменений.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {entries.map((h) => (
            <li
              key={h.record_version}
              className="rounded-lg border border-border bg-surface px-3 py-2 text-sm"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-foreground">Версия {h.record_version}</span>
                <span className="shrink-0 text-xs text-muted">{formatWhen(h.changed_at)}</span>
              </div>
              <div className="text-xs text-muted">{actorLabel(h)}</div>
              {h.changed_fields.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {h.changed_fields.map((f) => (
                    <Chip key={f} variant="soft" size="sm">
                      {labelOf(fields, f)}
                    </Chip>
                  ))}
                </div>
              ) : (
                <div className="mt-0.5 text-xs text-muted">карточка создана</div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Детали одной точки: статус, кто отобрал / причина / «ещё не отобрана». */
function PointDetailView({
  projectId,
  pointId,
  onBack,
  onMove,
  isMoving,
}: {
  projectId: string
  pointId: string
  onBack: () => void
  onMove: () => void
  isMoving: boolean
}) {
  const { rows, isPending, isError } = usePointModel(projectId)
  const update = useUpdatePlannedPoint(projectId)
  const row = rows.find((r) => r.point.id === pointId)
  const cardForm = useCardForm(projectId)
  const history = useRecordHistory(row?.route ? null : row?.record?.id ?? null)

  const [draft, setDraft] = useState<string | null>(null)
  const current = draft ?? row?.point.name ?? ''
  const dirty = row ? current.trim().length > 0 && current.trim() !== row.point.name : false

  if (isPending) {
    return (
      <div className="flex flex-col">
        <PanelHeader title="Точка" onBack={onBack} />
        <div className="flex justify-center py-8">
          <Spinner size="sm" color="accent" />
        </div>
      </div>
    )
  }
  if (isError || !row) {
    return (
      <div className="flex flex-col">
        <PanelHeader title="Точка" onBack={onBack} />
        <p className="p-4 text-sm text-danger">Точка не найдена.</p>
      </div>
    )
  }

  const position = row.record && actualPosition(row.record)
  return (
    <div className="flex min-h-0 flex-col">
      <PanelHeader title={row.point.name} onBack={onBack} />
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
        <StatusPill tone={statusTone(row.status)}>{statusLabel(row.status)}</StatusPill>

        <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
          {row.route ? (
            <>
              <dt className="text-muted">Маршрут</dt>
              <dd className="break-words text-right text-foreground">{row.route.route_no}</dd>
              <dt className="text-muted">Время наблюдения</dt>
              <dd className="text-right text-foreground">{formatWhen(row.record.documented_at)}</dd>
            </>
          ) : (
            <>
              <dt className="text-muted">Профиль</dt>
              <dd className="text-right text-foreground">{row.point.profile_no}</dd>
              <dt className="text-muted">Пикет</dt>
              <dd className="text-right text-foreground">{row.point.picket_no}</dd>
            </>
          )}
          {position ? (
            <>
              <dt className="text-muted">Факт · WGS 84</dt>
              <dd className="text-right font-mono text-foreground">
                {position[1].toFixed(6)}, {position[0].toFixed(6)}
              </dd>
            </>
          ) : null}
          {!row.route && row.record ? (
            <>
              <dt className="text-muted">Проба №</dt>
              <dd className="text-right text-foreground">{row.record.sample_no}</dd>
            </>
          ) : null}
        </dl>

        <div className="rounded-xl border border-border bg-surface p-3 text-sm">
          {row.route || row.status === 'sampled' ? (
            <>
              <div className="mb-1 font-semibold text-foreground">Кто отобрал</div>
              {row.executorNames.length > 0 ? (
                <ul className="flex flex-col gap-0.5 text-foreground">
                  {row.executorNames.map((n, i) => (
                    <li key={i}>{n}</li>
                  ))}
                </ul>
              ) : (
                <p className="text-muted">Исполнитель не указан.</p>
              )}
            </>
          ) : row.status === 'not_sampled' ? (
            <>
              <div className="mb-1 font-semibold text-foreground">Отбор невозможен</div>
              <p className="text-muted">
                {row.record?.not_sampled_reason?.trim() || 'Причина не указана.'}
              </p>
            </>
          ) : (
            <p className="text-muted">Точка ещё не отобрана.</p>
          )}
        </div>

        {row.record ? (
          <>
            <CardValuesSection record={row.record} fields={cardForm.data} />
            <PointPhotos photos={phoneDetails(row.record).photos} />
          </>
        ) : null}

        {!row.route && row.record ? <HistorySection history={history} fields={cardForm.data} /> : null}

        {!row.route && <div className="flex flex-col gap-2">
          <TextField value={current} onChange={setDraft} aria-label="Имя точки">
            <Label>Имя точки</Label>
            <Input />
          </TextField>
          <Button
            size="sm"
            variant="secondary"
            isDisabled={!dirty || update.isPending}
            onPress={() =>
              update.mutate(
                { pointId, name: current.trim() },
                { onSuccess: () => setDraft(null) },
              )
            }
          >
            {update.isPending ? <Spinner size="sm" color="current" /> : null}
            Сохранить имя
          </Button>
        </div>}

        {!row.route && <div className="flex flex-col gap-2 border-t border-border pt-4">
          <span className="text-xs text-muted">Положение на карте</span>
          <Button size="sm" variant={isMoving ? 'primary' : 'outline'} onPress={onMove} isDisabled={isMoving}>
            <Icon name="map" size={16} />
            {isMoving ? 'Укажите место на карте…' : 'Переместить точку'}
          </Button>
        </div>}
      </div>
    </div>
  )
}

function routePeriod(route: Georoute): string {
  const { started_at: start, ended_at: end, observations } = route
  if (start && end) {
    const from = new Date(start)
    const to = new Date(end)
    return from <= to ? DATE_TIME.formatRange(from, to) : 'Проверьте время начала и окончания'
  }
  if (start) return `Начало: ${formatWhen(start)} · окончание не указано`
  if (end) return `Окончание: ${formatWhen(end)} · начало не указано`
  if (!observations.length) return `${formatDate(route.route_date)} · время не указано`
  const first = new Date(observations[0].documented_at)
  const last = new Date(observations[observations.length - 1].documented_at)
  return `По наблюдениям: ${DATE_TIME.formatRange(first, last)}`
}

/** Список маршрутов и подробности выбранного маршрута. */
function RoutesView({
  projectId,
  selectedId,
  onSelect,
  onOpenPoint,
  onBack,
}: {
  projectId: string
  selectedId: string | null
  onSelect: (routeId: string | null) => void
  onOpenPoint: (pointId: string) => void
  onBack: () => void
}) {
  const routes = useRoutes(projectId)
  const employees = useProjectEmployees(projectId)
  const selected = routes.data?.find((r) => r.id === selectedId)
  if (selected) {
    const roster = employees.data ?? []
    const crew = executorNames(selected.executors, roster)
    return (
      <div className="flex min-h-0 flex-col">
        <PanelHeader title={selected.route_no} onBack={() => onSelect(null)} />
        <div className="flex min-h-0 flex-col gap-4 overflow-y-auto p-4">
          <dl className="flex flex-col gap-1 text-sm text-foreground">
            <dt className="text-xs text-muted">Время маршрута</dt>
            <dd>{routePeriod(selected)}</dd>
            <dt className="mt-2 text-xs text-muted">Исполнители маршрута</dt>
            <dd>{crew.join(', ') || 'Не указаны'}</dd>
          </dl>
          <section className="flex flex-col gap-2 border-t border-border pt-3">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
              Точки маршрута · {selected.observations.length}
            </h3>
            {selected.observations.length === 0 && <p className="text-sm text-muted">Наблюдений пока нет.</p>}
            {selected.observations.map((p) => (
              <PointButton key={p.id} row={observationRow(p, selected, roster)} onOpen={onOpenPoint} />
            ))}
          </section>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-col">
      <PanelHeader title="Маршруты" onBack={onBack} />
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {routes.isPending ? (
          <div className="flex justify-center py-8">
            <Spinner size="sm" color="accent" />
          </div>
        ) : routes.isError ? (
          <p className="text-sm text-danger">Ошибка загрузки маршрутов.</p>
        ) : routes.data.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">Маршрутов пока нет.</p>
        ) : (
          <ul className="flex flex-col gap-1.5">
            {routes.data.map((r) => {
              const names = executorNames(r.executors, employees.data ?? [])
              return (
                <li key={r.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(r.id)}
                    className="flex w-full items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-left transition hover:border-accent hover:bg-surface-secondary"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-foreground">
                        {r.route_no}
                      </span>
                      <span className="block truncate text-xs text-muted">
                        {formatDate(r.route_date)} · точек: {r.observations.length}
                      </span>
                      <span className="block truncate text-xs text-muted">
                        {names.length > 0 ? names.join(', ') : 'без исполнителей'}
                      </span>
                    </span>
                    <StatusPill tone={routeStatusTone(r.status)}>
                      {ROUTE_STATUS[r.status] ?? r.status}
                    </StatusPill>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}

/** Исполнители проекта: список + новый человек или добавление из реестра. */
function EmployeesView({ projectId, onBack }: { projectId: string; onBack: () => void }) {
  const onProject = useProjectEmployees(projectId)
  const roster = useEmployeesQuery()
  const add = useAddProjectEmployee(projectId)
  const create = useAddProjectEmployee(projectId)
  const [selected, setSelected] = useState<string>('')

  const assigned = new Set((onProject.data ?? []).map((e) => e.id))
  const available = (roster.data ?? []).filter((e) => !assigned.has(e.id))

  return (
    <div className="flex min-h-0 flex-col">
      <PanelHeader title="Исполнители" onBack={onBack} />
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        <PendingExecutorsPanel projectId={projectId} />
        {onProject.isPending ? (
          <div className="flex justify-center py-8">
            <Spinner size="sm" color="accent" />
          </div>
        ) : onProject.isError ? (
          <p className="text-sm text-danger">Ошибка загрузки исполнителей.</p>
        ) : onProject.data.length === 0 ? (
          <p className="text-sm text-muted">На проекте пока нет исполнителей.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {onProject.data.map((e) => (
              <li
                key={e.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-foreground">{e.full_name}</div>
                  <div className="text-xs text-muted">{e.position ?? '—'}</div>
                </div>
                {e.status === 'confirmed' ? (
                  <StatusPill tone="success">подтв.</StatusPill>
                ) : (
                  <StatusPill tone="warning">ожидает</StatusPill>
                )}
              </li>
            ))}
          </ul>
        )}

        <div className="border-t border-border pt-3">
          <CreateEmployeeModal
            create={create}
            trigger="Новый исполнитель"
            hint="Попадёт в состав этого проекта и в общий список."
          />
        </div>
        {available.length > 0 ? (
          <div className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <Select
                selectedKey={selected || null}
                onSelectionChange={(k) => setSelected(k ? String(k) : '')}
                placeholder="Выберите из реестра"
              >
                <Label>Добавить из реестра</Label>
                <Select.Trigger>
                  <Select.Value />
                  <Select.Indicator />
                </Select.Trigger>
                <Select.Popover>
                  <ListBox>
                    {available.map((e) => (
                      <ListBox.Item key={e.id} id={e.id} textValue={e.full_name}>
                        {e.full_name}
                        <ListBox.ItemIndicator />
                      </ListBox.Item>
                    ))}
                  </ListBox>
                </Select.Popover>
              </Select>
            </div>
            <Button
              isDisabled={!selected || add.isPending}
              onPress={() => {
                if (selected) {
                  add.mutate({ employee_id: selected }, { onSuccess: () => setSelected('') })
                }
              }}
            >
              Добавить
            </Button>
          </div>
        ) : null}
        {add.isError ? <p className="text-sm text-danger">{add.error.message}</p> : null}
      </div>
    </div>
  )
}

/**
 * Экран просмотра проекта (INVENTORY: /ui/project): шапка с правкой, карта
 * (контур + точки) и боковая панель-навигация: меню → список точек (фильтры по
 * исполнителю/статусу + поиск) → детали точки / исполнители. Клик по точке на
 * карте открывает её детали в панели.
 */
export function ProjectPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const projects = useProjectsQuery()
  const geojson = useProjectGeojson(id)
  const records = useRecords(id)
  const points = usePlannedPoints(id)
  const network = useMemo(() => withProfiles(geojson.data, points.data), [geojson.data, points.data])
  const mapData = useMemo(
    () => records.data ? withActualPositions(network, records.data) : network,
    [network, records.data],
  )
  const project = projects.data?.find((p) => p.id === id)

  const [view, setView] = useState<PanelView>({ kind: 'menu' })
  const [panelOpen, setPanelOpen] = useState(true)
  const [moving, setMoving] = useState(false)
  const [routeId, setRouteId] = useState<string | null>(null)
  const routeGeo = useRouteGeojson(routeId)
  const routes = useRoutes(id)
  const allObservations = useMemo(
    () => routes.data?.length ? observationMap(routes.data) : null,
    [routes.data],
  )
  const movePoint = useUpdatePlannedPoint(id)

  // Пока список грузится/догружается (напр. после создания проекта список
  // инвалидируется и рефетчится) и проект ещё не виден — показываем загрузку, а не
  // «не найден». «Не найден» — только когда загрузка завершилась, а проекта нет.
  if (projects.isPending || (!project && projects.isFetching)) {
    return (
      <div className="flex items-center justify-center gap-3 py-24 text-muted">
        <Spinner color="accent" /> Загрузка проекта…
      </div>
    )
  }
  if (!project) {
    return (
      <div className="p-6 md:p-8">
        <Alert status="danger">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Проект не найден</Alert.Title>
            <Button className="mt-2" size="sm" variant="secondary" onPress={() => navigate('/')}>
              К списку проектов
            </Button>
          </Alert.Content>
        </Alert>
      </div>
    )
  }

  const routeData = routeId ? routeGeo.data : allObservations
  const noGeometry = geojson.isSuccess && routes.isSuccess && !routeGeo.isFetching &&
    !mapData?.features.length && !routeData?.features.length

  return (
    <div className="@container flex h-dvh min-h-0 flex-col gap-4 p-3 md:p-5">
      <ProjectHeader project={project} panelOpen={panelOpen} onToggle={() => setPanelOpen(!panelOpen)} />
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto @4xl:flex-row @4xl:overflow-hidden">
        <div className={`relative min-w-0 overflow-hidden rounded-2xl border border-border bg-[var(--map-base)] ${
          panelOpen ? 'h-[60dvh] min-h-80 shrink-0 @4xl:h-auto @4xl:min-h-0 @4xl:flex-1' : 'flex-1'
        }`}>
          <ProjectMap key={id}
            geojson={mapData}
            routeGeojson={routeData}
            focusPointId={view.kind === 'point' ? view.pointId : null}
            onSelectPoint={(props) => {
              if (props.id) {
                setMoving(false)
                setView({ kind: 'point', pointId: String(props.id) })
                setPanelOpen(true)
              }
            }}
            pickMode={moving}
            onPickLocation={({ lng, lat }) => {
              if (view.kind === 'point' && !movePoint.isPending) {
                const record = records.data?.get(view.pointId)
                const recordId = record && actualPosition(record) ? record.id : undefined
                movePoint.mutate(
                  { pointId: view.pointId, recordId, lon: lng, lat },
                  { onSuccess: () => setMoving(false) },
                )
              }
            }}
            className="h-full w-full"
          />

          {(geojson.isPending || routeGeo.isFetching || geojson.isError || (routeId && routeGeo.isError) || noGeometry) && (
            <div role="status" className="pointer-events-none absolute inset-0 flex items-center justify-center px-16">
              <div className="rounded-xl bg-surface/95 px-4 py-3 text-center text-sm text-muted shadow-[var(--geo-shadow-sm)]">
                {geojson.isError || (routeId && routeGeo.isError) ? 'Не удалось загрузить данные карты'
                  : noGeometry ? 'В проекте ещё нет объектов с координатами' : 'Загружаем карту…'}
              </div>
            </div>
          )}
          {moving ? (
            <div className="absolute inset-x-3 bottom-4 flex justify-center">
              <div role="status" className="flex items-center gap-3 rounded-xl bg-inverse px-4 py-2 text-sm text-on-inverse shadow-[var(--geo-shadow-popover)]">
                {movePoint.isPending ? <Spinner size="sm" color="current" /> : <Icon name="map" size={18} />}
                {movePoint.isError ? 'Не удалось перенести точку. Повторите выбор.' : 'Укажите новое место точки на карте'}
                <Button size="sm" variant="ghost" className="text-on-inverse hover:bg-inverse-container" onPress={() => setMoving(false)} isDisabled={movePoint.isPending}>
                  Отмена
                </Button>
              </div>
            </div>
          ) : <MapLegend geology={project.mode === 'geological'} />}
        </div>

        {panelOpen && (
            <aside aria-label="Панель проекта" className="relative flex max-h-[75dvh] min-h-0 shrink-0 flex-col overflow-hidden rounded-2xl bg-surface @4xl:max-h-none @4xl:w-90">
              {view.kind === 'menu' ? (
                <MenuView projectId={id} mode={project.mode} onOpen={setView} />
              ) : view.kind === 'points' ? (
                <PointsView
                  projectId={id}
                  onBack={() => setView({ kind: 'menu' })}
                  onOpenPoint={(pointId) => setView({ kind: 'point', pointId })}
                />
              ) : view.kind === 'routes' ? (
                <RoutesView
                  projectId={id}
                  selectedId={routeId}
                  onSelect={setRouteId}
                  onOpenPoint={(pointId) => setView({ kind: 'point', pointId })}
                  onBack={() => {
                    setRouteId(null)
                    setView({ kind: 'menu' })
                  }}
                />
              ) : view.kind === 'employees' ? (
                <EmployeesView projectId={id} onBack={() => setView({ kind: 'menu' })} />
              ) : (
                <PointDetailView
                  projectId={id}
                  pointId={view.pointId}
                  onBack={() => {
                    setMoving(false)
                    setView(routeId ? { kind: 'routes' } : { kind: 'points' })
                  }}
                  onMove={() => setMoving(true)}
                  isMoving={moving}
                />
              )}
            </aside>
        )}
      </div>
    </div>
  )
}

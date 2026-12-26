import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { Alert, Button, Icon, PageHeader, Spinner, StatusPill } from '@/shared/ui'

import { useImportPackage } from '../model/use-import-package'
import type { PackageResult } from '../model/use-import-package'

/** Сводка по построчным результатам импорта (accepted/merged/rejected). */
function tally(results: PackageResult['results']) {
  let accepted = 0
  let merged = 0
  let rejected = 0
  for (const r of results) {
    if (r.result === 'accepted') accepted += 1
    else if (r.result === 'merged') merged += 1
    else rejected += 1
  }
  return { accepted, merged, rejected }
}

function Stat({ n, label, tone }: { n: number; label: string; tone?: 'warn' | 'err' }) {
  const color = tone === 'err' ? 'text-danger' : tone === 'warn' ? 'text-warning' : 'text-foreground'
  return (
    <div className="rounded-xl bg-surface-secondary p-3.5">
      <div className={`text-2xl font-bold leading-none ${color}`}>{n}</div>
      <div className="mt-1.5 text-xs text-muted">{label}</div>
    </div>
  )
}

/** Карточка результата принятого пакета. */
function ResultCard({ result, onReset }: { result: PackageResult; onReset: () => void }) {
  const navigate = useNavigate()
  const t = tally(result.results)
  const replay = result.status === 'already_applied'

  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-surface p-5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Icon name="check" size={18} className="text-accent" />
          <h2 className="text-base font-semibold text-foreground">
            {replay ? 'Пакет уже был применён' : 'Пакет принят'}
          </h2>
        </div>
        <StatusPill tone={replay ? 'neutral' : 'success'}>
          {replay ? 'без изменений' : 'применён'}
        </StatusPill>
      </div>

      {replay ? (
        <p className="text-sm text-muted">
          Этот пакет уже импортировали раньше (идемпотентно по package_id) — данные не изменились.
        </p>
      ) : (
        <div className="grid grid-cols-3 gap-3">
          <Stat n={t.accepted} label="Принято изменений" />
          <Stat n={t.merged} label="Объединено (конфликты)" tone={t.merged ? 'warn' : undefined} />
          <Stat n={t.rejected} label="Отклонено" tone={t.rejected ? 'err' : undefined} />
        </div>
      )}

      {t.merged > 0 ? (
        <p className="text-[13px] text-muted">
          В объединённых записях были конфликты — по полевым данным выигрывает телефон (ADR-001).
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button size="sm" onPress={() => navigate('/')}>
          <Icon name="folder" size={16} />К проектам
        </Button>
        <Button size="sm" variant="ghost" onPress={onReset}>
          Импортировать ещё
        </Button>
      </div>
    </div>
  )
}

export function IntakePage() {
  const navigate = useNavigate()
  const imp = useImportPackage()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragOver, setDragOver] = useState(false)

  function pick(file: File | undefined | null) {
    if (file) imp.mutate(file)
  }

  return (
    <div className="flex flex-col">
      <PageHeader title="Приём данных" description="Импорт ZIP-пакета проекта с телефона" />

      <div className="flex w-full flex-col gap-6 px-4 py-6 sm:px-6 md:px-8">
        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragOver(true)
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            pick(e.dataTransfer.files?.[0])
          }}
          className={`flex flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed p-10 text-center transition ${
            dragOver ? 'border-accent bg-accent-soft' : 'border-border bg-surface'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".zip,application/zip"
            className="hidden"
            onChange={(e) => {
              pick(e.target.files?.[0])
              e.target.value = ''
            }}
          />
          <span className="flex size-13 items-center justify-center rounded-xl bg-accent-soft text-accent">
            {imp.isPending ? <Spinner color="accent" /> : <Icon name="upload" size={26} />}
          </span>
          <p className="text-base font-semibold text-foreground">
            {imp.isPending ? 'Импорт пакета…' : 'Перетащите ZIP-пакет или выберите файл'}
          </p>
          <p className="max-w-sm text-[13px] text-muted">
            Выберите один ZIP-файл. Повторная загрузка того же пакета не создаст дубликаты.
          </p>
          <Button variant="outline" size="sm" isDisabled={imp.isPending} onPress={() => inputRef.current?.click()}>
            <Icon name="folder" size={16} />
            Выбрать файл…
          </Button>
        </div>

        {imp.isError ? (
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Пакет не принят</Alert.Title>
              <Alert.Description>{imp.error.message}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        {imp.data ? <ResultCard result={imp.data} onReset={() => imp.reset()} /> : null}

        <div className="flex items-start gap-3 rounded-xl border border-border bg-surface-secondary p-4">
          <Icon name="users" size={18} className="mt-0.5 shrink-0 text-muted" />
          <div className="flex-1 text-[13px] text-muted">
            Неизвестные исполнители из пакета принимаются со статусом «ожидает решения» и попадают
            в состав проекта. Объединить их с существующими или завести новых — на странице
            исполнителей.
          </div>
          <Button size="sm" variant="ghost" onPress={() => navigate('/employees')}>
            К разбору
          </Button>
        </div>
      </div>
    </div>
  )
}

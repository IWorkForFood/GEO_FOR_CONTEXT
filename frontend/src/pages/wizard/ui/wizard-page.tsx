import * as turf from '@turf/turf'
import { useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import {
  Alert,
  Button,
  Icon,
  Input,
  Label,
  ListBox,
  Modal,
  Select,
  Spinner,
  TextField,
} from '@/shared/ui'
import { CardEditor, mockCardModel } from '@/widgets/card-editor'
import type { CardModel } from '@/widgets/card-editor'
import { ProjectMap } from '@/widgets/project-map'
import type { ProjectGeoJson } from '@/widgets/project-map'

import { parseContourFile } from '../lib/contour'
import type { ParsedContour } from '../lib/contour'
import { generateNetwork } from '../lib/network'
import type { NetworkPoint } from '../lib/network'
import {
  buildProjectPayload,
  type DesktopProjectStructure,
  type ProjectCrs,
} from '../lib/build-payload'
import { DEFAULT_TIMEZONE, TIMEZONES } from '../lib/timezones'
import { ContourInvalidError, usePublishProject } from '../model/use-publish'

const STEPS = ['Название', 'Контур', 'Сеть', 'Форма', 'Публикация']

function previewGeoJson(ring: [number, number][] | null, net: NetworkPoint[]): ProjectGeoJson {
  const features: ProjectGeoJson['features'] = []
  if (ring) {
    features.push({ type: 'Feature', geometry: { type: 'MultiPolygon', coordinates: [[ring]] }, properties: { kind: 'contour' } })
  }
  for (const p of net) {
    features.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: { kind: 'point', status: 'planned' } })
  }
  return { type: 'FeatureCollection', features }
}

export function WizardPage() {
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const mode = search.get('type') === 'geological' ? 'geological' : 'geochemical'

  const [step, setStep] = useState(0)
  const [name, setName] = useState('Северный участок')
  const [prefix, setPrefix] = useState('UCH')
  const [timezone, setTimezone] = useState<string>(DEFAULT_TIMEZONE)

  const [contour, setContour] = useState<ParsedContour | null>(null)
  const [contourError, setContourError] = useState('')
  const [parsing, setParsing] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const [profileStep, setProfileStep] = useState('100')
  const [picketStep, setPicketStep] = useState('20')
  const [azimuth, setAzimuth] = useState('34')
  const [start, setStart] = useState('')
  const [crs, setCrs] = useState<ProjectCrs>('GSK2011')
  const [network, setNetwork] = useState<NetworkPoint[]>([])

  const [card, setCard] = useState<CardModel>(mockCardModel)
  const [editCode, setEditCode] = useState('')

  const publish = usePublishProject()
  const [confirmRepair, setConfirmRepair] = useState(false)
  const bodyRef = useRef<DesktopProjectStructure | null>(null)

  async function onFile(file: File) {
    setParsing(true)
    setContourError('')
    try {
      const parsed = await parseContourFile(file)
      setContour(parsed)
      const c = turf.center(turf.polygon([parsed.ring])).geometry.coordinates as [number, number]
      setStart(`${c[1].toFixed(5)}, ${c[0].toFixed(5)}`)
      setNetwork([])
    } catch (e) {
      setContour(null)
      setContourError(e instanceof Error ? e.message : 'Ошибка разбора файла')
    } finally {
      setParsing(false)
    }
  }

  function parseStart(): [number, number] {
    const nums = start.split(/[, ]+/).map(Number).filter((n) => Number.isFinite(n))
    if (nums.length >= 2) return [nums[1], nums[0]] // "lat, lon" → [lon, lat]
    const c = turf.center(turf.polygon([contour!.ring])).geometry.coordinates
    return [c[0], c[1]]
  }

  function buildNetwork() {
    if (!contour) return
    const net = generateNetwork(
      contour.ring,
      {
        profileStepM: Number(profileStep) || 100,
        picketStepM: Number(picketStep) || 20,
        azimuthDeg: Number(azimuth) || 0,
        start: parseStart(),
      },
      prefix,
    )
    setNetwork(net)
  }

  function publishProject(repair: boolean) {
    if (!bodyRef.current) {
      bodyRef.current = buildProjectPayload({
        name: name.trim(),
        prefix: prefix.trim(),
        mode,
        crs,
        timezone,
        editCode,
        ring: contour!.ring,
        contourKind: contour!.kind,
        sourceName: contour!.sourceName,
        grid: {
          profileStepM: Number(profileStep) || 100,
          picketStepM: Number(picketStep) || 20,
          azimuthDeg: Number(azimuth) || 0,
          start: parseStart(),
        },
        network,
        card,
      })
    }
    publish.mutate(
      { body: bodyRef.current, repair },
      {
        onSuccess: (data) => navigate(`/projects/${data.project_id}`),
        onError: (e) => {
          if (e instanceof ContourInvalidError) setConfirmRepair(true)
        },
      },
    )
  }

  const canNext =
    (step === 0 && name.trim() && prefix.trim()) ||
    (step === 1 && contour) ||
    (step === 2 && network.length > 0) ||
    step === 3

  // Последовательность шагов зависит от режима: у геологического нет сети опробования,
  // поэтому шаг «Сеть» (индекс 2) пропускается. Навигация/прогресс идут по SEQUENCE.
  const SEQUENCE = mode === 'geological' ? [0, 1, 3, 4] : [0, 1, 2, 3, 4]
  const pos = SEQUENCE.indexOf(step)

  const profiles = new Set(network.map((p) => p.profileNo)).size

  return (
    <div className="flex flex-col">
      <header className="flex items-center gap-4 border-b border-border bg-surface px-6 py-4 md:px-8">
        <Button variant="ghost" size="sm" onPress={() => navigate('/')}>
          ✕
        </Button>
        <div>
          <h1 className="text-2xl font-bold text-foreground">Новый проект</h1>
          <p className="text-[13px] text-muted">
            {mode === 'geological' ? 'Геологический маршрут' : 'Геохимический маршрут'} · шаг{' '}
            {pos + 1} / {SEQUENCE.length}: {STEPS[step]}
          </p>
        </div>
      </header>

      <div className="flex gap-1 px-6 pt-4 md:px-8">
        {SEQUENCE.map((_, i) => (
          <div
            key={i}
            className={`h-1.5 flex-1 rounded-full ${i <= pos ? 'bg-accent' : 'bg-surface-secondary'}`}
          />
        ))}
      </div>

      <div className="w-full px-6 py-6 md:px-8">
        {step === 0 ? (
          <div className="flex max-w-md flex-col gap-4">
            <TextField value={name} onChange={setName} isRequired>
              <Label>Название проекта</Label>
              <Input />
            </TextField>
            <TextField value={prefix} onChange={(v) => setPrefix(v.toUpperCase())} isRequired>
              <Label>Код участка</Label>
              <Input />
            </TextField>
            <p className="text-xs text-muted">
              Станет префиксом имён точек: {prefix || 'UCH'}-010-056
            </p>
            <Select selectedKey={timezone} onSelectionChange={(k) => setTimezone(String(k))}>
              <Label>Часовой пояс участка</Label>
              <Select.Trigger>
                <Select.Value />
                <Select.Indicator />
              </Select.Trigger>
              <Select.Popover>
                <ListBox>
                  {TIMEZONES.map((tz) => (
                    <ListBox.Item key={tz.id} id={tz.id} textValue={tz.label}>
                      {tz.label}
                      <ListBox.ItemIndicator />
                    </ListBox.Item>
                  ))}
                </ListBox>
              </Select.Popover>
            </Select>
            <p className="text-xs text-muted">
              Время в документах и отчётах будет местным — в поясе участка.
            </p>
          </div>
        ) : null}

        {step === 1 ? (
          <div className="flex flex-col gap-4">
            <input
              ref={fileRef}
              type="file"
              accept=".gpx,.kml,.kmz"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) onFile(f)
              }}
            />
            <Button variant="outline" onPress={() => fileRef.current?.click()} isDisabled={parsing}>
              {parsing ? <Spinner size="sm" color="current" /> : <Icon name="upload" size={16} />}
              Выбрать файл контура (GPX / KML / KMZ)
            </Button>
            {contourError ? (
              <Alert status="danger">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description>{contourError}</Alert.Description>
                </Alert.Content>
              </Alert>
            ) : null}
            {contour ? (
              <>
                <div className="rounded-xl border border-border bg-surface p-4 text-sm">
                  <div className="font-medium text-foreground">✓ {contour.sourceName}</div>
                  <div className="mt-1 text-muted">
                    {contour.kind} · {contour.ring.length - 1} вершин · {contour.areaKm2.toFixed(1)} км²
                  </div>
                </div>
                <div className="overflow-hidden rounded-xl border border-border">
                  <ProjectMap geojson={previewGeoJson(contour.ring, [])} className="h-[340px]" interactive={false} />
                </div>
              </>
            ) : (
              <p className="text-sm text-muted">Контур не загружен. GPX — приоритетно.</p>
            )}
          </div>
        ) : null}

        {step === 2 ? (
          <div className="flex flex-col gap-5 md:flex-row">
            <div className="flex w-full max-w-xs flex-col gap-4">
              <div className="grid grid-cols-2 gap-3">
                <TextField value={profileStep} onChange={setProfileStep}>
                  <Label>Шаг профилей, м</Label>
                  <Input type="number" />
                </TextField>
                <TextField value={picketStep} onChange={setPicketStep}>
                  <Label>Шаг пикетов, м</Label>
                  <Input type="number" />
                </TextField>
              </div>
              <TextField value={azimuth} onChange={setAzimuth}>
                <Label>Азимут профилей, °</Label>
                <Input type="number" />
              </TextField>
              <TextField value={start} onChange={setStart}>
                <Label>Начальная точка (широта, долгота)</Label>
                <Input />
              </TextField>
              <Select selectedKey={crs} onSelectionChange={(k) => setCrs(String(k) as ProjectCrs)}>
                <Label>Система координат</Label>
                <Select.Trigger>
                  <Select.Value />
                  <Select.Indicator />
                </Select.Trigger>
                <Select.Popover>
                  <ListBox>
                    <ListBox.Item id="GSK2011" textValue="ГСК-2011">
                      ГСК-2011
                      <ListBox.ItemIndicator />
                    </ListBox.Item>
                    <ListBox.Item id="WGS84_UTM" textValue="WGS 84 / UTM">
                      WGS 84 / UTM
                      <ListBox.ItemIndicator />
                    </ListBox.Item>
                  </ListBox>
                </Select.Popover>
              </Select>
              <Button onPress={buildNetwork}>Построить сеть</Button>
              {network.length > 0 ? (
                <p className="text-sm text-muted">
                  Профилей: <b className="text-foreground">{profiles}</b> · точек:{' '}
                  <b className="text-foreground">{network.length}</b>
                </p>
              ) : null}
            </div>
            <div className="min-h-[300px] flex-1 overflow-hidden rounded-xl border border-border">
              <ProjectMap geojson={previewGeoJson(contour?.ring ?? null, network)} className="h-full min-h-[300px]" interactive={false} />
            </div>
          </div>
        ) : null}

        {step === 3 ? <CardEditor value={card} onChange={setCard} variant="project" /> : null}

        {step === 4 ? (
          <div className="flex max-w-md flex-col gap-4">
            <TextField value={editCode} onChange={(v) => setEditCode(v.replace(/\D/g, '').slice(0, 4))}>
              <Label>Код руководителя (4 цифры)</Label>
              <Input inputMode="numeric" placeholder="0000" />
            </TextField>
            <p className="text-xs text-muted">
              Без кода в поле нельзя менять контур, сеть, форму и настройки.
            </p>
            {publish.isError && !(publish.error instanceof ContourInvalidError) ? (
              <Alert status="danger">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Ошибка публикации</Alert.Title>
                  <Alert.Description>{publish.error.message}</Alert.Description>
                </Alert.Content>
              </Alert>
            ) : null}
            <div>
              <Button
                isDisabled={editCode.length < 4 || publish.isPending}
                onPress={() => {
                  bodyRef.current = null
                  publishProject(false)
                }}
              >
                {publish.isPending ? <Spinner size="sm" color="current" /> : <Icon name="check" size={16} />}
                Создать проект
              </Button>
            </div>
          </div>
        ) : null}
      </div>

      <footer className="flex items-center gap-3 px-6 pb-8 md:px-8">
        {pos > 0 ? (
          <Button variant="ghost" onPress={() => setStep(SEQUENCE[pos - 1])}>
            Назад
          </Button>
        ) : null}
        {pos < SEQUENCE.length - 1 ? (
          <Button isDisabled={!canNext} onPress={() => setStep(SEQUENCE[pos + 1])}>
            Далее
          </Button>
        ) : null}
      </footer>

      {/* Подтверждение починки самопересекающегося контура (422 → ?repair_geometry=true).
          Управляемая модалка без триггера: Modal.Backdrop с isOpen/onOpenChange напрямую. */}
      <Modal.Backdrop isOpen={confirmRepair} onOpenChange={setConfirmRepair}>
        <Modal.Container>
          <Modal.Dialog className="sm:max-w-[420px]">
            <Modal.CloseTrigger />
            <Modal.Header>
              <Modal.Heading>Контур самопересекается</Modal.Heading>
            </Modal.Header>
            <Modal.Body>
              <p className="text-sm text-muted">
                Геометрия контура невалидна (самопересечение). Исправить автоматически и
                создать проект?
              </p>
            </Modal.Body>
            <Modal.Footer>
              <Button variant="ghost" slot="close">
                Отмена
              </Button>
              <Button
                isDisabled={publish.isPending}
                onPress={() => {
                  setConfirmRepair(false)
                  publishProject(true)
                }}
              >
                Исправить и создать
              </Button>
            </Modal.Footer>
          </Modal.Dialog>
        </Modal.Container>
      </Modal.Backdrop>
    </div>
  )
}

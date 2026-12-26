import type { ReactNode } from 'react'

import {
  Alert,
  Button,
  Card,
  Checkbox,
  Chip,
  Description,
  Dropdown,
  EmptyState,
  FieldError,
  Icon,
  Input,
  Label,
  ListBox,
  Modal,
  PageHeader,
  SearchField,
  Radio,
  RadioGroup,
  Select,
  Separator,
  Spinner,
  StatusPill,
  Switch,
  Table,
  TextArea,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
} from '@/shared/ui'
import type { IconName } from '@/shared/ui'

/** Секция кита: заголовок + содержимое. */
function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
        {title}
      </h2>
      <div className="rounded-xl border border-border bg-surface p-5">{children}</div>
    </section>
  )
}

function Row({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-3">{children}</div>
}

const ICON_NAMES: IconName[] = [
  'folder', 'users', 'shield', 'list', 'inbox', 'upload', 'clipboard',
  'map', 'check', 'plus', 'search', 'close', 'chevronDown', 'warning',
  'menu', 'more', 'download', 'lock', 'grip', 'star', 'trash', 'logout', 'flask', 'mountain',
  'layers', 'fit', 'minus', 'edit', 'panel', 'route',
]

const POINT_STATUSES: [string, string][] = [
  ['проектная', 'var(--pt-projected)'],
  ['отобрана', 'var(--pt-sampled)'],
  ['отбор невозможен', 'var(--pt-impossible)'],
]

export function UiKitPage() {
  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-10 p-8">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-bold text-foreground">UI-кит GEO</h1>
        <p className="text-sm text-muted">
          Компоненты дизайн-системы (DESIGN.md) из <code>@/shared/ui</code> во всех
          состояниях.
        </p>
      </header>

      <Section title="Типографика">
        <div className="flex flex-col gap-2">
          <h1 className="text-2xl font-bold text-foreground">Заголовок страницы · 24/700</h1>
          <h3 className="text-lg font-semibold text-foreground">Подзаголовок · 18/600</h3>
          <p className="text-sm text-foreground">Основной текст · 14</p>
          <p className="text-[13px] text-muted">Вторичный текст · 13 muted</p>
          <p className="text-xs text-muted">Подпись · 12 hint</p>
          <p className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
            Микро-ярлык капсом · 11/600
          </p>
        </div>
      </Section>

      <Section title="Цвета и токены">
        <div className="flex flex-col gap-4">
          <Row>
            {[
              ['background', 'bg-background'],
              ['surface', 'bg-surface'],
              ['accent', 'bg-accent'],
              ['inverse', 'bg-inverse'],
              ['success', 'bg-success'],
              ['warning', 'bg-warning'],
              ['danger', 'bg-danger'],
            ].map(([name, cls]) => (
              <div key={name} className="flex flex-col items-center gap-1">
                <div className={`size-12 rounded-lg border border-border ${cls}`} />
                <span className="text-xs text-muted">{name}</span>
              </div>
            ))}
          </Row>
          <div className="flex flex-col gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">
              Статусы точек на карте
            </span>
            <Row>
              {POINT_STATUSES.map(([label, color]) => (
                <div key={label} className="flex items-center gap-2">
                  <span
                    className="size-3 rounded-full"
                    style={{ background: color }}
                  />
                  <span className="text-sm text-foreground">{label}</span>
                </div>
              ))}
            </Row>
          </div>
        </div>
      </Section>

      <Section title="Кнопки">
        <div className="flex flex-col gap-4">
          <Row>
            <Button>Основная</Button>
            <Button variant="secondary">Вторичная</Button>
            <Button variant="tertiary">Третичная</Button>
            <Button variant="outline">Контур</Button>
            <Button variant="ghost">Призрак</Button>
            <Button variant="danger">Опасно</Button>
          </Row>
          <Row>
            <Button size="sm">Маленькая</Button>
            <Button size="md">Средняя</Button>
            <Button size="lg">Большая</Button>
            <Button isDisabled>Выключена</Button>
            <Button>
              <Icon name="plus" size={16} />
              С иконкой
            </Button>
          </Row>
        </div>
      </Section>

      <Section title="Чипы и статус-пилюли">
        <div className="flex flex-col gap-4">
          <Row>
            <Chip>Default</Chip>
            <Chip color="accent">Accent</Chip>
            <Chip color="success">Success</Chip>
            <Chip color="warning">Warning</Chip>
            <Chip color="danger">Danger</Chip>
          </Row>
          <Row>
            <StatusPill tone="success">Подтверждён</StatusPill>
            <StatusPill tone="warning">Ожидает</StatusPill>
            <StatusPill tone="neutral">Отключён</StatusPill>
            <StatusPill tone="danger">Ошибка</StatusPill>
          </Row>
        </div>
      </Section>

      <Section title="Заголовок раздела и поиск">
        <PageHeader title="Проекты" description="Список проектов сервера">
          <Button><Icon name="plus" size={16} />Создать проект</Button>
        </PageHeader>
        <SearchField aria-label="Поиск" className="mt-4 max-w-xs">
          <SearchField.Group>
            <SearchField.SearchIcon />
            <SearchField.Input placeholder="Поиск по названию" />
            <SearchField.ClearButton aria-label="Очистить поиск" />
          </SearchField.Group>
        </SearchField>
      </Section>

      <Section title="Поля ввода">
        <div className="grid gap-5 sm:grid-cols-2">
          <TextField>
            <Label>Логин</Label>
            <Input placeholder="glavgeolog" />
          </TextField>
          <TextField isInvalid>
            <Label>Пароль</Label>
            <Input type="password" defaultValue="123" />
            <FieldError>Текущий пароль неверен</FieldError>
          </TextField>
          <TextField isDisabled>
            <Label>Недоступно</Label>
            <Input placeholder="нельзя менять" />
          </TextField>
          <TextField>
            <Label>Название участка</Label>
            <Input defaultValue="Северный" />
            <Description>Станет префиксом имён точек</Description>
          </TextField>
          <div className="sm:col-span-2">
            <TextField>
              <Label>Примечание</Label>
              <TextArea placeholder="Описание обнажения…" className="h-24" />
            </TextField>
          </div>
          <Select className="w-full" placeholder="Выберите" defaultSelectedKey="gsk">
            <Label>Система координат</Label>
            <Select.Trigger>
              <Select.Value />
              <Select.Indicator />
            </Select.Trigger>
            <Select.Popover>
              <ListBox>
                <ListBox.Item id="gsk" textValue="ГСК-2011">
                  ГСК-2011
                  <ListBox.ItemIndicator />
                </ListBox.Item>
                <ListBox.Item id="utm" textValue="WGS 84 / UTM">
                  WGS 84 / UTM
                  <ListBox.ItemIndicator />
                </ListBox.Item>
              </ListBox>
            </Select.Popover>
          </Select>
        </div>
      </Section>

      <Section title="Выбор: чекбокс, радио, переключатель, сегмент">
        <div className="flex flex-col gap-5">
          <Checkbox>
            <Checkbox.Content>
              <Checkbox.Control>
                <Checkbox.Indicator />
              </Checkbox.Control>
              Обязательное поле
            </Checkbox.Content>
          </Checkbox>

          <RadioGroup defaultValue="sat">
            <Label>Источник карты</Label>
            <Radio value="sat">
              <Radio.Content>
                <Radio.Control>
                  <Radio.Indicator />
                </Radio.Control>
                Спутник
              </Radio.Content>
            </Radio>
            <Radio value="topo">
              <Radio.Content>
                <Radio.Control>
                  <Radio.Indicator />
                </Radio.Control>
                Топокарта
              </Radio.Content>
            </Radio>
          </RadioGroup>

          <Switch defaultSelected>
            <Switch.Content>
              <Switch.Control>
                <Switch.Thumb />
              </Switch.Control>
              Только по Wi-Fi
            </Switch.Content>
          </Switch>

          <ToggleButtonGroup selectionMode="single" defaultSelectedKeys={['geochem']}>
            <ToggleButton id="geochem">Геохимический</ToggleButton>
            <ToggleButton id="geolog">Геологический</ToggleButton>
          </ToggleButtonGroup>
        </div>
      </Section>

      <Section title="Таблица">
        <Table>
          <Table.ScrollContainer>
            <Table.Content aria-label="Исполнители">
              <Table.Header>
                <Table.Column isRowHeader>ФИО</Table.Column>
                <Table.Column>Должность</Table.Column>
                <Table.Column>Статус</Table.Column>
              </Table.Header>
              <Table.Body>
                <Table.Row>
                  <Table.Cell>Иванов И. И.</Table.Cell>
                  <Table.Cell>Геолог</Table.Cell>
                  <Table.Cell>
                    <StatusPill tone="success">Подтверждён</StatusPill>
                  </Table.Cell>
                </Table.Row>
                <Table.Row>
                  <Table.Cell>Петров П. П.</Table.Cell>
                  <Table.Cell>Техник</Table.Cell>
                  <Table.Cell>
                    <StatusPill tone="warning">Ожидает</StatusPill>
                  </Table.Cell>
                </Table.Row>
              </Table.Body>
            </Table.Content>
          </Table.ScrollContainer>
        </Table>
      </Section>

      <Section title="Уведомления и загрузка">
        <div className="flex flex-col gap-4">
          <Alert status="warning">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Контур самопересекается</Alert.Title>
              <Alert.Description>
                Геометрия невалидна. Исправить автоматически перед сохранением?
              </Alert.Description>
            </Alert.Content>
          </Alert>
          <Alert status="danger">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Ошибка публикации</Alert.Title>
              <Alert.Description>Не удалось создать проект.</Alert.Description>
            </Alert.Content>
          </Alert>
          <Row>
            <Spinner size="sm" />
            <Spinner />
            <Spinner color="accent" />
            <span className="text-sm text-muted">Загрузка…</span>
          </Row>
        </div>
      </Section>

      <Section title="Карточка и пустое состояние">
        <div className="grid gap-5 sm:grid-cols-2">
          <Card>
            <Card.Header>
              <Card.Title>Участок Северный</Card.Title>
              <Card.Description>Геохимический маршрут · ГСК-2011</Card.Description>
            </Card.Header>
            <Card.Content>
              <div className="flex items-center gap-4 text-sm text-muted">
                <span>24 точки</span>
                <Separator orientation="vertical" className="h-4" />
                <span>2 трека</span>
              </div>
            </Card.Content>
            <Card.Footer>
              <Button size="sm" variant="ghost">
                Открыть
              </Button>
            </Card.Footer>
          </Card>
          <div className="rounded-xl border border-border">
            <EmptyState
              icon={<Icon name="inbox" />}
              title="Проектов нет"
              description="Создайте новый проект, чтобы начать работу."
            />
          </div>
        </div>
      </Section>

      <Section title="Высокий акцент (inverse / чёрный)">
        <div className="flex flex-col gap-3 rounded-2xl bg-inverse p-5 text-on-inverse sm:max-w-sm">
          <div className="flex items-center justify-between gap-3">
            <b className="font-semibold">Запись не завершена</b>
            <Chip color="warning" variant="soft" size="sm">
              02:36
            </Chip>
          </div>
          <div className="text-sm text-white/70">Северный участок · 18 из 24 точек</div>
          <div className="flex gap-2">
            <Button size="sm">Продолжить</Button>
            <Button size="sm" variant="ghost" className="text-on-inverse">
              Завершить
            </Button>
          </div>
        </div>
      </Section>

      <Section title="Модальное окно">
        <Modal>
          <Button variant="secondary">Открыть модалку</Button>
          <Modal.Backdrop>
            <Modal.Container>
              <Modal.Dialog className="sm:max-w-[380px]">
                <Modal.CloseTrigger />
                <Modal.Header>
                  <Modal.Heading>Исправить контур?</Modal.Heading>
                </Modal.Header>
                <Modal.Body>
                  <p className="text-sm text-muted">
                    Контур самопересекается. Исправить геометрию автоматически и
                    создать проект?
                  </p>
                </Modal.Body>
                <Modal.Footer>
                  <Button variant="ghost" slot="close">
                    Отмена
                  </Button>
                  <Button slot="close">Исправить и создать</Button>
                </Modal.Footer>
              </Modal.Dialog>
            </Modal.Container>
          </Modal.Backdrop>
        </Modal>
      </Section>

      <Section title="Контекстное меню (dropdown)">
        <Row>
          <Dropdown>
            <Dropdown.Trigger
              aria-label="Действия"
              className="flex size-9 items-center justify-center rounded-lg text-muted outline-none transition hover:bg-surface-secondary hover:text-foreground"
            >
              <Icon name="more" />
            </Dropdown.Trigger>
            <Dropdown.Popover>
              <Dropdown.Menu>
                <Dropdown.Item id="zip" textValue="Скачать ZIP">
                  <Icon name="download" size={16} />
                  Скачать ZIP
                </Dropdown.Item>
              </Dropdown.Menu>
            </Dropdown.Popover>
          </Dropdown>
          <span className="text-sm text-muted">Кнопка-троеточие открывает меню действий.</span>
        </Row>
      </Section>

      <Section title="Иконки">
        <div className="flex flex-wrap gap-5">
          {ICON_NAMES.map((name) => (
            <div key={name} className="flex flex-col items-center gap-1.5 text-muted">
              <Icon name={name} />
              <span className="text-[11px]">{name}</span>
            </div>
          ))}
        </div>
      </Section>
    </main>
  )
}

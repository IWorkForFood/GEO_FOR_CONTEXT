# Инструкция для агента: серверная часть (FastAPI)

> Этот файл — задание для агента-разработчика: как устроить код серверной части десктоп-части и её модели.
> Десктоп — сервер полевого лагеря для **мобильного приложения по ТЗ заказчика** (оно заменяет мобильную
> часть «Сурок-Гео»; при расхождении ТЗ мобильного приложения важнее методики «Сурок»). Сервер работает на
> одном ноутбуке в лагере, без интернета и без администратора.

## 0. Источники истины

1. `schema_v4.sql` — структура БД. ORM-модели совпадают с ней **поле в поле**.
2. Этот файл — как разложить код по модулям и где какие правила.
3. JSON-схема пакета проекта (`format_version`) — **общий контракт с Kotlin-приложением**. Менять её в одиночку
   нельзя.
4. Если `schema_v4.sql` и этот файл противоречат друг другу — **остановись и спроси**, не выбирай сам.

## 1. Стек

- Python 3.12, FastAPI.
- SQLAlchemy 2.x в типизированном стиле (`Mapped[...]`, `mapped_column`); синхронный или async — по выбору,
  но единообразно.
- GeoAlchemy2 для геометрии, Shapely 2 для вычислений, pyproj для вывода в UTM и ГСК-2011.
- Pydantic v2 для схем API и формата пакета.
- Alembic для миграций; первая миграция повторяет `schema_v4.sql`.
- PostgreSQL 16 + PostGIS 3. Больше никакой инфраструктуры (Redis, брокеров, внешних сервисов) нет.

## 2. Архитектура: простой модульный монолит, паттерны — только где нужны

**Почему просто.** Одна база и ничего больше; главная сущность — почти «данные + форма»; правил, которые
стоит изолировать, немного, и они сосредоточены в нескольких местах. Поэтому **нет** доменных моделей-двойников
ORM, репозиториев ради репозиториев, портов с одной реализацией, шины событий и запрета внешних ключей между
модулями.

**Как устроен код.** Модули — это папки одного приложения, по одной схеме PostgreSQL на модуль. В каждом модуле
три шага:

```
router.py (FastAPI)  →  services.py (сценарии)  →  models.py (ORM SQLAlchemy)
                              ↓
                     чистые функции для сложных правил (без БД)
```

- **`router.py`** — эндпоинты: разобрать запрос, проверить права, вызвать сценарий, вернуть схему ответа.
  Логики нет.
- **`services.py`** — сценарии: всё, что делает система («принять пакет», «подтвердить сеть», «заменить
  исполнителя»). Работает с ORM напрямую, управляет транзакцией. Сценарии вызываются из нескольких входов —
  веб, API телефонов, импорт с USB, фоновые задачи, — поэтому логика живёт здесь, а не в роутерах.
- **`models.py`** — ORM-модели SQLAlchemy. Они и есть модель данных; отдельных доменных классов нет.
- **Чистые функции** — только для рискованной логики (раздел 5). Получают обычные значения, возвращают
  результат, в БД не ходят, тестируются без базы.

Модули могут вызывать сервисы и читать модели друг друга напрямую. Ограничения — только в разделе 8.

**Совместимость с телефоном — главное правило.** Телефон работает автономно и может сам создать проект, сеть и
все данные:
- проект создаётся **и на десктопе, и на телефоне**. Структура проекта (настройки, контур, сеть, профили,
  точки, справочники, формы) на телефоне задаётся **только при создании**: первая выгрузка проекта с телефона —
  структура берётся с телефона целиком; после этого хозяин структуры — **сервер**; на телефон структура всегда
  уходит с сервера. Если заказчик разрешит править проект на телефоне после создания по код-паролю, правило
  придётся пересмотреть;
- **полевые данные** (карточки, маршруты, точки наблюдения, фото, треки) при конфликте выигрывает **телефон**;
  проигравшее значение не теряется, а пишется в `field_data.sync_conflict`;
- **учёт проб отложен** до поддержки в мобильном приложении — код под него не писать (раздел 9).

## 3. Модули и схемы БД

| Модуль | Схема | Таблицы | О чём |
|---|---|---|---|
| `accounts` | `accounts` | role, business_element, access_rule, user_account, device, login_qr | вход в веб, права, сопряжение телефонов |
| `project` | `project` | project, employee, project_employee, employee_alias, dictionary, dictionary_value, form_definition | проект, исполнители, справочники, формы |
| `planning` | `planning` | contour, grid, profile_upload, profile, planned_point, assignment, basemap, track, track_point | контур, сеть, точки, треки |
| `field_data` | `field_data` | sampling_record, georoute, observation_point, media, sync_conflict, record_history | полевые данные (ядро) |
| `reports` | `reports` | generated_file | выгрузки и лента «Журнал» |
| `sync` | `sync` | device_project, device_state, received_change, project_package | обмен с телефонами, пакет проекта |
| `platform` | `platform` | audit_event, backup, job | аудит, резервные копии, фоновые задачи, хранение файлов |

## 4. Структура каталогов

```
app/
├── main.py                  # сборка приложения: роутеры, выбор реализаций jobs и storage из настроек
├── db.py                    # Base, SyncedMixin, pg_enum, сессия
├── geo.py                   # WKB ↔ Shapely; вывод WGS 84 → UTM, ГСК-2011
├── accounts/
│   ├── models.py, services.py, router.py, schemas.py
│   └── permissions.py       # can(user, element, action) -> Scope | None
├── project/
│   ├── models.py, services.py, router.py, schemas.py
│   ├── forms.py             # Pydantic: FormField, SampledRule, FormDefinition (формат JSONB формы)
│   └── executors.py         # чистые функции: resolve(), suggest_match()
├── planning/
│   ├── models.py, services.py, router.py, schemas.py
│   ├── grid/
│   │   ├── algorithm_v1.py  # ЧИСТАЯ функция построения сети; ОБЩИЙ алгоритм с телефоном
│   │   └── naming.py        # имя точки УЧАСТОК-ПРОФИЛЬ-ПИКЕТ
│   └── importers.py         # GPX / KML / KMZ, XLSX профилей
├── field_data/
│   ├── models.py, services.py, router.py, schemas.py
│   ├── card_validation.py   # ЧИСТАЯ функция: проверка values по форме, статус «отобрана»
│   ├── merge.py             # ЧИСТАЯ функция: трёхстороннее слияние
│   └── route_workflow.py    # ЧИСТАЯ функция: допустимые переходы статусов геомаршрута
├── reports/
│   ├── models.py, services.py, router.py
│   └── exporters/           # points_xlsx.py, shp.py, gpkg.py, gpx.py, journal_docx.py, grid_xlsx.py, stats.py
├── sync/
│   ├── models.py, services.py
│   ├── package/format_v1.py # Pydantic-модели пакета = JSON-схема, общая с Kotlin
│   └── v1/router.py, v1/schemas.py   # API телефонов (версионируется)
└── platform/                # импортировать только как app.platform...
    ├── models.py            # AuditEventORM, BackupORM, JobORM
    ├── audit.py             # record(...), query(...)
    ├── backups.py           # create(), restore(), copy_to_usb(), cleanup()
    ├── jobs/                # АДАПТЕР: интерфейс + реализации
    │   ├── api.py           # enqueue, progress, complete, fail — единственная «дверь»
    │   └── pg_table.py      # реализация на таблице platform.job
    └── storage/             # АДАПТЕР: интерфейс + реализации
        ├── api.py           # put, get, delete, url — единственная «дверь»
        └── local_disk.py    # реализация на локальном диске
```

## 5. Где паттерны нужны — и только там

| Место | Приём | Зачем |
|---|---|---|
| `field_data/merge.py` | чистое ядро, оболочка с вводом-выводом в `services.py` | самая рискованная логика, десятки тестов без БД |
| `planning/grid/algorithm_v<N>.py` | чистая функция + версии + общие эталонные тесты | результат должен совпадать с телефоном до точки |
| `field_data/card_validation.py` | чистая функция; форма как данные | состав карточки расплывчат и будет меняться |
| `field_data/route_workflow.py` | чистая функция переходов | правила статусов в одном месте |
| `project/executors.py` | таблица соответствий + чистая функция разрешения | данные с телефона не переписываются, замена обратима |
| `platform/jobs` | интерфейс + сменная реализация | своя таблица → Procrastinate → Celery при переезде на сервер |
| `platform/storage` | интерфейс + сменная реализация | локальный диск → S3 / MinIO при переезде на сервер |
| `sync/package`, `sync/v1` | версионирование | общий контракт с Kotlin, старые телефоны не ломаются |
| `services.py` во всех модулях | слой сценариев | одна логика — несколько входов |

Всё остальное — проект, справочники, исполнители, планирование (кроме сети), выгрузки, аудит — обычный код
сервисов поверх ORM.

### 5.1. Слияние полевых данных (`merge.py`)

Чистая функция:

```python
def merge(base: dict | None, current: dict | None, incoming: dict,
          aliases: dict[UUID, UUID]) -> tuple[dict, list[Conflict]]:
    """base — снимок версии, от которой правил телефон; current — запись на сервере;
    incoming — присланное; aliases — соответствия исполнителей (только для сравнения executors).
    Ничего не читает и не пишет."""
```

Правила:
1. **Новая запись** (`current is None`) — принять целиком.
2. **`base_version` = текущей версии** — с другой стороны правок не было: принять целиком.
3. **`base_version` < текущей** — правили обе стороны; сравнить по каждому полю (поля верхнего уровня и каждый
   ключ `values` отдельно):
   - менял только телефон — значение телефона;
   - менял только десктоп — значение десктопа;
   - меняли оба по-разному — **выигрывает телефон**, значение десктопа — в список конфликтов;
   - меняли оба одинаково — не конфликт.
   `executors` сравниваются после разрешения через `aliases`, чтобы ID с телефона и ID из списка одного
   человека не давали ложный конфликт.
4. **Базовой версии нет в истории** (`base is None`, почищена) — все присланные поля берутся с телефона, каждое
   затёртое значение — в конфликты.

Оболочка в `field_data/services.py`:

```python
def apply_change(session, change: FieldChange) -> Literal["accepted", "merged", "rejected"]:
    current = session.get(SamplingRecord, change.entity_id)
    base    = history_snapshot(session, change.entity_id, change.base_version)
    aliases = project.services.alias_map(session, executor_ids_in(base, current, change))
    result, conflicts = merge(base, current, change.values, aliases)
    form = session.get(FormDefinition, result["form_definition_id"])
    result["status"] = recompute_status(result, form)   # card_validation: слияние могло выполнить sampled_rule
    save(session, result, version=(current.record_version + 1 if current else 1), source=change.source)
    session.add_all(SyncConflict.from_(c) for c in conflicts)
```

**Где живёт слияние.** Целиком в `field_data`: функция `merge.py`, сценарий `apply_change()`, таблицы
`record_history` и `sync_conflict`. `sync` отвечает только за доставку — разбор и проверку пакета, отсечение
повторов по `received_change`, порядок приёма, отдачу изменений телефону — и для каждой полевой записи вызывает
`field_data.services.apply_change()`. Сам `sync` ничего не сливает и про формы, статусы и исполнителей не знает.
После слияния статус записи пересчитывается по форме: изменения с двух сторон вместе могут выполнить правило
«отобрана», хотя по отдельности не выполняли.

### 5.2. Алгоритм сети (`planning/grid/`)

- `algorithm_v<N>.py` — чистая функция: контур (Shapely) + параметры → список точек с номерами профиля и
  пикета и координатами. Номер `N` = `grid.algorithm_version`.
- Старая версия **не меняется никогда**; новая — новый файл.
- Для каждой версии — **общие эталонные тесты** `tests/golden/grid_v<N>/*.json` (вход: контур и параметры;
  выход: точки с именами и координатами). Те же файлы прогоняет Kotlin-приложение.
- `naming.py` строит имя `УЧАСТОК-ПРОФИЛЬ-ПИКЕТ` (`UCH-010-056`, ширина номера — `grid.number_digits`).
- Сохраняет точки сервис `planning.services.build_grid()`.

### 5.3. Проверка карточки (`card_validation.py`)

Чистая функция: `validate(values: dict, form: FormDefinition) -> list[Error]` и
`sampled(values, form) -> bool` (выполнено ли `sampled_rule`). Проверяет типы, варианты списка,
`allow_custom`, обязательность. Названия полей, варианты и причины неотбора в код **не зашивать** — они в данных.

### 5.4. Адаптеры `jobs` и `storage`

```python
# app/platform/jobs/api.py
class JobQueue(Protocol):
    def enqueue(self, kind: str, payload: dict) -> int: ...
    def progress(self, job_id: int) -> JobState: ...
    def complete(self, job_id: int, result_path: str | None) -> None: ...
    def fail(self, job_id: int, error: str) -> None: ...

# app/platform/storage/api.py
class FileStorage(Protocol):
    def put(self, key: str, data: BinaryIO) -> str: ...
    def get(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def url(self, key: str) -> str: ...
```

- Реализация выбирается в `main.py` по настройке (`JOBS_BACKEND=pg_table`, `STORAGE_BACKEND=local_disk`).
- Сейчас по одной реализации: таблица `platform.job` (воркер через `SELECT … FOR UPDATE SKIP LOCKED`) и
  локальный диск. Вместо своей таблицы допускается библиотека **Procrastinate** поверх той же PostgreSQL —
  тогда `platform.job` заменяется её таблицами, интерфейс не меняется.
- Все модули ставят задачи и работают с файлами (фото, пакеты, выгрузки, резервные копии) **только** через эти
  интерфейсы — не через таблицу `platform.job` и не через пути на диске.
- `audit` и `backups` — обычные функции, интерфейсов не нужно (`backups` кладёт копии через `storage`).

## 6. Правила ORM-моделей

1. **Одна декларативная база** на всё приложение (`app/db.py`); схема задаётся в модели:
   `__table_args__ = {"schema": "field_data"}`.
2. **Внешние ключи между модулями — настоящие**, как в `schema_v4.sql` (раздел «Внешние ключи между
   модулями»). `relationship()` между модулями разрешены. Без FK намеренно оставлены: `executors` (массив) и
   `media.executor_id` (ID может быть соответствием), `record_history` и таблицы `platform` (журналы переживают
   удаление), `sync_conflict.entity_id`, `audit_event.entity_id` (ссылаются на разные таблицы).
3. **Поля, которые заполняет БД, ORM только читает.** `server_seq` и `updated_at` ставит триггер `sync.touch`:
   ```python
   class SyncedMixin:
       updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), server_onupdate=FetchedValue())
       server_seq: Mapped[int] = mapped_column(server_default=FetchedValue(), server_onupdate=FetchedValue())
   ```
   Миксин — у всех таблиц с триггером: project, employee, project_employee, employee_alias, dictionary,
   dictionary_value, form_definition, contour, grid, profile, planned_point, assignment, track,
   sampling_record, georoute, observation_point, media.
4. **UUID с телефона.** У таблиц, куда пишет телефон (project, dictionary, dictionary_value, form_definition,
   contour, grid, profile, planned_point, track, sampling_record, georoute, observation_point, media, device),
   `id` **без** `server_default`: приходит от клиента или генерируется в Python (`uuid.uuid4()`) на десктопе.
   ID никогда не перегенерируются при импорте.
5. **Перечисления** — `StrEnum` со значениями как в SQL; тип не создаётся ORM:
   ```python
   def pg_enum(enum_cls, name: str, schema: str):
       return ENUM(enum_cls, name=name, schema=schema, create_type=False,
                   values_callable=lambda e: [m.value for m in e])
   ```
   Тип `sync.change_source` (`phone` | `desktop`) объявляется один раз — `ChangeSource` в `app/db.py`.
6. **Геометрия** — `Geometry("POINT", srid=4326)`, `MULTIPOLYGON` для контура. Всегда WGS 84. UTM и ГСК-2011
   в БД не хранятся: `project.crs` говорит, в какой системе **показывать и выгружать** (`app/geo.py`).
7. **JSONB с заданной структурой** (`form_definition.fields`, `form_definition.sampled_rule`) читается и
   пишется через Pydantic-модели `project/forms.py`. `values` у карточки и точки наблюдения — словарь
   «id поля → значение», проверяется `card_validation.py`.
8. Колонка `values` объявляется явно: `mapped_column("values", JSONB, default=dict)`.
9. Мягкое удаление — `deleted_at` (у таблиц, где оно есть); запросы по умолчанию фильтруют удалённые.
   Удаление синхронизируется: телефон узнаёт его по `server_seq`.
10. **Исполнители — только ID.** `executors uuid[]` (track, sampling_record, georoute, observation_point) и
    `media.executor_id` хранят ID; ФИО — **только** в `project.employee`. ID — это `employee.id` или `alias_id`
    из `employee_alias`; читать исполнителей только через `project.executors.resolve()`. `device_id` говорит,
    **с какого телефона** пришла запись, а не кто её сделал. Пустой `executors` у точки наблюдения — «как у
    маршрута».
11. **Любое изменение полевой записи увеличивает `record_version`** — и с телефона, и с десктопа (одна функция
    сохранения в `field_data/services.py`). Триггер `field_data.write_history` по росту версии сам кладёт снимок
    в `record_history`; код в эту таблицу не пишет. Пользователя веба передавать в транзакции:
    `SET LOCAL app.user_id = '<uuid>'`.

## 7. Модули: что важно знать

### accounts
- **Кто пользуется десктопом.** Старшие геологи (вход по логину и паролю) и геологи. Геолог входит по QR с
  телефона: сканирует код на ноутбуке, выбирает себя из списка исполнителей; при первом входе учётная запись
  создаётся сама с ролью `geologist` и привязывается к исполнителю (`employee.user_id`). Так геолог сам принимает
  проект со своего телефона и разбирает новых исполнителей.
- **Телефон** сопрягается с сервером сам по себе и ни к кому не привязан (на телефоне нет учётных записей, ТЗ).
- **Права.** Таблицы `role`, `business_element`, `access_rule` — как в схеме. Код сводится к одной функции:
  ```python
  def can(user, element: str, action: str) -> Scope | None:   # None — нельзя; OWN — свои; ALL — любые
  ```
  Роутер при `None` отвечает 403; при `OWN` сервис фильтрует «свои» объекты: среди `executors` есть ID из
  `project.services.ids_of_user(user.id)` (исполнитель пользователя и все его соответствия); для пакета проекта
  «свой» — пакет с телефона, с которого геолог вошёл по QR. Правило «что такое свой» — в одной функции
  `field_data/services.py::own_filter()`. Правила, зависящие от состояния объекта (маршрут правится только в
  статусе `processing`), в таблицу прав не кладутся — они в сервисах и `route_workflow.py`.

### project
- **Проект:** `mode` (`geochemical` | `geological`), `crs` (`WGS84_DEG` | `WGS84_UTM` | `GSK2011`, для UTM
  обязательна зона), `edit_code_hash` (код-пароль, хранится только хеш), `track_interval_s` (уходит на
  телефон; объектив камеры — настройка телефона, на сервере не хранится), необязательные `geobank_code`,
  `enterprise`, `squad`, `deviation_radius_m`.
- **Структура:** `created_on` — только справка; `structure_version` растёт при каждом изменении структуры на
  сервере. Приём структуры из пакета: проект неизвестен — структура принимается целиком; известен — только если
  версия в пакете больше `structure_version`, иначе пропускается, принимаются только полевые данные.
- **Справочники:** у справочника нет кода, поле формы ссылается на него по `id`; `dictionary_value.code`
  необязателен (быстрый ввод), уникален внутри справочника; отключённое значение не удаляется.
- **Формы:** `form_definition` — шаблон карточки по версиям; формат `fields` и `sampled_rule` — `project/forms.py`:
  ```python
  class FormField(BaseModel):
      id: str                          # ключ в values
      name: str                        # подпись
      type: Literal["number", "text", "list"]
      options: list[str] = []          # варианты для list
      dictionary_id: UUID | None = None
      allow_custom: bool = False
      required: bool = False
      order: int = 0

  class SampledRule(BaseModel):
      required: list[str] = []         # поля, нужные для статуса «отобрана»

  class FormDefinition(BaseModel):
      scope: Literal["sampling_point", "observation_point"]
      version_no: int
      fields: list[FormField]
      sampled_rule: SampledRule = SampledRule()
  ```
  Форму не правят на месте: изменение — новая версия.
- **Исполнители.** `employee` — общий список сервера (без `project_id`); кто в каком проекте — `project_employee`
  (многие ко многим, исключение — `removed_at`). С телефоном исполнитель не связан.
  - при создании проекта исполнителей выбирают из общего списка; нового можно добавить тут же;
  - `employee`, `project_employee`, `employee_alias` уходят на телефоны (`server_seq`);
  - неизвестный ID исполнителя из пакета **сразу заводится** в `employee` со `status = 'pending'` (ФИО из пакета)
    и добавляется в проект, где встретился;
  - по каждому `pending` старший геолог или геолог выбирает: **подтвердить** (`status = 'confirmed'`, UUID
    сохраняется) или **заменить существующим**: в одной транзакции строка в `employee_alias`
    (`alias_name` = ФИО pending), удаление pending из `employee` и `project_employee`, целевой исполнитель
    добавляется в эти проекты. Отмена замены — удалить соответствие и вернуть исполнителя в `employee`;
  - для минимума действий `executors.suggest_match()` заранее предлагает «заменить на …», если ФИО совпадает
    без учёта регистра, точек и лишних пробелов; остальные — «подтвердить»; кнопка «Применить всё»;
  - цепочек соответствий нет; варианта «не добавлять» нет — вместо него подтвердить и скрыть (`is_active = false`);
  - полевые данные при подтверждении и замене **не переписываются**.

### planning
- Контур — из GPX / KML / KMZ (`importers.py`). Сеть — `grid` + `grid/algorithm_v<N>.py`; после `confirmed_at`
  параметры сети не меняются. Профили — из сети или из XLSX (ровно один источник).
- Проектную точку с записями отбора удалить нельзя — это держит внешний ключ.
- `assignment` (назначение профилей телефонам) — возможность десктопа; телефон без сервера её не использует.
- Треки — `track` + `track_point`; исполнители — ID.

### field_data (ядро)
- **Карточка** (`sampling_record`): статус `in_progress` | `sampled` | `not_sampled`; `not_sampled` требует причину
  (держит БД); `sample_no` уникален в пределах точки; перенос точки на карте меняет `geom_fact` и
  `fact_source = 'map'`; статус `sampled` выставляется по `card_validation.sampled()`.
- **Геомаршрут** (`georoute` + `observation_point`): переходы `processing → moderation → closed` и возврат на
  доработку — `route_workflow.py`. Требования ТЗ к маршрутам ещё не утверждены.
- **Фото и аудио** (`media`): ровно одна привязка — к карточке или точке наблюдения; имя файла — как на
  телефоне; дубликат по `sha256` второй раз не принимается; файл кладётся через `platform/storage`.
- **Слияние** — раздел 5.1. Открытые конфликты (`reviewed_at IS NULL`) подсвечиваются старшему геологу.
- **История** (`record_history`) — версии записей, пишет триггер. Это и журнал правок карточки в интерфейсе.
  Версии старше сезона можно чистить фоновой задачей, оставляя последний снимок каждой записи.

### reports
- Выгрузки (`generated_file.kind`: project_export, points_xlsx, shp, gpkg, gpx, journal_docx, grid_xlsx, stats)
  читают модели других модулей напрямую. Координаты — в `project.crs` через `app/geo.py`. Долгие выгрузки — через
  `platform/jobs`, файлы — через `platform/storage`.
- **Лента «Журнал»** — объединение `field_data.record_history` и `platform.audit_event` по времени.

### sync
- **Пакет проекта** — единый формат для USB-файла и API (`channel = file | api`). Pydantic-модели
  `sync/package/format_v1.py`; из них генерируется JSON-схема, которая лежит в общем репозитории с
  Kotlin-приложением. `format_version` — в пакете и в `project_package`.
- Пакет с телефона несёт: структуру проекта, список исполнителей (ID + ФИО), полевые записи с `change_id` и
  `base_version`, метаданные фото.
- **Порядок приёма** (`sync/services.py::import_package`, одна транзакция, перед ней — резервная копия
  `before_operation`): структура (только если проект неизвестен) → неизвестные исполнители (`pending`) →
  полевые записи через `field_data.services.apply_change()` → итог в `project_package.result`.
  Повторы отсекаются по `received_change`.
- **Отдача на телефон:** записи с `server_seq > device_state.last_pull_seq` по проектам из `device_project`.
- Схемы API телефонов — `sync/v1/`. Несовместимое изменение — новая папка `v2/`, `v1/` остаётся.

### platform
- `platform` **не импортирует** доменные модули: задачи и события аудита принимает в общем виде.
- **`audit_event` и `record_history` не дублируют друг друга.** Правки карточек, точек наблюдения и маршрутов
  в `audit_event` **не писать** — они в `record_history`. В `audit_event` писать: вход и выход, импорт и экспорт
  пакета, создание проекта, правку настроек, контура, сети, профилей, справочников и форм, подтверждение сети,
  перенос проектной точки, подтверждение и замену исполнителя, просмотр конфликта, резервные копии, выгрузки.

## 8. Правила зависимостей

Свобода по умолчанию; проверяются `import-linter` только три правила:

```ini
[importlinter]
root_package = app
include_external_packages = True

[importlinter:contract:platform-is-leaf]
name = platform не зависит от доменных модулей
type = forbidden
source_modules =
    app.platform
forbidden_modules =
    app.accounts
    app.project
    app.planning
    app.field_data
    app.reports
    app.sync

[importlinter:contract:adapters-behind-doors]
name = Реализации jobs и storage видит только main.py
type = forbidden
source_modules =
    app.accounts
    app.project
    app.planning
    app.field_data
    app.reports
    app.sync
forbidden_modules =
    app.platform.jobs.pg_table
    app.platform.storage.local_disk

[importlinter:contract:pure-functions-are-pure]
name = Чистые функции не знают про БД и веб
type = forbidden
source_modules =
    app.field_data.merge
    app.field_data.card_validation
    app.field_data.route_workflow
    app.planning.grid
    app.project.executors
forbidden_modules =
    sqlalchemy
    geoalchemy2
    fastapi
```

## 9. Отложено (не реализовывать)

Учёт проб: пробы и этапы, виды проб, РФА-протоколы, реестры и наряд-заказы, этикетки и нумерация, контрольные
пробы, выгрузка в Geobank. Когда вернётся — **отдельным модулем** со своей доменной моделью и тестами без БД:
там правил действительно много, и только там это оправдано.

## 10. Критерии готовности

1. `alembic upgrade head` на пустой БД создаёт то же, что `schema_v4.sql`, включая начальные данные прав
   (2 роли, 19 бизнес-элементов, 56 + 18 правил). `alembic check` расхождений не находит.
2. Для каждой из 36 таблиц `schema_v4.sql` есть ровно одна ORM-модель в своём модуле.
3. `lint-imports` проходит.
4. Тесты без БД: `merge`, `card_validation`, `route_workflow`, `executors.resolve` и `suggest_match`, `naming`,
   алгоритм сети.
5. Эталонные тесты сети (`tests/golden/grid_v1`) проходят; те же файлы — в Kotlin-приложении.
6. Интеграционный тест: карточка с UUID «с телефона» → `server_seq` заполнен триггером, геометрия читается как
   Shapely, `executors` — `list[UUID]`; карточка на несуществующую точку отклоняется базой.
7. Тест слияния: от версии 1 десктоп меняет глубину, телефон — цвет → глубина десктопа и цвет телефона,
   конфликтов нет; оба меняют глубину по-разному → глубина телефона, в `sync_conflict` одна открытая строка;
   в `record_history` по версии на каждое изменение, у правки с десктопа заполнен `user_id`.
8. Тест структуры: первая выгрузка с телефона создаёт проект со структурой телефона; старший геолог меняет
   справочник; повторная выгрузка принимает полевые данные и не откатывает справочник.
9. Тест исполнителей: Иванов в двух проектах; неизвестный исполнитель из пакета → `pending` в проекте карточки;
   «подтвердить» — тот же UUID, карточка не менялась; «заменить существующим» — карточка (и пришедшая позже со
   старым ID) читается как запись существующего, отмена возвращает исполнителя; геолог видит свои записи с
   любого телефона; первый вход по QR создаёт учётную запись.
10. Новое поле карточки добавляется **только через данные** (`form_definition`) — без изменения кода.
11. Пакет проекта: экспорт → импорт в пустую БД даёт те же записи с теми же UUID; JSON-схема пакета
    сгенерирована и совпадает с закоммиченной.
12. Задачи и файлы: замена `JOBS_BACKEND` / `STORAGE_BACKEND` на тестовую реализацию в памяти не требует правок
    вне `app/platform` и `main.py`.

## 11. Чего не делать

- Не заводить доменные классы-двойники ORM, репозитории, `Protocol` и шину событий там, где нет второй
  реализации или второго потребителя. Исключения — только раздел 5.
- Не класть логику в роутеры: всё, что делает система, — в `services.py`.
- Не писать `import platform` и относительные импорты верхнего уровня: имя совпадает со стандартным модулем
  Python. Только `app.platform...`.
- Не хранить UTM и ГСК-2011 — только WGS 84.
- Не выставлять `server_seq` и `updated_at` из Python; не генерировать UUID в БД для таблиц, куда пишет телефон.
- Не писать в `record_history` из кода и не менять полевую запись без роста `record_version`.
- Не требовать учётную запись для работы телефона.
- Не связывать исполнителя с телефоном и не определять «свой» объект по `device_id` или тексту ФИО — только по
  `executors`.
- Не хранить ФИО в полевых данных и не переписывать `executors` при подтверждении или замене исполнителя.
- Не менять существующую версию алгоритма сети, формата пакета или API телефонов — только новая версия.
- Не обращаться к таблице `platform.job` и к путям файлов в обход `platform/jobs` и `platform/storage`.
- Не реализовывать учёт проб.

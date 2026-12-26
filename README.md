# Десктоп-сервер (аналог «Сурок-Гео»)

Серверная часть десктоп-модуля — сервер лагеря для мобильного приложения по ТЗ
заказчика. Реализованы **модели** серверной части (FastAPI / SQLAlchemy 2 async)
строго по `AGENT_MODELS.md`; источник истины по структуре БД — `schema_v4.sql`
(36 таблиц, 7 схем PostgreSQL).

Текущий этап — **фундамент моделей**: ORM 1:1 со `schema_v4.sql`, контракты core,
Pydantic-DTO, первая Alembic-миграция (повторяет `schema_v4.sql` целиком, включая
seed прав), зелёный import-linter. Доменная логика (`MergePolicy`, `CardValidator`,
алгоритм сети и т.д.), репозитории, тесты и эндпоинты — помечены `# TODO (next pass)`.

## Требования

- Python ≥ 3.12
- PostgreSQL 16 + PostGIS 3 (для миграций и работы; расширение `btree_gist` не нужно)

## Установка

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'          # приложение + import-linter, pytest
```

`sqlalchemy[asyncio]` тянет `greenlet` (нужен для async-движка).

## Конфигурация

Строка подключения берётся из переменной окружения `DATABASE_URL`
(драйвер `postgresql+psycopg` — psycopg 3, работает и async, и sync):

```bash
export DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/geofield"
```

По умолчанию (если переменная не задана) используется та же строка.
Приложение открывает async-сессии (`app/shared/db.py`); миграции Alembic
выполняются синхронно тем же драйвером.

## Миграции (Alembic)

Первая миграция `0001_schema_v4` воспроизводит `schema_v4.sql` целиком: схемы,
типы ENUM, sequence, функции и триггеры (`sync.touch`, `write_history`,
`check_rule_action`), 36 таблиц, индексы и начальные данные прав (2 роли,
19 бизнес-элементов, 56 + 18 правил).

```bash
# применить к пустой БД (создаст всю схему v4)
alembic upgrade head

# посмотреть SQL без подключения к БД (offline)
alembic upgrade head --sql

# откат (DROP SCHEMA ... CASCADE по всем 7 схемам)
alembic downgrade base

# сверить модели и БД
alembic check
```

При обновлении существующей внешней БД примените миграции `0007` и `0008` **до** запуска
нового кода: без `0008` (`accounts.device.user_id`) часть маршрутов отвечает 500.

```bash
.venv/bin/python -m alembic upgrade head
```

Вызывайте именно так: скрипт `.venv/bin/alembic` может ссылаться на другой venv.

> Миграция читает `schema_v4.sql` из корня репозитория и исполняет его
> пооператорно. Менять структуру = менять `schema_v4.sql` и добавлять новую
> миграцию; старые версии не переписывать (§10).

## Запуск в контейнерах (Docker, рекомендуется)

`app/deploy/` содержит `Dockerfile` и `docker-compose.yml` с тремя сервисами:

| Сервис | Образ | Назначение | Порт (хост → контейнер) |
|---|---|---|---|
| `db` | `postgis/postgis:16-3.4` | PostgreSQL 16 + PostGIS 3, БД `geofield` | `5432 → 5432` |
| `desktop-app` | сборка из `app/deploy/Dockerfile` | наш проект (FastAPI) | `8001 → 8000` |
| `pgadmin` | `dpage/pgadmin4` | веб-интерфейс к БД | `5050 → 80` |

`desktop-app` зависит от здоровья `db` (healthcheck) и при старте сначала выполняет
`alembic upgrade head` (воспроизводит `schema_v4`), затем поднимает сервер.

```bash
cd app/deploy
docker compose up --build        # собрать и поднять все сервисы (миграции применятся автоматически)
docker compose up --build -d     # то же в фоне
docker compose ps                # статус сервисов
docker compose logs -f desktop-app
docker compose down              # остановить (данные БД сохранятся в volume pgdata)
docker compose down -v           # остановить и удалить данные БД (volume pgdata)
```

Доступы после запуска:

- **API**: `http://127.0.0.1:8001/docs` (хост-порт 8001 → контейнер 8000, чтобы не
  конфликтовать с локальным uvicorn на 8000);
- **pgAdmin**: `http://127.0.0.1:5050` — логин `admin@example.com`, пароль `admin`;
  внутри добавить сервер с host `db`, port `5432`, user/password `postgres`, БД `geofield`;
- **БД напрямую**: `localhost:5432` (postgres/postgres);
- строка подключения внутри compose: `postgresql+psycopg://postgres:postgres@db:5432/geofield`.

Выполнить только миграции (разовый контейнер, без запуска сервера):

```bash
cd app/deploy
docker compose run --rm desktop-app alembic upgrade head
```

## Запуск приложения (локально, без Docker)

Эндпоинты вне текущего задания — `app/main.py` поднимает пустой FastAPI-каркас:

```bash
uvicorn app.main:app --reload
```

Запускать из **корня** репозитория (пакет импортируется как `app.*`; папку `app/`
в `sys.path` не добавлять, §10).

## Проверки

```bash
lint-imports                 # 8 контрактов архитектуры из .importlinter (§8)
python -m compileall app     # синтаксис всех модулей
alembic upgrade head --sql   # миграция воспроизводит schema_v4 без БД
pytest                       # юнит-тесты домена без БД — появятся следующим заходом (§9.4)
```

## Ориентирование в проекте

Модульный монолит: каждый модуль = ограниченный контекст = своя схема PostgreSQL
и своя декларативная база (`make_base(schema)`). Общей `Base`/`models.py` нет (§10).

```
app/
├── shared/            db.py (make_base, SyncedMixin, pg_enum, async-сессии), geo.py
├── accounts/          вход в веб, роли, устройства, QR-вход
│   ├── domain/        роль → права
│   ├── infrastructure/orm.py   (role, business_element, access_rule, user_account, device, login_qr)
│   └── api.py         Scope, current_user(), can(user, element, action)
├── project/           проект, исполнители, справочники, формы
│   ├── domain/        project.py, employee.py, dictionary.py
│   ├── infrastructure/orm.py, repository.py
│   └── api/           __init__.py (публичные функции), schemas.py, router.py
├── planning/          контур, сеть, профили, точки, назначения, подложки, треки
│   ├── domain/        contour.py, grid/ (algorithm_v1.py — общий с телефоном), profile.py, naming.py
│   ├── infrastructure/orm.py, repository.py
│   └── api/           __init__.py, schemas.py, router.py
├── field_data/        CORE — карточки, геомаршруты, фото, конфликты
│   ├── contracts/     ОПУБЛИКОВАННЫЙ ЯЗЫК (от него зависят все): sources, forms, events, dto, ports
│   ├── domain/documentation/  sampling_record, card_validation, georoute, route_workflow,
│   │                          media, merge (слияние), ownership (is_own)
│   ├── infrastructure/orm.py, repository.py
│   └── api/           schemas.py, router.py
├── reports/           только чтение через contracts.ports и <module>.api
│   ├── infrastructure/orm.py   (generated_file)
│   └── exporters/     points_xlsx, shp, gpkg, gpx, journal_docx, grid_xlsx, stats
├── sync/              обмен с телефонами
│   ├── infrastructure/orm.py   (device_project, device_state, received_change, project_package)
│   ├── package/       format_v1 (= JSON-схема пакета), reader, writer
│   └── v1/schemas.py  API телефонов (версионируется)
└── platform/          не домен; base.py + audit/ backups/ jobs/ (api.py + infrastructure/orm.py)
```

### Три вида моделей — не смешивать (§4)

| Вид | Где | Кто импортирует |
|---|---|---|
| **ORM** (`<module>/infrastructure/orm.py`) | SQLAlchemy-класс = одна таблица | только свой модуль |
| **Доменная** (`<module>/domain/*.py`) | dataclass с правилами, без ORM/веба | только свой модуль |
| **Контракт/схема** (`field_data/contracts`, `<module>/api`) | Pydantic + Protocol | контракты core — все; схемы API — свой роутер |

### Направление зависимостей (проверяется `lint-imports`)

- `field_data.contracts` ← все модули; сами контракты ни от чего не зависят;
- реализация `field_data` → `contracts`, `project.api`, `planning.api`, `accounts.api`;
  от неё не зависит никто (`sync` — только через порт `FieldDataIntake`);
- доменные модели не знают про SQLAlchemy/FastAPI/GeoAlchemy2;
- ORM-модели не выходят за свой модуль;
- `platform` зависит только от `shared` (внутри: `backups` → `jobs`).

## Ключевые правила (из `AGENT_MODELS.md`)

- Координаты только в WGS 84 (SRID 4326); UTM/ГСК-2011 — только при выводе (§6.6).
- `id` таблиц, куда пишет телефон, — без server_default (UUID приходит с телефона, §6.4).
- `server_seq`/`updated_at` ставит триггер БД; из Python не выставлять (`SyncedMixin`, §6.2).
- FK только внутри модуля; ссылки наружу — `uuid` без `ForeignKey` (§6.3).
- ФИО исполнителей — только в `project.employee`; в полевых данных только ID;
  чтение через `project.api.resolve_executor()`, замена — через `employee_alias` (§6.10).
- Учёт проб **отложен** — не реализовывать (§10).
- При сомнении в правиле предметной области — спросить, а не выдумывать (§0.4, §10).

## Документы

- `AGENT_MODELS.md` — задание на модели (архитектура, правила, критерии готовности §9).
- `schema_v4.sql` — источник истины по структуре БД.
- `.importlinter` — контракты зависимостей между модулями.
# GEO_FOR_CONTEXT

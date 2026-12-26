# Упаковка десктоп-приложения (one-click launch)

Цель: пользователь скачивает архив, запускает один исполняемый файл Electron — тот
поднимает Python-бэк, бэк поднимает bundled PostgreSQL и гонит миграции. Закрытие окна
корректно гасит всю цепочку.

## Модель процессов

```
GeoFieldDesktop(.exe)            Electron: UI + супервизор (electron/main.js)
   └─ python -m app.desktop_launcher   портативный CPython (НЕ системный)
        └─ postgres                    портативный бандл, поднимает бэк (lifespan)
```

Останов — graceful: Electron закрывает stdin бэка → `app/desktop_launcher.py` ловит EOF
→ штатный shutdown uvicorn → `app.main._lifespan` finally → `postgres_bundle.stop()`.
ОС-сигналы не используются (ненадёжны на Windows).

Опция B (а не PyInstaller): Python везётся **портативным бандлом**, по образцу
`pg-portable`. Так доставка рантаймов единообразна, и меньше боли с нативными
зависимостями (`pydantic-core`, `psycopg`, `shapely`, `argon2`).

## Сборка

Нативные колёса ставятся под текущую ОС → **собирать на целевой ОС** (кросс-сборки нет).

```bash
# 1) собрать resources/ (портативный Python + deps + app + data + pg-portable)
TARGET_OS=linux packaging/build_resources.sh      # на Linux
#   на Windows (Git Bash): TARGET_OS=windows packaging/build_resources.sh

# 2) собрать Electron-дистрибутив (копирует resources/ в app.resourcesPath)
cd electron
npm install
npm run dist
```

Результат `build_resources.sh` → `packaging/resources/`:

```
resources/
├── python/<os>/        портативный CPython + deps + пакет app (pip install .)
├── migrations/  alembic.ini  schema_v4.sql
└── pg-portable/<os>/
```

Пакет `app` ставится в site-packages портативного Python (через `pip install .`),
поэтому отдельной папки `app/` в `resources/` нет; `migrations/`, `alembic.ini`,
`schema_v4.sql` едут как data и находятся по `APP_RESOURCE_ROOT` (его выставляет
`electron/main.js` в packaged-режиме, вместе с `PG_BUNDLE_ROOT`).

## Проверка бэка без Electron

Собранный бандл можно поднять напрямую — удобно отлаживать упаковку:

```bash
APP_RESOURCE_ROOT=packaging/resources \
PG_BUNDLE_ROOT=packaging/resources/pg-portable \
USE_BUNDLED_DB=1 \
  packaging/resources/python/linux/bin/python3 -m app.desktop_launcher
# затем: curl http://127.0.0.1:8000/api/version
```

## Dev-запуск (без сборки)

Electron умеет поднимать бэк из `.venv` репозитория (см. `backendSpec` в `main.js`):

```bash
cd electron && npm install && npm start
# при нестандартном интерпретаторе: BACKEND_CMD=/path/to/python npm start
```

## Что настраивается

| env | назначение |
|---|---|
| `TARGET_OS` | `linux` \| `windows` — какой бандл собирать |
| `PY_VERSION` / `PBS_RELEASE` | версия портативного CPython (python-build-standalone) |
| `PG_BUNDLE_ROOT` | откуда брать `pg-portable` при сборке (по умолчанию `<repo>/pg-portable`) |
| `APP_URL` | что грузит окно Electron (по умолчанию `/docs`; сюда — свой фронт) |
| `APP_PORT` | порт бэка (по умолчанию 8000) |

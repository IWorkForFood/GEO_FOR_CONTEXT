# INVENTORY — текущий фронт и API (этап 1 плана)

Разведка существующего десктоп-UI и бэкенда FastAPI перед переносом фронта на
React + HeroUI v3 + FSD. Код не менялся. Источник истины — `app/` на момент
коммита `955d8c8`.

## Как бэкенд раздаёт фронт

- Приложение собирается в `app/main.py` → `create_app()`.
- Демо-UI («витрина API») живёт в модуле `app/webui/`:
  - HTML-страницы — `app/webui/pages/*.html`, отдаются роутером `app/webui/__init__.py`
    на путях `GET /ui*` (каждая страница — отдельный обработчик, `include_in_schema=False`).
  - Статика (CSS/JS/вендоры) — `app/webui/static/`, монтируется как
    `app.mount("/ui/static", _NoCacheStatic(...))` (см. `mount_static`).
  - Всё отдаётся с `Cache-Control: no-store` (`_NoCacheStatic`, `_page`), чтобы
    Chromium в Electron не показывал устаревшую страницу.
  - Файлы едут как package-data (`importlib.resources.files`), работает и под
    `pip install .`, и под заморозкой (PyInstaller).
- **Корневого маршрута `/` нет.** Electron-окно открывает `http://127.0.0.1:8000/ui`
  (`electron/main.js`: `WINDOW_URL`), health-check — `GET /api/version`
  (`HEALTH_URL`, единственный always-on эндпоинт без авторизации).
- Статика не обслуживается с `html=True` и нет catch-all/SPA-fallback — всё строго
  по явным путям. Обновление (F5) на любой `/ui/...` работает, т.к. каждый путь —
  реальный обработчик.
- FastAPI по умолчанию отдаёт `/docs`, `/redoc`, `/openapi.json` (title задан,
  схема доступна — пригодится этапу 3 для `openapi-typescript`).

## Страницы (что видит и делает пользователь)

Общий каркас всех страниц — `static/js/shell.js` (`GEO.mountShell`): рисует левый
сайдбар (264px, 7 пунктов навигации) и выполняет **автологин** фиксированной
учёткой `glavgeolog / ChangeMe123!` → токен хранится в памяти страницы, во все
запросы идёт `Authorization: Bearer <token>` (`GEO.H()`). Выхода/ввода логина в
UI нет — это витрина. Роль и имя подтягиваются из `GET /auth/me`.

| Путь (UI) | Страница | HTML / JS | Что делает пользователь | Вызываемые эндпоинты |
|---|---|---|---|---|
| `/ui` | Проекты (главная) | `home.html` / `home.js` | Список проектов карточками; выбор типа (геохим/геол); «Создать» → мастер; «Демо-проект»; у карточки меню «Скачать ZIP»; клик по карточке → экран проекта | `GET /projects`; `POST /projects` (демо из `/ui/sample-project.json`); `GET /ui/sample-project.json`; `GET /api/v1/sync/package.zip?project_id=` (скачать ZIP, с `X-Device-Id`) |
| `/ui/wizard` | Мастер создания проекта (9 шагов) | `wizard.html` / `wizard.js` | Название/префикс → контур (GPX/KML/KMZ, парсинг на клиенте) → подложки (макет) → параметры сети → предпросмотр сети (turf, строится на клиенте) → форма карточки → правило «отобрана» → настройки → 4-значный код → публикация | `POST /auth/login`; `POST /projects` (собранная структура: project/form_definitions/contours/grids/profiles/planned_points) |
| `/ui/project?id=` | Экран проекта | `project.html` / `project.js` | Шапка (правка name/site_name), селектор проекта, карта MapLibre (контур+точки, фильтры слоёв, выбор точки), импорт ZIP с изменениями, таблица точек (правка имени), таблица карточек (правка значений), исполнители проекта (добавить из реестра) | `GET /projects`; `PATCH /projects/{id}`; `GET /planning/projects/{id}/geojson`; `GET /planning/projects/{id}/planned-points`; `PATCH /planning/planned-points/{id}`; `GET /field-data/projects/{id}/records`; `PATCH /field-data/records/{id}`; `GET /projects/{id}/employees`; `GET /employees`; `POST /projects/{id}/employees`; `POST /api/v1/sync/package.zip` (импорт изменений) |
| `/ui/employees` | Реестр исполнителей | `employees.html` / `employees.js` | Поиск, панель «ожидают подтверждения» (с телефона), добавить исполнителя | `GET /employees`; `POST /employees` |
| `/ui/users` | Веб-пользователи | `users.html` / `users.js` | Список учёток (старшие геологи / геологи), создать учётку с ролью, сменить свой пароль. «Сброс пароля» — заглушка (эндпоинта нет) | `GET /auth/users`; `POST /auth/users`; `POST /auth/change-password` |
| `/ui/card` | Карточка и справочники | `card.html` (статический макет) | Просмотр полей формы, справочников, правила «отобрана». **Данные захардкожены в HTML**, API не вызывает (кроме входа в shell) | — (только `GET /auth/login`, `GET /auth/me` из shell) |
| `/ui/intake` | Приём данных | `intake.html` (статический макет) | Макет дропзоны пакета, список телефонов, разбор конфликтов. **Всё захардкожено**, API не вызывает | — (только shell) |
| `/ui/exports` | Выгрузки | `exports.html` | Заглушка «Раздел в разработке» | — (только shell) |
| `/ui/journal` | Журнал и обслуживание | `journal.html` | Заглушка «Раздел в разработке» | — (только shell) |

Вспомогательные ресурсы витрины (не страницы): `GET /ui/sample-project.json`
(демо-структура для `POST /projects`), `GET /ui/sample-package.zip` (пример
ZIP-пакета для импорта).

## API-эндпоинты (по роутерам)

Авторизация в таблице: **JWT** = `Depends(get_current_user)` (Bearer-токен);
**scoped** = `scoped_permission(resource, action)` (Bearer + проверка права с
областью own/all); **device** = только заголовок `X-Device-Id` (телефон);
**нет** = обработчик не навешивает зависимость авторизации.

### accounts — `app/accounts/router.py`, префикс `/auth`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `POST /auth/login` | нет | Вход по логину+паролю → `TokenResponse` (access_token, must_change_pw) |
| `POST /auth/change-password` | JWT | Смена своего пароля, снимает `must_change_pw`, 204 |
| `GET /auth/me` | JWT | Текущий пользователь (`UserDTO`) |
| `GET /auth/users` | scoped `user:read` | Список веб-пользователей с ролями |
| `POST /auth/users` | scoped `user:create` | Завести веб-пользователя с ролью (409 занят логин, 400 нет роли) |
| `GET /auth/devices` | scoped `device:read` | Телефоны: последний обмен, проекты, владелец |
| `PUT /auth/devices/{device_id}/owner` | scoped `device:pair` | Закрепить телефон за геологом (404 нет телефона/учётки, 409 отозван/отключена/не геолог) |
| `DELETE /auth/devices/{device_id}/owner` | scoped `device:pair` | Снять владельца телефона |

### project — `app/project/router.py`, префиксы `/projects` и `/employees`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `GET /employees` | JWT | Общий реестр исполнителей сервера |
| `POST /employees` | JWT | Создать исполнителя в реестре |
| `GET /projects` | JWT | Все проекты + плоский список входящих сущностей (через порт planning_sink) |
| `POST /projects` | JWT | Опубликовать собранный проект целиком (409 project_exists / missing_files) |
| `PATCH /projects/{project_id}` | JWT | Правка шапки (name/site_name), 404 если нет |
| `GET /projects/{project_id}/employees` | JWT | Действующие исполнители проекта |
| `POST /projects/{project_id}/employees` | JWT | Добавить исполнителя (нового или по employee_id), идемпотентно |

### planning — `app/planning/router.py`, префикс `/planning`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `GET /planning/projects/{project_id}/planned-points` | JWT | Проектные точки |
| `GET /planning/projects/{project_id}/geojson` | JWT | FeatureCollection (контур+точки) для карты |
| `PATCH /planning/planned-points/{point_id}` | JWT | Правка имени точки, 404 если нет |

### field_data — `app/field_data/router.py`, префикс `/field-data`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `GET /field-data/projects/{project_id}/records` | scoped `sampling_record:read` | Карточки точек (свои/все по области) |
| `GET /field-data/records/{record_id}` | scoped `sampling_record:read` | Одна карточка (404/403) |
| `PATCH /field-data/records/{record_id}` | scoped `sampling_record:update` | Правка карточки (422 card_invalid) |
| `POST /field-data/records/{record_id}/move` | scoped `sampling_record:move_point` | Перенос фактической точки на карте |
| `GET /field-data/projects/{project_id}/georoutes` | scoped `georoute:read` | Геомаршруты (свои/все) |
| `PATCH /field-data/georoutes/{route_id}` | scoped `georoute:update` | Правка маршрута (только в processing) |
| `PATCH /field-data/observation-points/{point_id}` | scoped `georoute:update` | Правка точки наблюдения |
| `POST /field-data/georoutes/{route_id}/transition` | JWT + проверка action | Смена статуса маршрута submit/return/close |
| `PATCH /field-data/media/{media_id}/caption` | JWT | Подпись к фото/аудио |

### reports — `app/reports/router.py`, префикс `/reports`
Роутер подключён, но **эндпоинтов нет** (TODO next pass — выгрузки и «Журнал»).
Экспортёры реализованы в `app/reports/exporters/` (xlsx/gpx/shp/gpkg/docx), но к
HTTP не подключены.

### sync v1 (API телефонов) — `app/sync/v1/router.py`, префикс `/api/v1`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `POST /api/v1/sync/files/missing` | нет | HAVE/NEED: какие sha256 серверу не известны |
| `PUT /api/v1/sync/files/{sha256}` | нет | Заливка блоба по содержимому (resumable, 308/201) |
| `HEAD /api/v1/sync/files/{sha256}` | нет | Текущее смещение докачки (`Upload-Offset`) |
| `GET /api/v1/sync/files/{sha256}` | нет | Скачивание блоба (resumable, Range/206) |
| `POST /api/v1/sync/package` | нет | Импорт пакета multipart (одна транзакция, идемпотентно) |
| `POST /api/v1/sync/package.zip` | нет | Импорт пакета ZIP-файлом |
| `GET /api/v1/sync/package` | device | Экспорт пакета multipart |
| `GET /api/v1/sync/package.zip` | device | Экспорт пакета ZIP |
| `GET /api/v1/sync/projects` | device | Каталог проектов устройства |
| `POST /api/v1/sync/push` | нет (device_id в теле) | Онлайн-дельты телефон→сервер |
| `GET /api/v1/sync/pull` | device | Онлайн-дельты сервер→телефон |
| `POST /api/v1/sync/device-projects` | scoped `device:pair` | Привязать проект к устройству (решение десктопа) |

### sync meta — `app/sync/meta_router.py`, префикс `/api`
| Метод/путь | Авторизация | Назначение |
|---|---|---|
| `GET /api/version` | нет | Поддерживаемые версии протокола/формата (health + сопряжение) |

> Примечание: контракт sync описан в `docs/adr/0002-sync-endpoint-contracts.md`
> (Bearer + `X-Device-Id` + `X-Protocol-Version: 1`). В коде обработчиков `JWT`
> на большинстве sync-ручек ещё не навешан — это состояние «как есть», не трогаем
> (условие плана: авторизацию и контракты не менять).

## Модель авторизации (кратко)

- **Схема:** JWT HS256, Bearer (`app/accounts/security.py`, `deps.py`). Секрет и
  TTL — из env (`AUTH_JWT_SECRET`, `AUTH_TOKEN_TTL_MIN`, по умолчанию 720 мин).
  Токен stateless (таблицы сессий нет), subject = `user_id`.
- **Пароли:** argon2 (`PasswordHasher`). При заведении пользователя ставится
  `must_change_pw` → клиент требует смену при первом входе.
- **Роли и права:** роли `senior_geologist` (старший геолог, полные права) и
  `geologist` (геолог). Права ресурс×действие; `scoped_permission` отдаёт область
  `own`/`all` — геолог видит/правит свои записи, старший геолог все
  (`app/accounts/permissions.py`).
- **Телефоны:** отдельный контур — идентификация устройства заголовком
  `X-Device-Id` (UUID), без JWT на части sync-ручек.
- **Витрина (текущий UI):** жёстко логинится `glavgeolog/ChangeMe123!` в
  `shell.js`/`wizard.js`, токен в памяти страницы. Полноценной формы входа,
  хранения токена и выхода в UI нет — это надо спроектировать на новом фронте.

## Конфликты путей API и будущих страниц (на этап 3/6)

Новый фронт на этапе 6 заменит старую статику, FastAPI будет отдавать `index.html`
для путей вне API/файлов сборки, а неизвестные API-пути должны давать 404. Узкие места:

1. **Нет единого префикса `/api`.** API размазан по корню: `/auth`, `/projects`,
   `/employees`, `/planning`, `/field-data`, `/reports` — в корне, а `/api/version`
   и `/api/v1/*` — под `/api`. Значит SPA-fallback нельзя построить по простому
   правилу «всё кроме `/api/*` → index.html»: придётся перечислять ВСЕ API-префиксы
   явно, иначе часть API перехватит catch-all (и наоборот — deep-link SPA уйдёт в API).
2. **`/projects` и `/employees` — ровно те URL, что напрашиваются для страниц SPA.**
   Хард-рефреш/прямой переход на `/projects` или `/employees` попадёт в API и вернёт
   JSON, а не `index.html`. Варианты: держать клиентские маршруты SPA под своим
   префиксом (напр. весь UI под `/` с внутренними путями, не совпадающими с API), либо
   убрать коллизии иначе. Это надо решить до этапа 6.
3. **`/ui` и `/ui/static` заняты старой витриной.** По плану старую статику до
   этапа 6 не трогаем, затем переносим в `legacy/`. Electron-окно сейчас открывает
   `/ui` (`electron/main.js` → `WINDOW_URL`) — при переключении (этап 6) надо будет
   обновить `WINDOW_URL` на корень нового фронта и проверить health на `/api/version`.
4. **Служебные пути FastAPI:** `/docs`, `/redoc`, `/openapi.json` заняты — SPA не
   должен использовать эти маршруты. `/openapi.json` нужен этапу 3 для генерации типов.
5. **Файлы сборки.** Для нового фронта понадобится отдельный префикс статики
   (напр. `/assets`), чтобы catch-all на `index.html` не перехватывал реальные файлы.
</content>
</invoke>

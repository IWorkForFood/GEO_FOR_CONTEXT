# ADR-0002: Форматы контрактов эндпоинтов синхронизации

## Статус

Принято — 2026-11-14

Детализирует [ADR-0001](0001-sync-contract.md). 0001 фиксирует схему обмена
(два канала, content-addressing, HAVE/NEED, доверие на LAN); здесь — точные
форматы запрос/ответ, типы полей, коды ошибок и гарантии идемпотентности по
каждому эндпоинту `v1`.

## Контекст

Мобильной (Kotlin) команде нужен точный контракт каждого эндпоинта, а не только
общая схема. Типы полей берутся из существующих моделей, чтобы схемы совпадали
с БД:

- `FieldChange` — `app/field_data/schemas.py` (`entity`, `entity_id`,
  `project_id`, `base_version`, `values`, `source`, `device_id`);
- `ChangeSource ∈ {phone, desktop}` — `app/db.py`;
- `received_change.result ∈ {accepted, merged, rejected}` — `app/sync/models.py`;
- `record_version`, `sync_conflict` — `app/field_data/models.py`;
- курсор `device_state.last_pull_seq`, идемпотентность `project_package.id`.

JSON-схемы генерируются из `sync/v1/schemas.py` и общие с Kotlin (§0.3, §7).

## Решение

### Общие правила

- Заголовки каждого запроса: `Authorization: Bearer <token-из-QR>`,
  `X-Device-Id: <uuid>`, `X-Protocol-Version: 1`.
- Единый конверт ошибок для любого 4xx/5xx:

  ```jsonc
  { "error": { "code": "version_mismatch", "message": "…", "detail": {…} } }
  ```

- **Порядок:** сначала файлы (`files/missing` → `PUT files`), потом данные
  (`package` / `push`).
- `server_seq` — только в ответах сервера; `change_id` / `base_version` — только
  в запросах телефона. Телефон не присылает `server_seq`, `record_version`,
  `updated_at` (они серверные/триггерные).

---

### 1. `POST /api/v1/sync/files/missing` — HAVE/NEED

Клиент спрашивает, каких блобов нет на сервере, до заливки. Чистая операция
(без сайд-эффектов).

```jsonc
// Request
{ "sha256": ["ab12…", "cd34…", "ef56…"] }

// Response 200
{ "need": ["cd34…"] }                 // подмножество, которого у сервера нет
```

Ошибки: `400 invalid_sha256` (не 64-hex), `401`.

---

### 2. `PUT /api/v1/sync/files/{sha256}` — заливка крупного блоба (resumable)

Для `basemap`, медиа, профилей-исходников. Тело — бинарь.

```
PUT /api/v1/sync/files/ab12…
Content-Range: bytes 0-1048575/5242880
Content-Type: application/octet-stream
<binary>
```

```jsonc
// Response 308 — чанк принят целиком, шлём следующий с next_offset (НЕ ошибка)
{ "received": 1048576, "next_offset": 1048576 }

// Response 201 — файл целиком получен и sha256 сошёлся
{ "sha256": "ab12…", "size_bytes": 5242880 }
```

- **`308` — это штатный прогресс, а не сбой.** «Неполный файл» — ожидаемое состояние
  посреди многочанковой заливки, которое сервер явно подтверждает. Сетевая ошибка
  выглядит иначе: **нет валидного ответа** (обрыв/таймаут) либо `5xx`. То есть `308` и
  сетевой сбой взаимоисключающи — либо сервер успел ответить `308` (чанк дошёл), либо
  ответа нет (ретрай/докачка).
- **Сервер коммитит только целый чанк.** `received` двигается лишь после полностью
  прочитанного чанка, поэтому полуприехавший кусок не фиксируется, а `received` всегда
  отражает реально сохранённые байты.
- **Валидация длины чанка:** пришедших байт должно быть ровно `end − start + 1` из
  `Content-Range`; иначе `400` (усечённый чанк), `received` не двигается.
- Целостность: сервер считает sha256 собранного файла; не сошёлся →
  `422 checksum_mismatch`, файл отбрасывается.
- Идемпотентность: повторный PUT существующего sha256 → сразу `201`.
- **Докачка:** `HEAD /files/{sha256}` → `200` с заголовком `Upload-Offset: N` (тело
  пустое — это HEAD). `N` — с какой позиции продолжать; `0` — сначала; `= total` — блоб
  уже собран. Это единственный источник правды о прогрессе.
- Ошибки: `400 bad_content_range` / усечённый чанк, `413 too_large`,
  `422 checksum_mismatch`.

---

### 3. `POST /api/v1/sync/package` — импорт пакета (одна транзакция)

`multipart/form-data`: манифест + `field_data.jsonl` + мелкие файлы. Крупные
уже залиты через (2), в пакете только ссылки по sha256.

```jsonc
// часть "manifest" (application/json)
{
  "package_id": "7f90…",            // идемпотентный ключ = project_package.id
  "format_version": "1",
  "direction": "import",
  "project_id": "a0c3…",
  "device_id": "d7…",
  "counts": { "sampling_record": 12, "media": 4 },
  "requires_files": ["ab12…", "cd34…"]
}
// часть "structure" (application/json, опц. — только если проект новый)
// часть "field_data" (application/jsonl): { "change_id":…, "change": FieldChange }
// части "file:<sha256>" — мелкие бинарники
```

```jsonc
// Response 200
{
  "package_id": "7f90…",
  "status": "applied",              // applied | already_applied
  "results": [
    { "change_id": "e5…", "entity_id": "b1f2…", "result": "merged", "new_version": 4 },
    { "change_id": "e6…", "entity_id": "c7…",  "result": "rejected", "reason": "stale_base" }
  ],
  "missing_files": []
}
```

- Транзакционность: вся запись — одна транзакция; порядок разбора
  `structure → executors → field_data` (как в `sync/services.py`).
- Идемпотентность: повтор `package_id` → `status: "already_applied"` +
  сохранённый `result` из `project_package.result`.
- Недостающие файлы: незалитый sha256 из `requires_files` → `409` +
  `{ "missing_files": [...] }`; клиент дольёт через (2) и повторит.
- Полевые записи в `field_data.jsonl` — те же `FieldChange`, поэтому семантика
  `base_version` (create/update/merge) та же, что в `push` (см. ниже).
- Повторная структура: проект уже есть, все точки и формы пакета в нём найдены и поля
  форм те же → структура пропускается, карточки применяются. Иначе `409 project_exists`.
- Исполнители (`structure.executors`) принимаются и для известного проекта; чтобы прислать
  только их, достаточно структуры из `project` + `executors` с новым `package_id`.
  Сопоставление — по `id`: `employee_alias.alias_id`, затем `employee.id`; незнакомый
  заводится в реестре (`pending`) вместе с alias. По ФИО не склеиваем; исключённого из
  проекта на десктопе пакет не возвращает. Незнакомый `executor.device_id` заводится, как и
  устройство самого пакета. Пакеты с исполнителями принимаются по очереди (блокировка до
  конца транзакции), поэтому один новый человек в параллельных пакетах не задваивается.
- `GET /sync/package(.zip)` отдаёт исполнителей с `id` (alias, иначе `employee.id`),
  `employee_id`, `alias_ids`, `full_name`, `role`. Телефон ищет своего по любому из этих
  ID и заводит нового, только если не нашёл. Тем же запросом он обновляет исполнителей уже
  загруженного проекта: `structure_version` при их изменении не растёт.
- Полевые записи хранят ID исполнителя таким, каким его прислал телефон (alias или
  `employee.id`). Десктоп находит человека по `id` + `alias_ids` из
  `GET /projects/{id}/employees`.
- Решение по `pending` принимает десктоп: `GET /employees/pending`,
  `POST /employees/{id}/confirm` (создать нового), `POST /employees/{id}/merge {target_id}`
  (объединить). При объединении строка pending удаляется, а её `employee.id` и все её alias
  становятся alias выбранного; участие в проектах переходит без дублей, полевые записи и их
  история не переписываются. Берётся та же блокировка, что и при приёме.
- После объединения пакет несёт одного исполнителя: `employee_id` — выбранного, а в
  `alias_ids` есть и прежние alias, и прежний `employee_id`. Телефон, нашедший по этим ID
  несколько своих исполнителей, должен считать их одним. `id` мог смениться на alias другого
  телефона — искать нужно по всем ID. Присланный прежний ID сервер относит к выбранному.
- Права: `employee:create`/`employee:map`. `all` (старший геолог) — любые исполнители; `own`
  (геолог) — если все проекты нового (а при объединении и выбранного) хранились на его
  телефонах: закреплённых за его учёткой (`accounts.device.user_id`) и не отозванных. `all`
  действует только вместе с `employee:update = all`, иначе сужается до `own`.
- Добавление в проект (`POST /projects/{id}/employees`): старший геолог — кого угодно и куда
  угодно. Геолог — только в доступный ему проект (хранился на его телефоне или в нём числится
  его исполнитель): нового — свободно, существующего (`employee_id`), в том числе ранее
  исключённого, — только если уже вправе его объединять. Исполнителя без проектов добавляет
  старший геолог. Иначе `403 add_forbidden`: добавление не должно давать право на объединение.
  Поэтому нового человека для проекта геолог заводит этим же запросом (`full_name`), а не
  через `POST /employees` с последующим добавлением.
- «Доступный» для добавления проект — хранившийся на закреплённом за геологом телефоне или
  тот, где числится его исполнитель (`employee.user_id`). Это шире видимости в `GET /projects`:
  там геолог видит только проекты второго вида.
- Телефон за геологом закрепляет старший геолог на десктопе: `GET /auth/devices`,
  `PUT`/`DELETE /auth/devices/{id}/owner`. Ни пакет, ни `push` владельца не задают. Вход по QR
  в дальнейшем заполнит то же поле через `accounts.services.set_device_owner`.
- Привязать проект к телефону с десктопа (`POST /sync/device-projects`) может только старший
  геолог (`device:pair`): привязка расширяет права владельца телефона.
- Известное ограничение: `POST /sync/package` и `POST /sync/package.zip` принимаются без токена
  и тоже создают привязку телефона (`device_id` из манифеста) к проекту. Значит, пакет с чужим `device_id` может
  расширить права владельца этого телефона. Такой пакет может и включить в проект существующего
  исполнителя, назвав его серверный `employee.id` в `structure.executors`: человек без проектов
  станет относиться только к проекту этого телефона, и владелец получит право на объединение с
  ним в обход `403 add_forbidden`. И то и другое закроет авторизация sync (сопряжение по токену).
- Ошибки: `409 project_exists`, `422 counts_mismatch`, `400 bad_format_version`.

---

### 4. `POST /api/v1/sync/push` — онлайн-дельты телефон → сервер

```jsonc
// Request
{
  "device_id": "d7…",
  "changes": [
    { "change_id": "e5…",
      "change": {
        "entity": "sampling_record",   // sampling_record|observation_point|georoute|media|track
        "entity_id": "b1f2…",
        "project_id": "a0c3…",
        "base_version": 3,             // 0 = создание; >0 = правка от этой record_version
        "values": { "status": "sampled", "values": { "depth_m": 1.5 } },
        "source": "phone",             // phone | desktop
        "device_id": "d7…"
      } 
    }
  ]
}
```

```jsonc
// Response 200
{
  "results": [
    { "change_id": "e5…",
      "entity_id": "b1f2…",
      "result": "merged",              // accepted | merged | rejected
      "new_version": 4,                // новый record_version → следующий base_version
      "server_seq": 5044,
      "conflicts": [                   // только при merged, из sync_conflict
        { "field": "depth_m", "kept": 1.5, "kept_source": "phone",
          "lost": 1.4, "lost_source": "desktop" } ],
      "reason": null }                 // при rejected: stale_base | unknown_entity | …
  ]
}
```

- Идемпотентность: повтор `change_id` → тот же `result`, данные не трогаются.
- Порядок: `changes` применяются по порядку массива; родитель раньше ребёнка
  (georoute до observation_point).
- **Семантика `base_version`** (телефон ведёт `record_version` по каждой записи):
  - `base_version = 0` — **создание**. Записи на сервере быть не должно → insert,
    `record_version := 1`. Если запись с таким `entity_id` уже есть в этом проекте,
    телефон просто не знает о приёме (обмен ZIP-файлом, ответ до него не дошёл) →
    слияние. База — последние значения, присланные телефоном, по `record_history`.
    Итог: `accepted`, при конфликтах с десктопом — `merged`; без изменений версия не
    растёт. Запись другого проекта или `source = desktop` → `rejected: already_exists`.
  - `base_version > 0` и `base_version == current` — **чистая правка** → apply,
    `record_version := base_version + 1`, `result: accepted`.
  - `base_version > 0` и `base_version < current` — правили от устаревшей версии →
    трёхстороннее слияние, `result: merged` (+ `conflicts`). Поле, равное базе, телефон
    не менял: остаётся значение сервера.
  - `base_version > 0`, а записи на сервере нет → `rejected: unknown_base`
    (не создание — create отличается только `base_version = 0`).
- Ошибки отдельных изменений едут в `result: rejected`, HTTP остаётся `200`;
  `400` — только на кривой конверт.

---

### 5. `GET /api/v1/sync/pull` — онлайн-дельты сервер → телефон

Телефон отдаёт только курсор; проекты сервер берёт из `device_project`.

```
GET /api/v1/sync/pull?since=5000&limit=500
```

```jsonc
// Response 200
{
  "rows": [
    { "entity": "sampling_record",
      "server_seq": 5044,              // двигает last_pull_seq
      "record_version": 4,             // новый base_version
      "deleted": false,                // томбстоун для удалений
      "data": { "id": "b1f2…", "project_id": "a0c3…", "status": "sampled",
                "values": {…}, "executors": [...] } }
  ],
  "next_seq": 5044,
  "has_more": false,                   // true → повторить с since=next_seq
  "server_files": ["ab12…"]            // sha256 к докачке (медиа/карта)
}
```

- Сущности в выдаче: **только полевые** `sampling_record` (media — следующим заходом).
  Структура проекта (project/form_definition/contour/grid/profile/planned_point/…) через
  pull **не** ходит — она доставляется export-пакетом (`GET /sync/package`, тот же
  `format_v1`, что и импорт), чтобы структура выглядела одинаково по HTTP и в ZIP-файле.
- Пагинация: `has_more: true` → повтор с `since=next_seq` до `false`.
- Удаления: `deleted: true` + `server_seq` (томбстоун), иначе телефон не узнает
  об удалённой строке.
- Файлы: строка-медиа несёт `sha256`; байты телефон тянет через
  `GET /files/{sha256}`.
- Ошибки: `400 invalid_cursor`, `401`.

## Последствия

Сводка гарантий:

| Эндпоинт | Идемпотентность по | Транзакция | Resumable |
|---|---|---|---|
| `files/missing` | — (чистая) | — | — |
| `PUT files/{sha256}` | `sha256` | — | да |
| `POST package` | `package_id` | да, вся запись | нет (файлы — заранее) |
| `POST push` | `change_id` (на запись) | на запись | — |
| `GET pull` | — (курсор) | — | пагинация |

- Схемы переносятся в `sync/v1/schemas.py` как Pydantic-модели
  (`PushRequest/PushResponse`, `PullResponse`, `PackageManifest`,
  `FilesMissingRequest/Response`, общий `ErrorEnvelope`); из них генерируется
  JSON-схема для Kotlin.
- Удаления передаются томбстоунами (`deleted` + `server_seq`) — механика и
  правило delete-vs-edit вынесены в [ADR-0005](0005-deletions-tombstones.md).
- Коды ошибок (`stale_base`, `unknown_entity`, `counts_mismatch`, …) стоит
  собрать в единый перечень-enum, общий для сервера и Kotlin.
- Несовместимое изменение любого контракта → `v2/`, `v1/` остаётся (§7).

## Ссылки

- [ADR-0001](0001-sync-contract.md) — общая схема синхронизации.
- `app/field_data/schemas.py` — `FieldChange`, `base_version`.
- `app/sync/models.py` — `received_change`, `device_state`, `project_package`.
- `app/sync/v1/schemas.py`, `app/sync/v1/router.py` — заготовки (TODO).

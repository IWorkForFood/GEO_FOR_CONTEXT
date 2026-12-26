# ADR-0006: Приём медиа (фото/аудио) через sync

## Статус

Принято — 2026-12-04

Уточняет [ADR-0002](0002-sync-endpoint-contracts.md) (`media` как сущность `field_data`,
`counts.media`) и опирается на [ADR-0001](0001-sync-contract.md) (content-addressing
бинарников по `sha256`). Фиксирует то, что эти ADR оставляли открытым: **состав полей
медиа и семантику его приёма**.

## Контекст

ADR-0001/0002 закрепили транспорт медиа (едет как `FieldChange` с `entity="media"`,
байты — по `sha256` через `/sync/files`, строка считается в `counts.media`), но **не
перечисляли состав `FieldChange.values` для медиа** и не оговаривали, какие операции над
медиа допустимы. Параллельно существовал отдельный путь приёма через desktop-ручки
`POST /field-data/media` + `PUT /field-data/media/{id}/file` — он дублировал заливку байт
по `sha256` и жил мимо общего механизма sync.

Решение: **единственный путь приёма медиа — sync**; desktop-ручки приёма удалены.

## Решение

### 1. Медиа принимается только через sync

Фото/аудио приходят с телефона тем же каналом, что и карточки:

- **онлайн:** `POST /api/v1/sync/push` — `FieldChange` с `entity="media"`;
- **офлайн:** `POST /api/v1/sync/package` — та же строка в части `field_data.jsonl`.

Отдельных ручек приёма медиа больше нет. Desktop оставляет за собой только правку
подписи: `PATCH /field-data/media/{id}/caption`.

### 2. Состав `FieldChange.values` для медиа

Конверт `FieldChange` — как обычно (`entity`, `entity_id`, `project_id`, `base_version`,
`source`, `device_id`), где `entity_id` = id записи медиа (генерит телефон). Поля самого
медиа лежат в `values`:

```jsonc
{
  "entity": "media",
  "entity_id": "9b1e…",              // id записи медиа (с телефона)
  "project_id": "a0c3…",
  "base_version": 0,                 // по соглашению 0; для медиа не интерпретируется (п.3)
  "source": "phone",
  "device_id": "d7…",
  "values": {
    // привязка — РОВНО ОДНО из двух (как CHECK таблицы field_data.media):
    "sampling_record_id": "…",       // UUID | отсутствует
    "observation_point_id": "…",     // UUID | отсутствует

    "kind": "photo",                 // "photo" | "audio"  (ОБЯЗАТЕЛЬНО)
    "seq_no": 1,                     // int, порядковый номер   (ОБЯЗАТЕЛЬНО)
    "file_name": "IMG_001.jpg",      // имя как на телефоне      (ОБЯЗАТЕЛЬНО)
    "sha256": "ab12…",               // 64-hex содержимого       (ОБЯЗАТЕЛЬНО)
    "size_bytes": 2048,              // int                      (ОБЯЗАТЕЛЬНО)

    "executor_id": "…",              // UUID | отсутствует
    "taken_at": "2026-01-01T00:00:00+00:00",  // ISO 8601 | отсутствует
    "caption": "скол в стенке"       // строка | отсутствует
  }
}
```

- `kind` — **доменный тип медиа, едет в теле `values`**, а НЕ в HTTP-заголовке.
  `Content-Type` в этом канале всегда `application/json` (метаданные) либо
  `application/octet-stream` (байты) и типа медиа не несёт.
- `file_name` сервер **не меняет** — хранит ровно как прислал телефон.
- Привязка строго к одной сущности (карточка ИЛИ точка наблюдения).

Состав `values` формализован Pydantic-моделью **`MediaValuesIn`** (`app/field_data/schemas.py`):
обязательность полей, типы, паттерн `sha256` (`^[0-9a-f]{64}$`) и правило «ровно одна
привязка» — это схемная валидация, а не ручная проверка в сервисе.

### 3. Медиа иммутабельно: только создание

У медиа нет версий, истории и слияния (в отличие от `sampling_record`). Поэтому над
ним существует **единственная операция — создать**, а применимость определяется
**фактом наличия строки**, а не `base_version`:

- строки с таким `entity_id` нет → создание;
- строка уже есть → `rejected: already_exists` (идемпотентность настоящих ретраев и
  так ловится по `change_id`);
- правок/слияний медиа нет — менять содержимое нельзя (новое фото = новая запись
  с новым `sha256`). Исправляется только подпись, и только на десктопе.

`base_version` для медиа **не интерпретируется** — у версионной сущности он различал
бы create / edit / merge, но у иммутабельного медиа «создано» — единственное
состояние, и «есть ли строка» исчерпывает все случаи. Клиент по соглашению шлёт `0`.
Намеренно **не** вводим проверку `base_version == 0 → unknown_base` (как у карточек):
это навязало бы медиа чужую концепцию версий без практической пользы.

### 4. Байты — отдельно, по `sha256`

Сами байты заливаются **заранее** через `PUT /api/v1/sync/files/{sha256}` (ADR-0002 §2)
и перечисляются в `manifest.requires_files`. Если на момент применения пакета байт нет —
пакет отклоняется `409 missing_files`. Скачивание (десктоп/другой телефон) — обратным
`GET /api/v1/sync/files/{sha256}`.

### 5. Коды результата для медиа

В построчном ответе `push` / `package` у медиа-изменения `result` ∈
`accepted | rejected`, с причинами:

- `already_exists` — запись с таким `entity_id` уже есть;
- `invalid_media` — `values` не прошли валидацию `MediaValuesIn` (нет обязательного поля,
  негодный тип, `sha256` не 64-hex, привязка не к одной сущности). Мягкий отказ по строке,
  HTTP остаётся 200 — как и прочие ошибки отдельных изменений.

## Последствия

### Для клиента (телефон)

- Медиа слать **только** через `push`/`package` как `FieldChange entity="media"`;
  старые ручки `/field-data/media` для приёма удалены.
- В `values` обязательны `kind`, `seq_no`, `file_name`, `sha256`, `size_bytes` и ровно
  одна привязка (`sampling_record_id` **или** `observation_point_id`).
- Байты заливать до пакета через `/sync/files/{sha256}` и указывать их в
  `requires_files`.
- Медиа только создаётся (редактирование не поддерживается); `base_version` слать `0`
  по соглашению — сервер его для медиа не интерпретирует, применимость — по наличию строки.
- Обрабатывать `rejected: already_exists | invalid_media`.

### Для сервера (внутреннее, не часть клиентского контракта)

- Приём реализован в `field_data.services._apply_media` (диспетчер `apply_change`
  ветвится по `entity`); `values` валидируются `MediaValuesIn.model_validate(...)`,
  `ValidationError → rejected: invalid_media`.
- Строка `field_data.media` создаётся со `storage_path = "files/<sha256>"` и
  `upload = complete` (соглашение blob-хранилища, как у `basemap`); байты в таблице
  не дублируются.
- `sync.services._COUNT_SECTIONS["media"]` считает медиа в `field_data` по `entity`.

## Открытые вопросы

- **Удаление медиа** — по [ADR-0005](0005-deletions-tombstones.md) (нужен `deleted_at`
  у `field_data.media` + GC бинарника по ref-count).

## Ссылки

- [ADR-0001](0001-sync-contract.md) — content-addressing бинарников по `sha256`.
- [ADR-0002](0002-sync-endpoint-contracts.md) — `media` как `field_data`-сущность,
  `counts.media`, `PUT/GET /sync/files/{sha256}`, `requires_files`.
- [ADR-0005](0005-deletions-tombstones.md) — удаление медиа (томбстоун + GC).
- `app/field_data/schemas.py` — `MediaValuesIn` (состав `values`, валидация).
- `app/field_data/services.py` — `_apply_media`, `_build_media`.
- `app/field_data/models.py` — `MediaORM` (`kind`, `seq_no`, `sha256`, привязка).
- `app/field_data/router.py` — оставшаяся ручка `PATCH /field-data/media/{id}/caption`.

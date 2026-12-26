# ADR-0001: Контракт синхронизации телефон ↔ сервер

## Статус

Принято — 2026-11-14

## Контекст

Генерирует ли телефон UUID для всех сущностей: проект, контур, сеть, профили, точки, справочники, формы, карточки, маршруты, фото, исполнители? Сохраняются ли ID при повторном экспорте?

## Решение

### Два счётчика — разные задачи

- **`server_seq`** — глобальная sequence, ставится триггером `sync.touch` на всех
  синхронизируемых таблицах. Курсор отдачи: «дай строки с
  `server_seq > last_pull_seq`». Телефон его не присылает.
- **`record_version`** — версия *конкретной* полевой записи (sampling_record,
  observation_point, georoute), инкрементится приложением. Служит базой для
  трёхстороннего слияния (`base_version`) и ключом снимка в `record_history`
  (`UNIQUE(entity, entity_id, record_version)`).

Телефон хранит per-record `record_version` (как `base_version`) и одну закладку
`last_pull_seq`. Поля `server_seq`, `record_version`, `updated_at` — серверные,
телефон их не выставляет.

### Транспорт файлов

1. **Content-addressing.** Файлы адресуются по `sha256` содержимого: хеш —
   одновременно имя файла (`files/<sha256>`) и контроль целостности. Файлы
   иммутабельны, дедупликация и повторная отправка идемпотентны.
2. **HAVE/NEED.** Перед отправкой клиент спрашивает, каких файлов у сервера нет,
   и передаёт только недостающие.
3. **Мелкое — транзакцией.** JSON-записи и мелкие файлы уходят одним
   `multipart`-запросом и применяются **одной транзакцией**. Порядок разбора
   пакета (как в `sync/services.py`): структура → неизвестные исполнители →
   полевые записи → итог в `project_package.result`.
4. **Крупное — отдельно.** Подложка карты (`basemap`) и медиа из-за размера
   грузятся отдельным **resumable `PUT`** заранее, вне транзакции пакета.

### Обнаружение и доверие (LAN)

Передача по локальной сети: сервер находится через **mDNS** или **QR-код**,
авторизация — токен из QR. QR несёт **ещё и отпечаток TLS-сертификата сервера**
(pinning), чтобы телефон не подключился к поддельному серверу (mDNS подделывается).
Токен имеет срок жизни и привязан к `device_id`.

### Эндпоинты (v1)

```
POST /api/v1/sync/files/missing   { sha256: [...] } → { need: [...] }
PUT  /api/v1/sync/files/<sha256>   (resumable)            # basemap, медиа
POST /api/v1/sync/package          multipart: manifest + field_data.jsonl + мелкие файлы
                                   # одна транзакция, идемпотентно по package_id
POST /api/v1/sync/push             { device_id, changes: [{change_id, change}] }
GET  /api/v1/sync/pull?since=<seq> → { rows, next_seq, has_more }
```

### Раскладка файла-пакета (channel = file)

```
project_<id>_v1.zip
├── manifest.json            # format_version, direction, project_id, device_id, counts
├── structure.json           # contour, grid, profile, planned_point, assignment,
│                            #   form_definition, dictionary(+values), employees(+aliases)
├── field_data.jsonl         # по строке: { change_id, change: FieldChange }
└── files/<sha256>           # basemap, профили-исходники, медиа
```

## Последствия

Пять пунктов, которые обязательно закрыть в реализации:

1. **GC осиротевших блобов.** Запись блоба в ФС и коммит строки в БД —
   не одна транзакция (dual-write). Протокол: блоб заливается первым
   (temp → fsync → rename в `files/<sha256>`), затем коммитится ссылающаяся
   строка. Блобы без ссылок подчищает фоновый GC по ref-count.
2. **Порог «мелкий / крупный».** Явная граница (напр. по `size_bytes`), выше
   которой файл идёт отдельным `PUT`, а не внутри `multipart`. Медиа-фото,
   вероятно, попадают в «крупные».
3. **Resumable-заливка.** `PUT` крупных файлов должен поддерживать докачку
   (Range / already-have), т.к. LAN рвётся; целостность проверяется по `sha256`.
4. **Идемпотентность пакета.** Весь `multipart`-импорт идемпотентен по
   `package_id` (= `project_package.id`): повтор возвращает сохранённый `result`,
   не применяя данные дважды. Это дополняет `change_id` на уровне отдельных записей.
5. **Pinning сертификата.** QR содержит токен **и** отпечаток TLS-сертификата;
   токен — со сроком жизни и привязкой к `device_id`.

Прочее:

- JSON-схемы push/pull генерируются из `sync/v1/schemas.py`, схема пакета — из
  `sync/package/format_v1.py`; обе общие с Kotlin, в одиночку не меняются (§0.3).
- Несовместимое изменение API → `v2/` (старые телефоны продолжают с `v1/`);
  изменение файла-пакета → новый `format_version`, старый формат читается.
- Таблицы без `SyncedMixin` (`basemap`, `profile_upload`, `track_point`) через
  дельты **не** синхронизируются — только как файлы/части пакета.

## Ссылки

- `app/db.py` — `SyncedMixin`, список синхронизируемых таблиц, `ChangeSource`.
- `app/field_data/schemas.py` — `FieldChange`, `base_version`.
- `app/field_data/models.py` — `record_version`, `record_history`, `sync_conflict`.
- `app/sync/models.py` — `device_state`, `received_change`, `project_package`.
- `app/sync/services.py` — порядок разбора пакета, отдача по `last_pull_seq`.
- `app/sync/v1/`, `app/sync/package/format_v1.py` — заготовки контракта (TODO).

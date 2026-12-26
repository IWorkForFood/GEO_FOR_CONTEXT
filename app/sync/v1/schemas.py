"""API телефонов, версия v1 (§7). Pydantic-схемы собираются из field_data.schemas.

ВЕРСИОНИРУЕТСЯ: любое несовместимое изменение — новая папка v2/, v1/ остаётся (§7).

Контракт описан в ADR-0002 (docs/adr/0002-sync-endpoint-contracts.md); семантика
`base_version`, идемпотентность по `change_id` и курсор `last_pull_seq` — там же.
Эти модели — источник, из которого генерируется JSON-схема для Kotlin (ADR-0003).
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.db import ChangeSource
from app.field_data.schemas import FieldChange
from app.sync.package.format_v1 import ProjectStructureV1, TrackV1

# Итог применения одного изменения — совпадает с `received_change.result`.
ChangeResultKind = Literal["accepted", "merged", "rejected"]


class ErrorBody(BaseModel):
    """Тело ошибки внутри `ErrorEnvelope` (§ единый конверт ошибок, ADR-0002)."""

    model_config = ConfigDict(frozen=True)
    code: str                          # машинный код: stale_base | unknown_base | ...
    message: str                       # человекочитаемое описание
    detail: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    """Единый конверт для любого 4xx/5xx (ADR-0002, «Общие правила»)."""

    model_config = ConfigDict(frozen=True)
    error: ErrorBody


# --- 1. files/missing (HAVE/NEED) -----------------------------------------


class FilesMissingRequest(BaseModel):
    """Какие бинарники клиент собирается прислать (адресация по sha256 содержимого)."""

    model_config = ConfigDict(frozen=True)
    sha256: list[str]                  # 64-hex каждый


class FilesMissingResponse(BaseModel):
    """Подмножество `sha256`, которого у сервера ещё нет — только их и льём."""

    model_config = ConfigDict(frozen=True)
    need: list[str]


# --- 2. PUT files/{sha256} (resumable) ------------------------------------


class FileChunkAccepted(BaseModel):
    """Промежуточный ответ (HTTP 308): чанк принят, ждём продолжения."""

    model_config = ConfigDict(frozen=True)
    received: int                      # сколько байт уже получено
    next_offset: int                   # с какого смещения слать дальше


class FileStored(BaseModel):
    """Финальный ответ (HTTP 201): файл собран целиком и sha256 сошёлся."""

    model_config = ConfigDict(frozen=True)
    sha256: str
    size_bytes: int


# --- 3. POST package (импорт ZIP-пакета) ----------------------------------


class PackageManifest(BaseModel):
    """Шапка пакета (часть `manifest` в multipart; в файле-ZIP — manifest.json)."""

    model_config = ConfigDict(frozen=True)
    package_id: UUID                   # идемпотентный ключ запроса = project_package.id
    format_version: str                # поддержка сверяется с GET /api/version
    direction: Literal["import", "export"]
    project_id: UUID
    device_id: UUID
    counts: dict[str, int] = {}        # сущность → ожидаемое число строк (сверка целостности)
    requires_files: list[str] = []     # sha256, на которые ссылается пакет


class ChangeResult(BaseModel):
    """Итог применения одной полевой записи (в пакете и в push)."""

    model_config = ConfigDict(frozen=True)
    change_id: UUID
    entity_id: UUID
    result: ChangeResultKind
    new_version: int | None = None     # новый record_version (при accepted/merged)
    reason: str | None = None          # при rejected: stale_base | already_exists | ...


class PackageResponse(BaseModel):
    """Ответ импорта пакета. Идемпотентно по `package_id` (ADR-0002)."""

    model_config = ConfigDict(frozen=True)
    package_id: UUID
    status: Literal["applied", "already_applied"]
    results: list[ChangeResult] = []
    missing_files: list[str] = []      # не пусто → дослать через PUT и повторить


# --- 4. POST push (дельты телефон → сервер) -------------------------------


class OutboxChange(BaseModel):
    """Элемент пачки push: изменение + его `change_id` (идемпотентность, ADR-0004)."""

    model_config = ConfigDict(frozen=True)
    change_id: UUID                    # генерит телефон, неизменен при ретраях
    change: FieldChange


class PackageRequest(BaseModel):
    """Тело пакета после разбора multipart: шапка + структура + полевые данные (§3).

    `manifest` — часть `manifest`; `structure` — часть `structure` (нет → проект уже
    должен быть на сервере); `field_data` — часть `field_data` (JSONL из OutboxChange);
    `tracks` — часть `tracks` (JSONL из TrackV1, GPS-треки маршрутов, Этап 2).
    Мелкие файлы `file:<sha256>` разбираются в `reader` и складываются в blob-хранилище,
    в этой модели их нет — на них ссылается `manifest.requires_files`.
    """

    model_config = ConfigDict(frozen=True)
    manifest: PackageManifest
    structure: ProjectStructureV1 | None = None
    field_data: list[OutboxChange] = []
    tracks: list[TrackV1] = []


class PushRequest(BaseModel):
    """Пачка неотправленных изменений с телефона (ADR-0002 → push)."""

    model_config = ConfigDict(frozen=True)
    device_id: UUID
    changes: list[OutboxChange]


class ConflictInfo(BaseModel):
    """Пополевой конфликт при слиянии (из field_data.sync_conflict)."""

    model_config = ConfigDict(frozen=True)
    field: str | None = None
    kept: Any = None
    kept_source: ChangeSource
    lost: Any = None
    lost_source: ChangeSource


class PushResult(ChangeResult):
    """Итог push по одной записи: как ChangeResult + курсор и конфликты."""

    model_config = ConfigDict(frozen=True)
    server_seq: int | None = None      # позиция в общем потоке (двигает last_pull_seq)
    conflicts: list[ConflictInfo] = [] # только при result == "merged"


class PushResponse(BaseModel):
    """Построчный итог push. HTTP 200 даже при rejected отдельных изменений."""

    model_config = ConfigDict(frozen=True)
    results: list[PushResult] = []


# --- 5. GET pull (дельты сервер → телефон) --------------------------------


class PullRow(BaseModel):
    """Одна строка в ответе pull. Несёт server_seq + record_version + томбстоун."""

    model_config = ConfigDict(frozen=True)
    entity: str
    server_seq: int                    # двигает last_pull_seq
    record_version: int                # новый base_version на телефоне
    deleted: bool = False              # томбстоун удаления (ADR-0005)
    data: dict[str, Any] = {}          # поля записи; у медиа несёт sha256


class PullResponse(BaseModel):
    """Ответ pull: пачка изменений «после N» + новый курсор и пагинация."""

    model_config = ConfigDict(frozen=True)
    rows: list[PullRow] = []
    next_seq: int                      # куда сдвинуть last_pull_seq
    has_more: bool = False             # true → повторить с since=next_seq
    server_files: list[str] = []       # sha256 к докачке (медиа/карта)


# --- 6. POST device-projects (привязка проекта к устройству) --------------


class DeviceProjectBindRequest(BaseModel):
    """Какой проект какому устройству отдавать (строка `sync.device_project`).

    Привязку инициирует десктоп (старший геолог решает, кому доставить проект), а не
    сам телефон — поэтому `device_id` в теле, а не в заголовке `X-Device-Id`, как у pull.
    """

    model_config = ConfigDict(frozen=True)
    device_id: UUID
    project_id: UUID


class DeviceProjectBound(BaseModel):
    """Итог привязки. Идемпотентно по (device_id, project_id): повтор → `already_bound`."""

    model_config = ConfigDict(frozen=True)
    device_id: UUID
    project_id: UUID
    status: Literal["bound", "already_bound"]


# --- 7. GET projects (каталог проектов устройства) ------------------------


class DeviceProjectInfo(BaseModel):
    """Строка каталога: проект устройства + его `structure_version` для гейта ре-фетча."""

    model_config = ConfigDict(frozen=True)
    project_id: UUID
    name: str
    structure_version: int              # вырос → перекачать пакет через GET /sync/package


class DeviceProjectsResponse(BaseModel):
    """Проекты, привязанные к устройству (из `device_project`). Телефон по ним решает,
    чей `GET /sync/package` тянуть (у кого `structure_version` изменился)."""

    model_config = ConfigDict(frozen=True)
    projects: list[DeviceProjectInfo] = []

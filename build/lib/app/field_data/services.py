"""Сценарии ядра field_data (§5.1, §7): работа с ORM напрямую, управление транзакцией.

Здесь живёт ЕДИНСТВЕННЫЙ путь записи полевых данных: любое изменение увеличивает
`record_version` (иначе триггер `write_history` не положит снимок — §6.11). `sync`
вызывает `apply_change()` напрямую (порта `FieldDataIntake` больше нет): разбор пакета
за `sync`, слияние — за `field_data`.

Семантика `base_version` — как в ADR-0002 §4: `0` — создание; `== current` — чистая
правка; `< current` — трёхстороннее слияние; записи нет — отказ. Итог — `ChangeOutcome`
(сервер его транслирует в `received_change.result` и в ответ `push`). `server_seq`
проставляет триггер `sync.touch`, поэтому после `flush` строку перечитываем.

ОБЪЁМ ЭТОГО ЗАХОДА: реализованы `sampling_record` и `media` (приём фото/аудио тем же
sync-путём: метаданные во `FieldChange`, байты — заранее через `PUT /sync/files/{sha256}`).
Прочие сущности (`observation_point`, `georoute`, `track`) → `rejected: unknown_entity`.
Пересчёт `status` по форме (`card_validation`), слияние `executors` через `aliases` и
`own_filter()` — следующий заход (см. ADR-0002, §5.1).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import ColumnElement, cast, false, select, text
from sqlalchemy.dialects.postgresql import ARRAY, array
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ChangeSource
from app.field_data import merge as merge_mod
from app.field_data.models import (
    MediaKind,
    MediaORM,
    RecordHistoryORM,
    RecordStatus,
    SamplingRecordORM,
    SyncConflictORM,
    UploadStatus,
)
from app.field_data.schemas import FieldChange, MediaValuesIn

# Колонки sampling_record, которые едут верхним уровнем `FieldChange.values`; всё
# остальное из плоского набора полей — ключи JSONB-словаря `values` карточки.
_TOP_COLS = frozenset(
    {"planned_point_id", "form_definition_id", "documented_at", "status",
     "not_sampled_reason", "sample_no"}
)


@dataclass
class ChangeOutcome:
    """Итог применения одного изменения (без `change_id` — его знает слой `sync`)."""

    entity_id: UUID
    result: str                                   # accepted | merged | rejected
    new_version: int | None = None                # новый record_version (при accepted/merged)
    server_seq: int | None = None                 # позиция в потоке (двигает last_pull_seq)
    reason: str | None = None                     # при rejected: already_exists | unknown_base | ...
    conflicts: list[merge_mod.Conflict] = field(default_factory=list)
    change_id: UUID | None = None                 # проставляет sync.services


async def apply_change(session: AsyncSession, change: FieldChange) -> ChangeOutcome:
    """Применить одно полевое изменение по правилам `base_version` (ADR-0002 §4)."""
    if change.entity == "media":
        return await _apply_media(session, change)
    if change.entity != "sampling_record":
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_entity")

    row = await session.get(SamplingRecordORM, change.entity_id)
    incoming = _incoming_fields(change.values)

    # base_version = 0 — создание: записи быть не должно.
    if change.base_version == 0:
        if row is not None:
            return ChangeOutcome(change.entity_id, "rejected", reason="already_exists")
        new = _build_record(change, incoming)
        session.add(new)
        await session.flush()
        await session.refresh(new, ["server_seq", "record_version"])
        return ChangeOutcome(
            change.entity_id, "accepted", new_version=new.record_version,
            server_seq=new.server_seq,
        )

    # base_version > 0, но записи нет — это не создание (create отличается base_version=0).
    if row is None:
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_base")

    current = _row_fields(row)
    if change.base_version == row.record_version:
        base, result_kind = current, "accepted"          # чистая правка от актуальной версии
    elif change.base_version < row.record_version:
        snapshot = await _history_snapshot(session, change.entity_id, change.base_version)
        base = _snapshot_fields(snapshot) if snapshot is not None else current
        result_kind = "merged"                            # правили от устаревшей версии → слияние
    else:
        # base_version выше текущей серверной — телефон «из будущего», так не бывает.
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_base")

    merged, conflicts = merge_mod.merge(
        base, current, incoming, change.source.value, row.last_source.value
    )
    _apply_fields(row, merged)
    row.record_version += 1
    row.last_source = change.source
    await session.flush()
    await session.refresh(row, ["server_seq", "record_version"])

    for c in conflicts:
        session.add(_conflict_row(row.project_id, row.id, c))
    return ChangeOutcome(
        change.entity_id, result_kind, new_version=row.record_version,
        server_seq=row.server_seq, conflicts=conflicts,
    )


async def _history_snapshot(
    session: AsyncSession, entity_id: UUID, version: int
) -> dict[str, Any] | None:
    """Снимок записи версии `version` из record_history (база для трёхстороннего слияния)."""
    result = await session.execute(
        select(RecordHistoryORM.snapshot).where(
            RecordHistoryORM.entity == "sampling_record",
            RecordHistoryORM.entity_id == entity_id,
            RecordHistoryORM.record_version == version,
        )
    )
    return result.scalar_one_or_none()


# --- плоское представление полей (values-карточки + отдельные колонки) ---------


def _incoming_fields(values: dict[str, Any]) -> dict[str, Any]:
    """`FieldChange.values` → плоский словарь: верхний уровень + развёрнутый вложенный `values`."""
    flat = {k: v for k, v in values.items() if k != "values"}
    flat.update(values.get("values") or {})
    return flat


def _row_fields(row: SamplingRecordORM) -> dict[str, Any]:
    flat = dict(row.values or {})
    flat["status"] = row.status.value if isinstance(row.status, RecordStatus) else row.status
    if row.not_sampled_reason is not None:
        flat["not_sampled_reason"] = row.not_sampled_reason
    return flat


def _snapshot_fields(snapshot: dict[str, Any]) -> dict[str, Any]:
    flat = dict(snapshot.get("values") or {})
    if snapshot.get("status") is not None:
        flat["status"] = snapshot["status"]
    if snapshot.get("not_sampled_reason") is not None:
        flat["not_sampled_reason"] = snapshot["not_sampled_reason"]
    return flat


def _apply_fields(row: SamplingRecordORM, flat: dict[str, Any]) -> None:
    """Разложить плоский результат обратно: JSONB `values` + известные колонки."""
    row.values = {k: v for k, v in flat.items() if k not in _TOP_COLS}
    if "status" in flat:
        row.status = RecordStatus(flat["status"])
    if "not_sampled_reason" in flat:
        row.not_sampled_reason = flat["not_sampled_reason"]


def _build_record(change: FieldChange, flat: dict[str, Any]) -> SamplingRecordORM:
    """Собрать новую карточку из создающего изменения (base_version = 0)."""
    return SamplingRecordORM(
        id=change.entity_id,
        project_id=change.project_id,
        planned_point_id=UUID(str(flat["planned_point_id"])),
        form_definition_id=UUID(str(flat["form_definition_id"])),
        documented_at=datetime.fromisoformat(str(flat["documented_at"])),
        status=RecordStatus(flat.get("status", "in_progress")),
        values={k: v for k, v in flat.items() if k not in _TOP_COLS},
        last_source=change.source,
        record_version=1,
    )


# --- медиа: приём фото/аудио тем же sync-путём, что и карточки ------------------
#
# Медиа принимается через sync как `FieldChange.entity == "media"` (пакет/push), как и
# `sampling_record`. Байты заранее заливаются по `PUT /sync/files/{sha256}` в blob-
# хранилище, а их наличие гарантирует `manifest.requires_files` (иначе пакет → 409
# missing_files). Поэтому здесь сам файл не трогаем: ставим `storage_path=files/<sha256>`
# по тому же соглашению, что и подложки basemap (project/structure.py), и `upload=complete`.
# Медиа иммутабельно (см. field_data.media): поддерживается только создание (base_version=0).


def _build_media(change: FieldChange, v: MediaValuesIn) -> MediaORM:
    """Собрать запись медиа из провалидированных полей; байты уже в blob-хранилище (sha256)."""
    return MediaORM(
        id=change.entity_id,
        project_id=change.project_id,
        sampling_record_id=v.sampling_record_id,
        observation_point_id=v.observation_point_id,
        kind=MediaKind(v.kind),
        seq_no=v.seq_no,
        file_name=v.file_name,
        executor_id=v.executor_id,
        sha256=v.sha256,
        size_bytes=v.size_bytes,
        taken_at=v.taken_at,
        caption=v.caption,
        storage_path=f"files/{v.sha256}",    # соглашение blob-хранилища (как у basemap)
        upload=UploadStatus.COMPLETE,         # байты залиты заранее через /sync/files
    )


async def _apply_media(session: AsyncSession, change: FieldChange) -> ChangeOutcome:
    """Принять медиа из sync: только создание (иммутабельно). Повтор id → already_exists.

    Состав `values` валидирует `MediaValuesIn`; нарушение (нет обязательного поля, негодный
    тип/`sha256`, не одна привязка) → мягкий `rejected: invalid_media`, а не 500 — как и
    прочие ошибки отдельных изменений в push.
    """
    row = await session.get(MediaORM, change.entity_id)
    if row is not None:
        return ChangeOutcome(change.entity_id, "rejected", reason="already_exists")
    try:
        media_in = MediaValuesIn.model_validate(change.values)
    except ValidationError:
        return ChangeOutcome(change.entity_id, "rejected", reason="invalid_media")
    media = _build_media(change, media_in)
    session.add(media)
    await session.flush()
    await session.refresh(media, ["server_seq"])
    return ChangeOutcome(change.entity_id, "accepted", server_seq=media.server_seq)


# --- общие помощники правки с десктопа (records.py / georoutes.py) -------------


def own_filter(executors_col: ColumnElement, own_ids: Collection[UUID]) -> ColumnElement:
    """SQL-условие «запись своя»: массив `executors` пересекается с id пользователя (§7).

    «Свои» id берутся из `project.services.ids_of_user()` (сотрудник пользователя и его
    алиасы). Пустой набор → условие всегда ложно (геолог без привязки к исполнителю не
    видит ни одной записи). Для `Scope.ALL` (старший геолог) фильтр не применяется вовсе.
    """
    if not own_ids:
        return false()
    arr = cast(array([str(i) for i in own_ids]), ARRAY(PG_UUID(as_uuid=True)))
    return executors_col.op("&&")(arr)


async def set_actor(session: AsyncSession, user_id: UUID | None) -> None:
    """Проставить `app.user_id` на транзакцию, чтобы триггер `write_history` знал автора.

    Снимок новой версии пишет триггер (§6.11); пользователя веба он читает из
    `current_setting('app.user_id')`. Ставим локально (`is_local=true`) — значение живёт в
    пределах текущей транзакции запроса и не течёт в соседние. None → пустая строка
    (триггер сам превратит её в NULL через `NULLIF`).

    `no_autoflush` обязателен: иначе этот `SELECT` спровоцировал бы autoflush ещё не
    сброшенного роста `record_version` — UPDATE ушёл бы в БД ДО установки `app.user_id`, и
    триггер записал бы снимок без автора. Значение ставим строго перед явным `flush()`.
    """
    with session.no_autoflush:
        await session.execute(
            text("SELECT set_config('app.user_id', :uid, true)"),
            {"uid": str(user_id) if user_id is not None else ""},
        )


def _conflict_row(project_id: UUID, entity_id: UUID, c: merge_mod.Conflict) -> SyncConflictORM:
    """Conflict (чистый) → строка field_data.sync_conflict (ADR-0002 §4)."""
    return SyncConflictORM(
        project_id=project_id,
        entity="sampling_record",
        entity_id=entity_id,
        field=c.field,
        kept_value=c.kept_value,
        kept_source=ChangeSource(c.kept_source),
        lost_value=c.lost_value,
        lost_source=ChangeSource(c.lost_source),
    )

"""Сценарии ядра field_data (§5.1, §7): работа с ORM напрямую, управление транзакцией.

Здесь живёт ЕДИНСТВЕННЫЙ путь записи полевых данных: любое изменение увеличивает
`record_version` (иначе триггер `write_history` не положит снимок — §6.11). `sync`
вызывает `apply_change()` напрямую (порта `FieldDataIntake` больше нет): разбор пакета
за `sync`, слияние — за `field_data`.

Семантика `base_version` — как в ADR-0002 §4: `0` — создание (запись уже есть — слияние
с базой по истории); `== current` — чистая правка; `< current` — трёхстороннее слияние;
записи нет — отказ. Итог — `ChangeOutcome`
(сервер его транслирует в `received_change.result` и в ответ `push`). `server_seq`
проставляет триггер `sync.touch`, поэтому после `flush` строку перечитываем.

ОБЪЁМ ЭТОГО ЗАХОДА: реализованы `sampling_record` и `media` (приём фото/аудио тем же
sync-путём: метаданные во `FieldChange`, байты — заранее через `PUT /sync/files/{sha256}`).
Прочие сущности (`observation_point`, `georoute`, `track`) → `rejected: unknown_entity`.
Пересчёт `status` по форме (`card_validation`), слияние `executors` через `aliases` и
`own_filter()` — следующий заход (см. ADR-0002, §5.1).
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import ColumnElement, cast, false, func, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY, array
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ChangeSource
from app.field_data import merge as merge_mod
from app.field_data.models import (
    FactSource,
    GeorouteORM,
    MediaKind,
    MediaORM,
    ObservationPointORM,
    RecordHistoryORM,
    RecordStatus,
    RouteStatus,
    SamplingRecordORM,
    SyncConflictORM,
    UploadStatus,
)
from app.field_data.schemas import FieldChange, MediaValuesIn

# Поля `FieldChange.values`, которые едут верхним уровнем (ORM-колонки); всё остальное из
# плоского набора — ключи JSONB-словаря `values` записи. `*_TOP` — такие колонки,
# `merged_cols` спеки — из них те, что меняет слияние (см. `_apply_fields`).
_SAMPLING_TOP = frozenset(
    {"planned_point_id", "form_definition_id", "documented_at", "status",
     "not_sampled_reason", "sample_no", "executors"}
)
_ROUTE_TOP = frozenset(
    {"route_no", "route_date", "status", "weather", "goal", "conclusions", "executors",
     "started_at", "ended_at"}
)
_OBS_TOP = frozenset(
    {"georoute_id", "point_no", "form_definition_id", "documented_at", "description", "executors"}
)


@dataclass(frozen=True)
class _Entity:
    """Описание сущности field_data для общего пути приёма (`_apply_record`).

    Сущности (`sampling_record`, `georoute`, `observation_point`) применяются единым
    потоком `FieldChange` и делят логику `base_version` (ADR-0002 §4); различаются набором
    колонок, наличием JSONB-`values` и геометрии.
    """

    name: str
    orm: type
    top_cols: frozenset[str]        # поля верхнего уровня (ORM-колонки, не ключи values)
    merged_cols: frozenset[str]     # из них слияние меняет эти
    has_values: bool                # есть ли JSONB-колонка `values` (карточка/наблюдение)
    geom_attr: str | None           # колонка для координаты из map_point/`_prognoz`
    status_enum: type | None        # ENUM-тип колонки `status` (раскладка обратно)
    build: "Callable[[FieldChange, dict[str, Any]], Any]"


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
    entity = _ENTITIES.get(change.entity)
    if entity is None:
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_entity")
    return await _apply_record(session, change, entity)


def _belongs(row: Any, change: FieldChange) -> bool:
    """Запись принадлежит проекту изменения. У `observation_point` нет колонки `project_id`
    (проект — через маршрут), для таких сущностей проверка не применяется."""
    project_id = getattr(row, "project_id", None)
    return project_id is None or project_id == change.project_id


async def _apply_record(
    session: AsyncSession, change: FieldChange, entity: _Entity
) -> ChangeOutcome:
    """Общий путь приёма записи field_data (`base_version`, ADR-0002 §4) для любой сущности."""
    row = await session.get(entity.orm, change.entity_id)
    incoming = _incoming_fields(change.values)
    if entity.name == "sampling_record":
        # Только верхнеуровневый список или старый конверт телефона, не поле формы.
        incoming.pop("executors", None)
        crew = _sampling_crew(change.values)
        if crew is not None:
            incoming["executors"] = crew

    # base_version = 0 — создание либо повтор от телефона, не знающего о приёме (ZIP).
    if change.base_version == 0:
        if row is not None:
            if change.source != ChangeSource.PHONE or not _belongs(row, change):
                return ChangeOutcome(change.entity_id, "rejected", reason="already_exists")
            return await _merge_unconfirmed(session, entity, change, row, incoming)
        new = entity.build(change, incoming)
        session.add(new)
        await _apply_fact_point(session, new, incoming, entity)
        await session.flush()
        await session.refresh(new, ["server_seq", "record_version"])
        return ChangeOutcome(
            change.entity_id, "accepted", new_version=new.record_version,
            server_seq=new.server_seq,
        )

    # base_version > 0, но записи нет — это не создание (create отличается base_version=0).
    if row is None:
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_base")

    current = _row_fields(row, entity)
    if change.base_version == row.record_version:
        base, result_kind = current, "accepted"          # чистая правка от актуальной версии
    elif change.base_version < row.record_version:
        snapshot = await _history_snapshot(session, entity.name, change.entity_id, change.base_version)
        base = _snapshot_fields(snapshot, entity) if snapshot is not None else current
        result_kind = "merged"                            # правили от устаревшей версии → слияние
    else:
        # base_version выше текущей серверной — телефон «из будущего», так не бывает.
        return ChangeOutcome(change.entity_id, "rejected", reason="unknown_base")

    merged, conflicts = merge_mod.merge(
        base, current, incoming, change.source.value, row.last_source.value
    )
    _apply_fields(row, merged, entity)
    await _apply_fact_point(session, row, merged, entity, previous=current)
    row.record_version += 1
    row.last_source = change.source
    await session.flush()
    await session.refresh(row, ["server_seq", "record_version"])

    for c in conflicts:
        session.add(_conflict_row(change.project_id, row.id, c, entity.name))
    return ChangeOutcome(
        change.entity_id, result_kind, new_version=row.record_version,
        server_seq=row.server_seq, conflicts=conflicts,
    )


async def _merge_unconfirmed(
    session: AsyncSession, entity: _Entity, change: FieldChange,
    row: Any, incoming: dict[str, Any]
) -> ChangeOutcome:
    """Слить запись с `base_version = 0`, которая на сервере уже есть (ADR-0002 §4).

    Телефон не узнаёт, что его ZIP приняли, и шлёт запись как новую. Базу слияния
    восстанавливаем по истории (`merge.phone_base`). Проигравшей стороной конфликта здесь
    может быть только десктоп: свои прежние значения телефон меняет без конфликта.
    Ничего не изменилось → `accepted` без роста версии, чтобы повторные ZIP не плодили её.
    """
    history = await session.execute(
        select(RecordHistoryORM.source, RecordHistoryORM.snapshot)
        .where(
            RecordHistoryORM.entity == entity.name,
            RecordHistoryORM.entity_id == row.id,
        )
        .order_by(RecordHistoryORM.record_version)
    )
    base = merge_mod.phone_base(
        (source.value, _snapshot_fields(snapshot, entity)) for source, snapshot in history
    )
    current = _row_fields(row, entity)
    # Привязка записи (точка/маршрут, форма, номер) задаётся при создании и слиянием не меняется.
    fields = {
        k: v for k, v in incoming.items()
        if k not in entity.top_cols or k in entity.merged_cols
    }
    merged, conflicts = merge_mod.merge(
        base, current, fields, ChangeSource.PHONE.value, ChangeSource.DESKTOP.value
    )
    if merged != current:
        _apply_fields(row, merged, entity)
        await _apply_fact_point(session, row, merged, entity, previous=current)
        row.record_version += 1
        row.last_source = ChangeSource.PHONE
        await session.flush()
        await session.refresh(row, ["server_seq", "record_version"])
        for c in conflicts:
            session.add(_conflict_row(change.project_id, row.id, c, entity.name))
    else:
        # Телефон получит текущую версию, но мог не видеть правок десктопа. Пустой UPDATE
        # поднимает `server_seq` (триггер), и ближайший pull отдаст ему саму запись.
        await session.execute(
            update(entity.orm)
            .where(entity.orm.id == row.id)
            .values(record_version=row.record_version)
        )
        await session.refresh(row, ["server_seq"])
    return ChangeOutcome(
        row.id, "merged" if conflicts else "accepted", new_version=row.record_version,
        server_seq=row.server_seq, conflicts=conflicts,
    )


async def _history_snapshot(
    session: AsyncSession, entity: str, entity_id: UUID, version: int
) -> dict[str, Any] | None:
    """Снимок записи версии `version` из record_history (база для трёхстороннего слияния)."""
    result = await session.execute(
        select(RecordHistoryORM.snapshot).where(
            RecordHistoryORM.entity == entity,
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


def _row_fields(row: Any, entity: _Entity) -> dict[str, Any]:
    """Плоское представление записи для слияния: JSONB `values` (если есть) + сливаемые колонки."""
    flat = dict(getattr(row, "values", None) or {}) if entity.has_values else {}
    for col in entity.merged_cols:
        value = getattr(row, col)
        if value is not None:
            if col == "executors":
                flat[col] = [str(e) for e in value]  # как в JSON истории и пакета
            else:
                flat[col] = value.value if hasattr(value, "value") else value
    return flat


def _snapshot_fields(snapshot: dict[str, Any], entity: _Entity) -> dict[str, Any]:
    flat = dict(snapshot.get("values") or {}) if entity.has_values else {}
    for col in entity.merged_cols:
        if snapshot.get(col) is not None:
            flat[col] = snapshot[col]
    return flat


def _apply_fields(row: Any, flat: dict[str, Any], entity: _Entity) -> None:
    """Разложить плоский результат обратно: JSONB `values` (если есть) + сливаемые колонки."""
    if entity.has_values:
        row.values = {k: v for k, v in flat.items() if k not in entity.top_cols}
    for col in entity.merged_cols:
        if col in flat:
            if col == "status" and entity.status_enum is not None:
                setattr(row, col, entity.status_enum(flat[col]))
            elif col == "executors":
                row.executors = _executors(flat)
            else:
                setattr(row, col, flat[col])


# Телефон кладёт фактическую координату карточки в служебный объект `values[_prognoz]`
# (SamplingRecordWire.encode, константа DETAILS в клиенте) — это НЕ поле формы, а
# фиксированный «конверт» {longitude, latitude, altitude, accuracy, ...}. Распознаём по
# этому ключу. `map_point` — forward-compat: если клиент когда-нибудь объявит координату
# типизированным полем формы, оно имеет приоритет над служебным ключом.
_FACT_POINT_KEY = "_prognoz"


async def _map_point_field_id(
    session: AsyncSession, form_definition_id: UUID
) -> str | None:
    """id поля-геоточки (`type='map_point'`) в форме карточки; None — такого поля нет.

    Поле ищем по объявленному типу, а не по имени ключа: фактическую координату несёт
    именно оно, и выбор не зависит от того, как телефон назвал поле. Текущий клиент
    такого поля не объявляет (шлёт координату служебным ключом `_prognoz`); путь оставлен
    на случай перехода клиента на типизированное поле.
    """
    from app.project.models import FormDefinitionORM

    form = await session.get(FormDefinitionORM, form_definition_id)
    if form is None:
        return None
    for f in form.fields or []:
        if isinstance(f, dict) and f.get("type") == "map_point":
            return f.get("id")
    return None


async def _apply_fact_point(
    session: AsyncSession, row: Any, flat: dict[str, Any], entity: _Entity,
    previous: dict[str, Any] | None = None,
) -> None:
    """Спроецировать фактическую координату записи в её геометрическую колонку.

    Телефон кладёт фактическую позицию внутрь значения `values[_prognoz]`
    (`{longitude, latitude, altitude, accuracy, ...}`), а карту десктоп рисует по гео-колонке
    (`sampling_record.geom_fact` / `observation_point.geom`; ST_X/ST_Y в records._lon/_lat).
    Без проекции точка оставалась бы на плановом месте — именно поэтому перенос с телефона
    не доезжал. Носитель координаты — типизированное поле `map_point`, если оно есть, иначе
    служебный ключ `_prognoz` (как шлёт текущий клиент). Источник — `map`. У сущностей без
    геометрии (`georoute`, `geom_attr is None`) шаг пропускается. Нет данных, не объект или
    нет пары координат → ничего не трогаем.
    """
    if entity.geom_attr is None:
        return
    field_id = await _map_point_field_id(session, row.form_definition_id)
    for key in (field_id, _FACT_POINT_KEY):
        point = flat.get(key) if key else None
        if not isinstance(point, dict):
            continue
        try:
            lon, lat = float(point["longitude"]), float(point["latitude"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if -180 <= lon <= 180 and -90 <= lat <= 90:
            break
    else:
        return
    # Правка фото/экипажа не должна отменять более поздний перенос на десктопе.
    old = previous.get(key) if previous and key else None
    if not isinstance(old, dict) or any(old.get(k) != point[k] for k in ("longitude", "latitude")):
        setattr(row, entity.geom_attr, func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326))
        row.fact_source = FactSource.MAP
    altitude = point.get("altitude")
    row.altitude_m = float(altitude) if altitude is not None else None
    accuracy = point.get("accuracy")
    row.h_accuracy_m = float(accuracy) if accuracy is not None else None


def _sampling_crew(values: dict[str, Any]) -> list[str] | None:
    """UUID в виде строк, как в снимке истории. Старые ФИО не подменяем случайным ID."""
    ids = values.get("executors")
    if not isinstance(ids, list):
        details = (values.get("values") or {}).get(_FACT_POINT_KEY)
        crew = details.get("executor") if isinstance(details, dict) else None
        if not isinstance(crew, str) or not crew.strip():
            return None
        ids = crew.replace(";", ",").replace("\n", ",").split(",")
    result = []
    for value in ids:
        try:
            result.append(str(UUID(str(value).strip())))
        except ValueError:
            continue
    return list(dict.fromkeys(result)) if result or not ids else None


def _executors(flat: dict[str, Any]) -> list[UUID]:
    """`executors` из изменения → список UUID. Это alias-id (их резолвит в `employee`
    чтение через `project.executors.resolve`); на приёме храним как есть (§6.2)."""
    return [UUID(str(e)) for e in flat.get("executors") or []]


def _build_record(change: FieldChange, flat: dict[str, Any]) -> SamplingRecordORM:
    """Собрать новую карточку из создающего изменения (base_version = 0)."""
    return SamplingRecordORM(
        id=change.entity_id,
        project_id=change.project_id,
        planned_point_id=UUID(str(flat["planned_point_id"])),
        form_definition_id=UUID(str(flat["form_definition_id"])),
        documented_at=datetime.fromisoformat(str(flat["documented_at"])),
        status=RecordStatus(flat.get("status", "in_progress")),
        # not_sampled_reason — отдельная колонка (в _SAMPLING_TOP, т.е. вне values JSONB), и
        # её держит CHECK (status='not_sampled' ⇒ reason NOT NULL). Без явного переноса
        # создающая карточка not_sampled падала бы на check-constraint (IntegrityError).
        not_sampled_reason=flat.get("not_sampled_reason"),
        sample_no=flat.get("sample_no", 1),
        executors=_executors(flat),
        values={k: v for k, v in flat.items() if k not in _SAMPLING_TOP},
        last_source=change.source,
        record_version=1,
    )


def _build_georoute(change: FieldChange, flat: dict[str, Any]) -> GeorouteORM:
    """Собрать геомаршрут из создающего изменения. `route_no` генерирует телефон (UNIQUE по
    проекту), дата/исполнители — из сессии; у маршрута нет JSONB-`values` (все поля — колонки)."""
    return GeorouteORM(
        id=change.entity_id,
        project_id=change.project_id,
        device_id=change.device_id,
        route_no=str(flat["route_no"]),
        route_date=date.fromisoformat(str(flat["route_date"])),
        status=RouteStatus(flat.get("status", "processing")),
        weather=flat.get("weather"),
        goal=flat.get("goal"),
        conclusions=flat.get("conclusions"),
        executors=_executors(flat),
        last_source=change.source,
        record_version=1,
    )


def _build_observation(change: FieldChange, flat: dict[str, Any]) -> ObservationPointORM:
    """Собрать точку наблюдения маршрута. Проект — через `georoute` (своей колонки нет);
    координату в `geom` проецирует `_apply_fact_point` после сборки."""
    return ObservationPointORM(
        id=change.entity_id,
        georoute_id=UUID(str(flat["georoute_id"])),
        point_no=int(flat["point_no"]),
        form_definition_id=UUID(str(flat["form_definition_id"])),
        documented_at=datetime.fromisoformat(str(flat["documented_at"])),
        description=flat.get("description"),
        executors=_executors(flat),
        values={k: v for k, v in flat.items() if k not in _OBS_TOP},
        last_source=change.source,
        record_version=1,
    )


# Реестр сущностей field_data единого потока (apply_change → _apply_record). `media` —
# отдельным путём (`_apply_media`, иммутабельно). `georoute` без JSONB/геометрии;
# `observation_point` — как карточка (values + geom), проект через маршрут.
_ENTITIES: dict[str, _Entity] = {
    "sampling_record": _Entity(
        name="sampling_record", orm=SamplingRecordORM, top_cols=_SAMPLING_TOP,
        merged_cols=frozenset({"status", "not_sampled_reason", "executors"}), has_values=True,
        geom_attr="geom_fact", status_enum=RecordStatus, build=_build_record,
    ),
    "georoute": _Entity(
        name="georoute", orm=GeorouteORM, top_cols=_ROUTE_TOP,
        merged_cols=frozenset({"status", "weather", "goal", "conclusions"}), has_values=False,
        geom_attr=None, status_enum=RouteStatus, build=_build_georoute,
    ),
    "observation_point": _Entity(
        name="observation_point", orm=ObservationPointORM, top_cols=_OBS_TOP,
        merged_cols=frozenset({"description", "executors"}), has_values=True,
        geom_attr="geom", status_enum=None, build=_build_observation,
    ),
}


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


def _conflict_row(
    project_id: UUID, entity_id: UUID, c: merge_mod.Conflict, entity: str
) -> SyncConflictORM:
    """Conflict (чистый) → строка field_data.sync_conflict (ADR-0002 §4)."""
    return SyncConflictORM(
        project_id=project_id,
        entity=entity,
        entity_id=entity_id,
        field=c.field,
        kept_value=c.kept_value,
        kept_source=ChangeSource(c.kept_source),
        lost_value=c.lost_value,
        lost_source=ChangeSource(c.lost_source),
    )

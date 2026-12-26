"""Карточки точек опробования на десктопе (§5.3, §7): просмотр, правка, перенос точки.

Отдельный путь от `services.apply_change()` (слияние с телефона): здесь веб-пользователь
правит карточку руками. Общее правило записи сохраняется — любое изменение растит
`record_version`, иначе триггер `write_history` не положит снимок (§6.11); источник
правки — `desktop`. Автор уходит в историю через `services.set_actor()`.

Область видимости (§7): геолог — только свои карточки (его id в `executors`,
`own_filter()`), старший геолог — все (`own_ids=None`). Проверка карточки по форме —
`card_validation`; при статусе `not_sampled` обязательна причина неотбора; перенос
точки ставит `geom_fact` и `fact_source='map'`.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import DeviceORM, UserAccountORM
from app.db import ChangeSource
from app.field_data import card_validation
from app.field_data.models import (
    FactSource,
    RecordHistoryORM,
    RecordStatus,
    SamplingRecordORM,
)
from app.field_data.schemas import (
    MovePoint,
    RecordEdit,
    RecordHistoryEntryOut,
    SamplingRecordSummary,
)
from app.field_data.services import own_filter, set_actor
from app.planning.models import PlannedPointORM
from app.project import services as project_services
from app.project.forms import FormDefinition


class RecordNotFound(Exception):
    """Карточки с таким id нет (→ 404)."""


class Forbidden(Exception):
    """Карточка есть, но она не своя для геолога (область `own`, → 403)."""


class ValidationFailed(Exception):
    """Карточка не прошла проверку по форме (→ 422). Несёт список ошибок полей."""

    def __init__(self, errors: list[card_validation.FieldError]) -> None:
        self.errors = errors
        super().__init__("card validation failed")


# `own_ids`-соглашение для всех функций: None — область `all` (старший геолог, фильтра
# нет); множество — область `own` (геолог); пустое множество — не видит ничего.
_OwnIds = Collection[UUID] | None


async def list_records(
    session: AsyncSession, project_id: UUID, own_ids: _OwnIds
) -> list[SamplingRecordSummary]:
    """Карточки проекта, доступные пользователю (все либо только свои — §7)."""
    stmt = (
        select(SamplingRecordORM, PlannedPointORM.name, _lon(), _lat())
        .join(PlannedPointORM, PlannedPointORM.id == SamplingRecordORM.planned_point_id)
        .where(SamplingRecordORM.project_id == project_id)
        .order_by(SamplingRecordORM.sample_no)
    )
    if own_ids is not None:
        stmt = stmt.where(own_filter(SamplingRecordORM.executors, own_ids))
    rows = await session.execute(stmt)
    return [_summary(rec, name, lon, lat) for rec, name, lon, lat in rows]


async def get_record(
    session: AsyncSession, record_id: UUID, own_ids: _OwnIds
) -> SamplingRecordSummary:
    """Одна карточка с проверкой области видимости (чужая для геолога → Forbidden)."""
    rec = await _load(session, record_id, own_ids)
    name, lon, lat = await _extras(session, rec)
    return _summary(rec, name, lon, lat)


async def edit_record(
    session: AsyncSession,
    record_id: UUID,
    edit: RecordEdit,
    own_ids: _OwnIds,
    user_id: UUID | None,
) -> SamplingRecordSummary:
    """Правка карточки с десктопа: проверка по форме, пересчёт статуса, рост версии (§5.3).

    `values` (если прислан) заменяет поля карточки; `executors` — список исполнителей.
    Статус `not_sampled` требует причину неотбора и проверку по форме не гоняет (отбор
    невозможен — карточка может быть неполной); иначе поля проверяются
    (`card_validation.validate`) и статус выводится из `sampled_rule`
    (`sampled` → `sampled`, иначе `in_progress`). Любой исход растит `record_version`.
    """
    rec = await _load(session, record_id, own_ids)

    values = dict(edit.values) if edit.values is not None else dict(rec.values or {})
    if edit.executors is not None:
        rec.executors = list(edit.executors)

    if edit.status == "not_sampled":
        if not (edit.not_sampled_reason and edit.not_sampled_reason.strip()):
            raise ValidationFailed(
                [card_validation.FieldError("not_sampled_reason", "required",
                                            "Для статуса «отбор невозможен» нужна причина")]
            )
        rec.status = RecordStatus.NOT_SAMPLED
        rec.not_sampled_reason = edit.not_sampled_reason
    else:
        form = await _form(session, rec.form_definition_id)
        options = await project_services.form_options(session, rec.form_definition_id)
        errors = card_validation.validate(values, form, options)
        if errors:
            raise ValidationFailed(errors)
        rec.status = (
            RecordStatus.SAMPLED
            if card_validation.sampled(values, form)
            else RecordStatus.IN_PROGRESS
        )
        rec.not_sampled_reason = None

    # Форма заменяет только пользовательские поля, не привязки фото с телефона.
    if "_prognoz" in (rec.values or {}):
        values["_prognoz"] = rec.values["_prognoz"]
    rec.values = values
    await _bump(session, rec, user_id)
    name, lon, lat = await _extras(session, rec)
    return _summary(rec, name, lon, lat)


async def move_point(
    session: AsyncSession,
    record_id: UUID,
    move: MovePoint,
    own_ids: _OwnIds,
    user_id: UUID | None,
) -> SamplingRecordSummary:
    """Перенести фактическую точку на карте: новый `geom_fact`, `fact_source='map'` (§5.3).

    Руками поставленная на карте точка помечается источником `map` (в отличие от `gps` с
    телефона). Как и правка, растит `record_version` и пишется в историю от `desktop`.
    """
    rec = await _load(session, record_id, own_ids)
    rec.geom_fact = func.ST_SetSRID(func.ST_MakePoint(move.lon, move.lat), 4326)
    rec.fact_source = FactSource.MAP
    await _bump(session, rec, user_id)
    name, lon, lat = await _extras(session, rec)
    return _summary(rec, name, lon, lat)


async def history(
    session: AsyncSession, record_id: UUID, own_ids: _OwnIds
) -> list[RecordHistoryEntryOut]:
    """Версии карточки (кто/когда/что) для панели истории — свежие сверху (§6.11).

    Снимки версий пишет триггер `write_history`; здесь мы их читаем, разрешаем автора
    (логин веб-учётки или метку устройства) и считаем, какие поля изменились относительно
    предыдущей версии. Область видимости — как у чтения карточки (`_load`: 404/403).
    """
    await _load(session, record_id, own_ids)
    rows = (
        await session.execute(
            select(
                RecordHistoryORM.record_version,
                RecordHistoryORM.source,
                RecordHistoryORM.user_id,
                RecordHistoryORM.device_id,
                RecordHistoryORM.changed_at,
                RecordHistoryORM.snapshot,
            )
            .where(
                RecordHistoryORM.entity == "sampling_record",
                RecordHistoryORM.entity_id == record_id,
            )
            .order_by(RecordHistoryORM.record_version)
        )
    ).all()

    # record_history без FK (журнал переживает удаление автора) — имена добираем отдельно.
    user_ids = {r.user_id for r in rows if r.user_id is not None}
    device_ids = {r.device_id for r in rows if r.device_id is not None}
    logins = (
        dict(
            (
                await session.execute(
                    select(UserAccountORM.id, UserAccountORM.login).where(
                        UserAccountORM.id.in_(user_ids)
                    )
                )
            ).all()
        )
        if user_ids
        else {}
    )
    labels = (
        dict(
            (
                await session.execute(
                    select(DeviceORM.id, DeviceORM.label).where(DeviceORM.id.in_(device_ids))
                )
            ).all()
        )
        if device_ids
        else {}
    )

    out: list[RecordHistoryEntryOut] = []
    prev: dict | None = None
    for r in rows:
        out.append(
            RecordHistoryEntryOut(
                record_version=r.record_version,
                source=r.source,
                changed_at=r.changed_at,
                user_login=logins.get(r.user_id),
                device_label=labels.get(r.device_id),
                changed_fields=_history_changed(prev, r.snapshot),
            )
        )
        prev = r.snapshot
    out.reverse()  # свежие версии сверху
    return out


def _history_fields(snapshot: dict) -> dict:
    """Плоские поля версии: значения карточки + статус/причина (как в merge/_row_fields)."""
    flat = dict(snapshot.get("values") or {})
    for col in ("status", "not_sampled_reason", "executors"):
        if snapshot.get(col) is not None:
            flat[col] = snapshot[col]
    return flat


def _history_changed(prev: dict | None, snapshot: dict) -> list[str]:
    """Ключи, изменившиеся между версиями; первая версия — создание (пусто)."""
    if prev is None:
        return []
    before, after = _history_fields(prev), _history_fields(snapshot)
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


# --- вспомогательное -----------------------------------------------------------


async def _load(
    session: AsyncSession, record_id: UUID, own_ids: _OwnIds
) -> SamplingRecordORM:
    """Загрузить карточку и проверить область видимости (нет → NotFound, чужая → Forbidden)."""
    rec = await session.get(SamplingRecordORM, record_id)
    if rec is None:
        raise RecordNotFound(str(record_id))
    if own_ids is not None and not (set(rec.executors or []) & set(own_ids)):
        raise Forbidden(str(record_id))
    return rec


async def _bump(session: AsyncSession, rec: SamplingRecordORM, user_id: UUID | None) -> None:
    """Зафиксировать правку: источник desktop, рост версии, автор в историю, перечитать seq."""
    rec.last_source = ChangeSource.DESKTOP
    rec.record_version += 1
    await set_actor(session, user_id)
    await session.flush()
    await session.refresh(rec, ["server_seq", "record_version", "updated_at"])


async def _form(session: AsyncSession, form_id: UUID) -> FormDefinition:
    """Прочитать формат карточки из project.form_definition (валидируется Pydantic-моделью)."""
    from app.project.models import FormDefinitionORM

    orm = await session.get(FormDefinitionORM, form_id)
    return FormDefinition(
        scope=orm.scope.value if hasattr(orm.scope, "value") else orm.scope,
        version_no=orm.version_no,
        fields=orm.fields or [],
        sampled_rule=orm.sampled_rule or {"required": []},
    )


def _lon():
    return func.ST_X(SamplingRecordORM.geom_fact).label("lon")


def _lat():
    return func.ST_Y(SamplingRecordORM.geom_fact).label("lat")


async def _extras(
    session: AsyncSession, rec: SamplingRecordORM
) -> tuple[str | None, float | None, float | None]:
    """Имя проектной точки и фактические координаты (lon/lat) для summary."""
    row = (
        await session.execute(
            select(PlannedPointORM.name, _lon(), _lat())
            .join(SamplingRecordORM, SamplingRecordORM.planned_point_id == PlannedPointORM.id)
            .where(SamplingRecordORM.id == rec.id)
        )
    ).first()
    return (row[0], row[1], row[2]) if row is not None else (None, None, None)


def _summary(
    rec: SamplingRecordORM, point_name: str | None, lon: float | None, lat: float | None
) -> SamplingRecordSummary:
    return SamplingRecordSummary(
        id=rec.id,
        planned_point_id=rec.planned_point_id,
        point_name=point_name,
        sample_no=rec.sample_no,
        status=rec.status.value if hasattr(rec.status, "value") else rec.status,
        not_sampled_reason=rec.not_sampled_reason,
        executors=list(rec.executors or []),
        values=dict(rec.values or {}),
        lon=float(lon) if lon is not None else None,
        lat=float(lat) if lat is not None else None,
    )

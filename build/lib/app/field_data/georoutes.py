"""Геомаршруты и точки наблюдения на десктопе (§5, §7): правка и переходы статусов.

Правка маршрута и его точек наблюдения разрешена только в статусе `processing`
(`route_workflow.editable_in`); проверка маршрута ходит по статусам
`processing → moderation → closed` с возвратом на доработку
(`route_workflow.can_transition`). Как и карточки, любое изменение растит
`record_version` (иначе триггер `write_history` не положит снимок, §6.11) и помечается
источником `desktop`.

Область видимости (§7): геолог — только свои маршруты (его id в `executors`); точка
наблюдения наследует область своего маршрута (у неё `executors` может быть пуст).
Переиспользуем общие помощники `services.own_filter/set_actor` и ошибки
`records.Forbidden/ValidationFailed`.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ChangeSource
from app.field_data import card_validation, route_workflow
from app.field_data.models import GeorouteORM, ObservationPointORM, RouteStatus
from app.field_data.records import Forbidden, ValidationFailed
from app.field_data.schemas import (
    GeorouteView,
    ObservationEdit,
    ObservationPointSummary,
    RouteEdit,
    RouteTransition,
)
from app.field_data.services import own_filter, set_actor
from app.project import services as project_services
from app.project.forms import FormDefinition


class RouteNotFound(Exception):
    """Маршрута с таким id нет (→ 404)."""


class PointNotFound(Exception):
    """Точки наблюдения с таким id нет (→ 404)."""


class RouteNotEditable(Exception):
    """Маршрут не в статусе `processing` — править нельзя (→ 409)."""


class InvalidTransition(Exception):
    """Переход статуса недопустим из текущего (→ 409)."""


_OwnIds = Collection[UUID] | None


async def list_routes(
    session: AsyncSession, project_id: UUID, own_ids: _OwnIds
) -> list[GeorouteView]:
    """Маршруты проекта, доступные пользователю (все либо только свои — §7)."""
    stmt = (
        select(GeorouteORM)
        .where(GeorouteORM.project_id == project_id)
        .order_by(GeorouteORM.route_no)
    )
    if own_ids is not None:
        stmt = stmt.where(own_filter(GeorouteORM.executors, own_ids))
    rows = (await session.execute(stmt)).scalars()
    return [_route_view(r) for r in rows]


async def get_route(
    session: AsyncSession, route_id: UUID, own_ids: _OwnIds
) -> GeorouteView:
    """Одна шапка маршрута с проверкой области видимости."""
    return _route_view(await _load_route(session, route_id, own_ids))


async def edit_route(
    session: AsyncSession,
    route_id: UUID,
    edit: RouteEdit,
    own_ids: _OwnIds,
    user_id: UUID | None,
) -> GeorouteView:
    """Правка шапки маршрута — только в статусе `processing`; растит `record_version`."""
    route = await _load_route(session, route_id, own_ids)
    if not route_workflow.editable_in(_status(route)):
        raise RouteNotEditable(_status(route))

    if edit.route_no is not None:
        route.route_no = edit.route_no
    if edit.route_date is not None:
        route.route_date = edit.route_date
    if edit.weather is not None:
        route.weather = edit.weather
    if edit.goal is not None:
        route.goal = edit.goal
    if edit.conclusions is not None:
        route.conclusions = edit.conclusions
    if edit.executors is not None:
        route.executors = list(edit.executors)

    await _bump(session, route, user_id)
    return _route_view(route)


async def transition(
    session: AsyncSession,
    route_id: UUID,
    trans: RouteTransition,
    own_ids: _OwnIds,
    user_id: UUID | None,
) -> GeorouteView:
    """Сменить статус маршрута: submit/return/close (`route_workflow`); растит версию.

    Недопустимый из текущего статуса переход → `InvalidTransition`. Смена статуса — это
    изменение записи, поэтому `record_version` растёт и снимок уходит в историю.
    """
    route = await _load_route(session, route_id, own_ids)
    current = _status(route)
    if not route_workflow.can_transition(current, trans.action):
        raise InvalidTransition(f"{current} -/-> {trans.action}")
    route.status = RouteStatus(route_workflow.target_of(trans.action))
    await _bump(session, route, user_id)
    return _route_view(route)


async def edit_observation_point(
    session: AsyncSession,
    point_id: UUID,
    edit: ObservationEdit,
    own_ids: _OwnIds,
    user_id: UUID | None,
) -> ObservationPointSummary:
    """Правка точки наблюдения — только пока её маршрут в `processing`; растит версию.

    Область видимости наследуется от маршрута (у точки `executors` может быть пуст).
    Поля проверяются по форме точки наблюдения (`card_validation.validate`); описание
    (в т. ч. надиктованное) правится свободно.
    """
    point = await session.get(ObservationPointORM, point_id)
    if point is None:
        raise PointNotFound(str(point_id))
    route = await _load_route(session, point.georoute_id, own_ids)  # область + существование
    if not route_workflow.editable_in(_status(route)):
        raise RouteNotEditable(_status(route))

    values = dict(edit.values) if edit.values is not None else dict(point.values or {})
    if edit.values is not None:
        form = await _form(session, point.form_definition_id)
        options = await project_services.form_options(session, point.form_definition_id)
        errors = card_validation.validate(values, form, options)
        if errors:
            raise ValidationFailed(errors)
        point.values = values
    if edit.description is not None:
        point.description = edit.description
    if edit.executors is not None:
        point.executors = list(edit.executors)

    await _bump(session, point, user_id)
    lon, lat = await _coords(session, point)
    return _point_summary(point, lon, lat)


# --- вспомогательное -----------------------------------------------------------


async def _load_route(
    session: AsyncSession, route_id: UUID, own_ids: _OwnIds
) -> GeorouteORM:
    route = await session.get(GeorouteORM, route_id)
    if route is None:
        raise RouteNotFound(str(route_id))
    if own_ids is not None and not (set(route.executors or []) & set(own_ids)):
        raise Forbidden(str(route_id))
    return route


async def _bump(session: AsyncSession, row, user_id: UUID | None) -> None:
    row.last_source = ChangeSource.DESKTOP
    row.record_version += 1
    await set_actor(session, user_id)
    await session.flush()
    await session.refresh(row, ["server_seq", "record_version", "updated_at"])


def _status(route: GeorouteORM) -> str:
    return route.status.value if hasattr(route.status, "value") else route.status


async def _form(session: AsyncSession, form_id: UUID) -> FormDefinition:
    from app.project.models import FormDefinitionORM

    orm = await session.get(FormDefinitionORM, form_id)
    return FormDefinition(
        scope=orm.scope.value if hasattr(orm.scope, "value") else orm.scope,
        version_no=orm.version_no,
        fields=orm.fields or [],
        sampled_rule=orm.sampled_rule or {"required": []},
    )


async def _coords(
    session: AsyncSession, point: ObservationPointORM
) -> tuple[float | None, float | None]:
    row = (
        await session.execute(
            select(func.ST_X(ObservationPointORM.geom), func.ST_Y(ObservationPointORM.geom))
            .where(ObservationPointORM.id == point.id)
        )
    ).first()
    return (row[0], row[1]) if row is not None else (None, None)


def _route_view(route: GeorouteORM) -> GeorouteView:
    return GeorouteView(
        id=route.id,
        project_id=route.project_id,
        route_no=route.route_no,
        route_date=route.route_date,
        status=_status(route),
        weather=route.weather,
        goal=route.goal,
        conclusions=route.conclusions,
        executors=list(route.executors or []),
        record_version=route.record_version,
    )


def _point_summary(
    point: ObservationPointORM, lon: float | None, lat: float | None
) -> ObservationPointSummary:
    return ObservationPointSummary(
        id=point.id,
        georoute_id=point.georoute_id,
        point_no=point.point_no,
        description=point.description,
        executors=list(point.executors or []),
        values=dict(point.values or {}),
        lon=float(lon) if lon is not None else None,
        lat=float(lat) if lat is not None else None,
    )

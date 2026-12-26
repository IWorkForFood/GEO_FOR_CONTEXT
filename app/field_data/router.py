"""FastAPI-роутер ядра field_data (§4). Возвращает Pydantic-схемы, никогда ORM.

Логики нет — вызывает сервисы: карточки (`records`), геомаршруты и точки наблюдения
(`georoutes`), фото/аудио (`media`). Права и область (`own`/`all`) приходят зависимостью
`scoped_permission` (§7): геолог видит/правит только свои записи, старший геолог — все.
Доменные ошибки сервисов транслируются в HTTP-коды здесь.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import Access, get_current_user, scoped_permission
from app.accounts.permissions import Scope, resolve_scope
from app.accounts.schemas import UserDTO
from app.db import CommitBeforeSendRoute, get_session
from app.field_data import georoutes, media, records
from app.field_data.schemas import (
    CaptionIn,
    GeorouteView,
    MediaView,
    MovePoint,
    ObservationEdit,
    ObservationPointSummary,
    RecordEdit,
    RecordHistoryEntryOut,
    RouteEdit,
    RouteTransition,
    SamplingRecordSummary,
)
from app.project import services as project_services

router = APIRouter(prefix="/field-data", tags=["field_data"], route_class=CommitBeforeSendRoute)


async def _own_ids(
    session: AsyncSession, access: Access
) -> Collection[UUID] | None:
    """`None` для области `all` (все записи); множество «своих» id для области `own` (§7)."""
    if access.scope == Scope.ALL:
        return None
    return await project_services.ids_of_user(session, access.user.id)


def _card_invalid(exc: records.ValidationFailed) -> HTTPException:
    """ValidationFailed → 422 с машинным телом (`errors` из card_validation)."""
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        {
            "code": "card_invalid",
            "errors": [
                {"field": e.field, "code": e.code, "message": e.message} for e in exc.errors
            ],
        },
    )


# --- карточки точек опробования -----------------------------------------------


@router.get(
    "/projects/{project_id}/records",
    response_model=list[SamplingRecordSummary],
    summary="Карточки точек проекта (свои — геолог, все — старший геолог)",
)
async def list_records(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("sampling_record", "read")),
) -> list[SamplingRecordSummary]:
    return await records.list_records(session, project_id, await _own_ids(session, access))


@router.get(
    "/records/{record_id}",
    response_model=SamplingRecordSummary,
    summary="Одна карточка точки опробования",
)
async def get_record(
    record_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("sampling_record", "read")),
) -> SamplingRecordSummary:
    try:
        return await records.get_record(session, record_id, await _own_ids(session, access))
    except records.RecordNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "record_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_record"})


@router.patch(
    "/records/{record_id}",
    response_model=SamplingRecordSummary,
    summary="Правка карточки на десктопе (растит record_version)",
)
async def edit_record(
    record_id: UUID,
    body: RecordEdit,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("sampling_record", "update")),
) -> SamplingRecordSummary:
    try:
        return await records.edit_record(
            session, record_id, body, await _own_ids(session, access), access.user.id
        )
    except records.RecordNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "record_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_record"})
    except records.ValidationFailed as exc:
        raise _card_invalid(exc)


@router.post(
    "/records/{record_id}/move",
    response_model=SamplingRecordSummary,
    summary="Перенос фактической точки на карте (fact_source='map')",
)
async def move_point(
    record_id: UUID,
    body: MovePoint,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("sampling_record", "move_point")),
) -> SamplingRecordSummary:
    try:
        return await records.move_point(
            session, record_id, body, await _own_ids(session, access), access.user.id
        )
    except records.RecordNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "record_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_record"})


@router.get(
    "/records/{record_id}/history",
    response_model=list[RecordHistoryEntryOut],
    summary="История версий карточки (кто, когда, что изменил)",
)
async def record_history(
    record_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("sampling_record", "read")),
) -> list[RecordHistoryEntryOut]:
    try:
        return await records.history(session, record_id, await _own_ids(session, access))
    except records.RecordNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "record_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_record"})


# --- геомаршруты и точки наблюдения -------------------------------------------


@router.get(
    "/projects/{project_id}/georoutes",
    response_model=list[GeorouteView],
    summary="Геомаршруты проекта (свои — геолог, все — старший геолог)",
)
async def list_routes(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("georoute", "read")),
) -> list[GeorouteView]:
    return await georoutes.list_routes(session, project_id, await _own_ids(session, access))


@router.get(
    "/georoutes/{route_id}/geojson",
    summary="GeoJSON маршрута (точки наблюдения + линия пути) для карты",
)
async def route_geojson(
    route_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("georoute", "read")),
) -> dict:
    try:
        return await georoutes.route_geojson(session, route_id, await _own_ids(session, access))
    except georoutes.RouteNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "route_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_route"})


@router.patch(
    "/georoutes/{route_id}",
    response_model=GeorouteView,
    summary="Правка маршрута (только в статусе processing)",
)
async def edit_route(
    route_id: UUID,
    body: RouteEdit,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("georoute", "update")),
) -> GeorouteView:
    try:
        return await georoutes.edit_route(
            session, route_id, body, await _own_ids(session, access), access.user.id
        )
    except georoutes.RouteNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "route_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_route"})
    except georoutes.RouteNotEditable:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "route_not_editable"})


@router.patch(
    "/observation-points/{point_id}",
    response_model=ObservationPointSummary,
    summary="Правка точки наблюдения (маршрут должен быть в processing)",
)
async def edit_observation_point(
    point_id: UUID,
    body: ObservationEdit,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("georoute", "update")),
) -> ObservationPointSummary:
    try:
        return await georoutes.edit_observation_point(
            session, point_id, body, await _own_ids(session, access), access.user.id
        )
    except georoutes.PointNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "point_not_found"})
    except georoutes.RouteNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "route_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_route"})
    except georoutes.RouteNotEditable:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "route_not_editable"})
    except records.ValidationFailed as exc:
        raise _card_invalid(exc)


@router.post(
    "/georoutes/{route_id}/transition",
    response_model=GeorouteView,
    summary="Смена статуса маршрута: submit / return / close",
)
async def transition_route(
    route_id: UUID,
    body: RouteTransition,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> GeorouteView:
    """Право проверяется по самому действию (`submit`/`return`/`close` — отдельные `action`
    бизнес-элемента `georoute`): геолог может `submit` своих, закрытие/возврат — у старшего."""
    scope = await resolve_scope(session, user, "georoute", body.action)
    if scope is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "forbidden", "action": body.action})
    own_ids = None if scope == Scope.ALL else await project_services.ids_of_user(session, user.id)
    try:
        return await georoutes.transition(session, route_id, body, own_ids, user.id)
    except georoutes.RouteNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "route_not_found"})
    except records.Forbidden:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_own_route"})
    except georoutes.InvalidTransition:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "invalid_transition"})


# --- фото и аудио -------------------------------------------------------------
#
# Медиа приходит с телефона ЧЕРЕЗ SYNC (`FieldChange entity="media"` + байты по
# `PUT /api/v1/sync/files/{sha256}`), а не отдельными ручками приёма — см.
# `field_data.services._apply_media`. На десктопе остаётся только правка подписи:
# отдельного бизнес-элемента прав для медиа в схеме нет, поэтому достаточно
# аутентификации (`get_current_user`).


@router.patch(
    "/media/{media_id}/caption",
    response_model=MediaView,
    summary="Подпись к фото/аудио",
)
async def set_media_caption(
    media_id: UUID,
    body: CaptionIn,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> MediaView:
    try:
        return await media.set_caption(session, media_id, body.caption)
    except media.MediaNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "media_not_found"})

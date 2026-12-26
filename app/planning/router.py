"""FastAPI-роутер модуля planning (§4). Логики нет — вызывает `services`."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import CommitBeforeSendRoute, get_session
from app.planning import services as planning_services
from app.planning.schemas import PlannedPointEdit, PlannedPointView

router = APIRouter(prefix="/planning", tags=["planning"], route_class=CommitBeforeSendRoute)

# TODO (next pass): контур, сеть, профили, назначения, треки; правка grid/contour/profile.


@router.get(
    "/projects/{project_id}/planned-points",
    response_model=list[PlannedPointView],
    summary="Проектные точки проекта (для экрана просмотра)",
)
async def list_points(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[PlannedPointView]:
    rows = await planning_services.list_planned_points(session, project_id)
    return [
        PlannedPointView(id=p.id, name=p.name, profile_no=p.profile_no, picket_no=p.picket_no)
        for p in rows
    ]


@router.get(
    "/projects/{project_id}/geojson",
    summary="GeoJSON проекта (контур + точки) для карты",
)
async def project_geojson(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> dict:
    """FeatureCollection: контур(ы) и проектные точки с геометрией (для MapLibre на экране проекта)."""
    return await planning_services.project_geojson(session, project_id)


@router.patch(
    "/planned-points/{point_id}",
    response_model=PlannedPointView,
    summary="Правка проектной точки (name и/или перенос по координатам)",
)
async def edit_planned_point(
    point_id: UUID,
    body: PlannedPointEdit,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> PlannedPointView:
    """Частичная правка проектной точки на десктопе. Нет точки / удалена → `404`."""
    point = await planning_services.update_planned_point(session, point_id, body.model_dump())
    if point is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "planned_point_not_found"})
    return PlannedPointView(
        id=point.id, name=point.name, profile_no=point.profile_no, picket_no=point.picket_no
    )

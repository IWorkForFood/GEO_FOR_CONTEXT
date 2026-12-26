"""FastAPI-роутер модуля project (§4). Логики нет — вызывает `services`/`structure`."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import get_session
from app.project import services as project_services
from app.project.schemas import (
    DesktopProjectStructure,
    EmployeeAdded,
    EmployeeIn,
    ProjectCreated,
    ProjectEdit,
    ProjectHeader,
    ProjectOverview,
)
from app.project.structure import create_project_structure, list_projects_overview
from uuid import UUID

router = APIRouter(prefix="/projects", tags=["project"])

# TODO (next pass): карточка одного проекта, справочники, список/исключение/подтверждение
# исполнителей; проверка edit_code при правке.


@router.get(
    "",
    response_model=list[ProjectOverview],
    summary="Список всех проектов с их сущностями",
)
async def list_projects(
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[ProjectOverview]:
    """Все проекты сервера: шапка каждого + плоский список входящих сущностей
    (`entity` + `entity_id`): формы карточек, справочники, исполнители (модуль project)
    и контуры, сеть, профили, точки, подложки, треки (модуль planning).

    Сущности planning читаются через порт `app.state.planning_sink` (DIP) — project не
    импортирует planning. Оркестрация — `project/structure.py`.
    """
    return await list_projects_overview(session, request.app.state.planning_sink)


@router.post(
    "",
    response_model=ProjectCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Создать проект с десктопа (публикация целиком)",
)
async def create_project(
    body: DesktopProjectStructure,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> ProjectCreated:
    """Публикует собранный на десктопе проект: шапка + поля карточки + контуры + подложки +
    сеть/профили/проектные точки, одной транзакцией (`created_on=desktop`). Сеть/профили/точки
    собираются на десктопе заранее и публикуются вместе со структурой (FK-цепочка
    `planned_point → profile → grid → contour`).

    Крупные тайлы подложек заливаются заранее (`PUT /sync/files/{sha256}`); недостающие →
    `409 missing_files`. Повторный `project.id` → `409 project_exists`. `edit_code`
    (право редактировать) сохраняется хешем. Оркестрация — `project/structure.py`,
    реализация planning подставляется из `app.state.planning_sink` (DIP).
    """
    if await project_services.project_exists(session, body.project.id):
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "project_exists"})

    # Тайлы подложек должны быть уже в blob-хранилище (app.state.blobs — инфраструктура,
    # ставится в main.py; читаем без импорта модуля sync, чтобы project не зависел от sync).
    blobs = request.app.state.blobs
    missing = [bm.sha256 for bm in body.basemaps if not blobs.has(bm.sha256)]
    if missing:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "missing_files", "missing_files": missing}
        )

    await create_project_structure(session, body, request.app.state.planning_sink)
    return ProjectCreated(project_id=body.project.id)


@router.patch(
    "/{project_id}",
    response_model=ProjectHeader,
    summary="Правка шапки проекта (name/site_name)",
)
async def edit_project(
    project_id: UUID,
    body: ProjectEdit,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> ProjectHeader:
    """Частичная правка шапки проекта на десктопе. Неизвестный `project_id` → `404`."""
    project = await project_services.update_project(session, project_id, body.model_dump())
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "project_not_found"})
    return ProjectHeader(id=project.id, name=project.name, site_name=project.site_name)


@router.post(
    "/{project_id}/employees",
    response_model=EmployeeAdded,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить исполнителя на проект",
)
async def add_employee(
    project_id: UUID,
    body: EmployeeIn,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> EmployeeAdded:
    """Добавить исполнителя на проект: нового (`full_name`) в общий список сервера или
    существующего (`employee_id`). Неизвестный `project_id` → `404 project_not_found`;
    неизвестный `employee_id` → `404 employee_not_found`. Повторное добавление
    идемпотентно (ранее исключённый возвращается в проект)."""
    if not await project_services.project_exists(session, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "project_not_found"})
    employee_id = await project_services.add_employee(
        session,
        project_id,
        full_name=body.full_name,
        position=body.position,
        employee_id=body.employee_id,
    )
    if employee_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "employee_not_found"})
    return EmployeeAdded(employee_id=employee_id)

"""FastAPI-роутер модуля project (§4). Логики нет — вызывает `services`/`structure`."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import Access, get_current_user, scoped_permission
from app.accounts.permissions import Scope
from app.accounts.schemas import UserDTO
from app.db import CommitBeforeSendRoute, get_session
from app.project import resolution
from app.project import services as project_services
from app.project.schemas import (
    CardFieldView,
    DesktopProjectStructure,
    EmployeeAdded,
    EmployeeCreate,
    EmployeeIn,
    EmployeeMerge,
    EmployeeOut,
    EmployeeResolved,
    EmployeeUserLink,
    PendingEmployeeOut,
    ProjectCreated,
    ProjectEdit,
    ProjectHeader,
    ProjectOverview,
)
from app.project.structure import (
    InvalidContourGeometry,
    create_project_structure,
    list_projects_overview,
)
from uuid import UUID

router = APIRouter(prefix="/projects", tags=["project"], route_class=CommitBeforeSendRoute)

# Общий реестр исполнителей (вне проекта): создаются здесь, проекты выбирают из него по
# employee_id (POST /projects/{id}/employees). Отдельный префикс — это глобальный ресурс.
employees_router = APIRouter(
    prefix="/employees", tags=["project"], route_class=CommitBeforeSendRoute
)


@employees_router.get(
    "",
    response_model=list[EmployeeOut],
    summary="Общий список исполнителей (реестр сервера)",
)
async def list_all_employees(
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[EmployeeOut]:
    """Все исполнители сервера (реестр), из которого проекты выбирают по `employee_id`.
    `projects` — только проекты, доступные пользователю."""
    rows = await project_services.list_all_employees(session)
    projects = await resolution.projects_of_employees(
        session, user, request.app.state.device_projects, [r.id for r in rows]
    )
    return [
        EmployeeOut(
            id=r.id,
            full_name=r.full_name,
            position=r.position,
            status=r.status,
            user_id=r.user_id,
            projects=projects.get(r.id, []),
        )
        for r in rows
    ]


@employees_router.get(
    "/pending",
    response_model=list[PendingEmployeeOut],
    summary="Исполнители с телефонов, ждущие решения",
)
async def list_pending_employees(
    request: Request,
    project_id: UUID | None = None,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[PendingEmployeeOut]:
    """Кого ещё не подтвердили и не объединили (`project_id` — только в этом проекте)."""
    return await resolution.list_pending(
        session, user, request.app.state.device_projects, project_id
    )


_RESOLVE_ERRORS = {
    403: {"description": "resolve_forbidden — решение за старшим геологом"},
    404: {"description": "employee_not_found / target_not_found"},
    409: {"description": "already_resolved / target_pending / user_conflict"},
}


@employees_router.post(
    "/{employee_id}/confirm",
    response_model=EmployeeResolved,
    summary="Разбор исполнителя с телефона: создать нового",
    responses=_RESOLVE_ERRORS,
)
async def confirm_employee(
    employee_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> EmployeeResolved:
    """Подтвердить pending-исполнителя как самостоятельного."""
    try:
        resolved = await resolution.confirm(
            session, user, request.app.state.device_projects, employee_id
        )
    except resolution.ResolveRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return EmployeeResolved(employee_id=resolved)


@employees_router.post(
    "/{employee_id}/merge",
    response_model=EmployeeResolved,
    summary="Разбор исполнителя с телефона: объединить с имеющимся",
    responses=_RESOLVE_ERRORS,
)
async def merge_employee(
    employee_id: UUID,
    body: EmployeeMerge,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> EmployeeResolved:
    """Объединить pending-исполнителя с `target_id`: его id, alias, проекты и записи
    переходят к выбранному. `422 same_employee` — сам с собой."""
    try:
        resolved = await resolution.merge(
            session, user, request.app.state.device_projects, employee_id, body.target_id
        )
    except resolution.ResolveRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return EmployeeResolved(employee_id=resolved)


@employees_router.put(
    "/{employee_id}/user",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Привязать исполнителя к веб-учётке геолога",
)
async def link_employee_user(
    employee_id: UUID,
    body: EmployeeUserLink,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("employee", "update")),
) -> None:
    """Привязать исполнителя к пользователю-геологу (`employee.user_id`), связь 1:1.

    Геолог затем видит проекты, где этот исполнитель числится. Доступно тому, у кого есть
    `employee:update` (старший геолог). Неизвестный `employee_id` → `404`.
    """
    if not await project_services.set_employee_user(session, employee_id, body.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "employee_not_found"})


@employees_router.delete(
    "/{employee_id}/user",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Снять привязку исполнителя к веб-учётке",
)
async def unlink_employee_user(
    employee_id: UUID,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("employee", "update")),
) -> None:
    """Снять привязку исполнителя к геологу. Доступно `employee:update`. Неизвестный id → `404`."""
    if not await project_services.clear_employee_user(session, employee_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "employee_not_found"})


@employees_router.post(
    "",
    response_model=EmployeeAdded,
    status_code=status.HTTP_201_CREATED,
    summary="Создать исполнителя в общем реестре",
)
async def create_employee(
    body: EmployeeCreate,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> EmployeeAdded:
    """Завести нового исполнителя в общий реестр (без привязки к проекту)."""
    employee_id = await project_services.create_employee(
        session, full_name=body.full_name, position=body.position
    )
    return EmployeeAdded(employee_id=employee_id)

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
    access: Access = Depends(scoped_permission("project", "read")),
) -> list[ProjectOverview]:
    """Проекты сервера: шапка каждого + плоский список входящих сущностей
    (`entity` + `entity_id`): формы карточек, справочники, исполнители (модуль project)
    и контуры, сеть, профили, точки, подложки, треки (модуль planning).

    Область зависит от роли (§7): `project:read=all` (старший геолог) — все проекты;
    `own` (геолог) — только проекты, где числится привязанный к нему исполнитель
    (`employee.user_id`). Сущности planning читаются через порт `app.state.planning_sink`
    (DIP) — project не импортирует planning. Оркестрация — `project/structure.py`.
    """
    only_ids = (
        None
        if access.scope == Scope.ALL
        else await project_services.visible_project_ids_for_user(session, access.user.id)
    )
    return await list_projects_overview(
        session, request.app.state.planning_sink, only_project_ids=only_ids
    )


@router.post(
    "",
    response_model=ProjectCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Создать проект с десктопа (публикация целиком)",
)
async def create_project(
    body: DesktopProjectStructure,
    request: Request,
    repair_geometry: bool = False,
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

    Геометрия контуров проверяется до вставки: самопересекающийся/невалидный контур →
    `422 contour_invalid` с перечнем `invalid_contours` (вместо `500` от CHECK в БД).
    По явному согласию пользователя `?repair_geometry=true` такие контуры чинятся
    (`MakeValid`) и проект создаётся.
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

    try:
        await create_project_structure(
            session, body, request.app.state.planning_sink, repair_geometry=repair_geometry
        )
    except InvalidContourGeometry as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {
                "code": "contour_invalid",
                "invalid_contours": [
                    {"contour_id": str(cid), "reason": reason} for cid, reason in exc.invalid
                ],
            },
        )
    # Коммит до отправки ответа обеспечивает `CommitBeforeSendRoute` (route_class роутера):
    # иначе teardown `get_session` фиксирует уже после ответа, и немедленный рефетч клиента
    # (переход на экран созданного проекта) не увидел бы его → «Проект не найден».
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


@router.get(
    "/{project_id}/employees",
    response_model=list[EmployeeOut],
    summary="Исполнители проекта (действующие связи)",
)
async def list_employees(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[EmployeeOut]:
    """Действующие исполнители проекта (`project_employee` без `removed_at`) с ФИО,
    должностью, статусом и alias телефонов. Неизвестный `project_id` → `404 project_not_found`."""
    if not await project_services.project_exists(session, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "project_not_found"})
    rows = await project_services.list_project_employees(session, project_id)
    aliases = await project_services.aliases_of(session, [r.id for r in rows])
    return [
        EmployeeOut(
            id=r.id,
            full_name=r.full_name,
            position=r.position,
            status=r.status,
            alias_ids=[a.alias_id for a in aliases.get(r.id, [])],
        )
        for r in rows
    ]


@router.get(
    "/{project_id}/card-form",
    response_model=list[CardFieldView],
    summary="Поля формы карточки опробования (для подписи значений)",
)
async def card_form(
    project_id: UUID,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> list[CardFieldView]:
    """Поля формы опробования или наблюдения (последняя версия): id, подпись, тип, варианты.
    Десктоп показывает ими значения карточки. Нет проекта/формы → пустой список."""
    rows = await project_services.sampling_form_fields(session, project_id)
    out: list[CardFieldView] = []
    for f in rows:
        fid = f.get("id") or f.get("key")
        if not fid:
            continue
        out.append(
            CardFieldView(
                id=str(fid),
                name=str(f.get("name") or f.get("label") or fid),
                type=str(f.get("type") or "text"),
                options=[str(o) for o in (f.get("options") or [])],
            )
        )
    return out


@router.post(
    "/{project_id}/employees",
    response_model=EmployeeAdded,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить исполнителя на проект",
    responses={
        403: {"description": "add_forbidden — добавить может старший геолог"},
        404: {"description": "project_not_found / employee_not_found"},
    },
)
async def add_employee(
    project_id: UUID,
    body: EmployeeIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: UserDTO = Depends(get_current_user),
) -> EmployeeAdded:
    """Добавить исполнителя на проект: нового (`full_name`) в общий список сервера или
    существующего (`employee_id`). Неизвестный `project_id` → `404 project_not_found`;
    неизвестный `employee_id` → `404 employee_not_found`. Повторное добавление
    идемпотентно (ранее исключённый возвращается в проект).

    Геолог добавляет только в доступный ему проект, а существующего — только если вправе
    его объединять (все проекты исполнителя хранились на его телефонах); иначе
    `403 add_forbidden`."""
    if not await project_services.project_exists(session, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "project_not_found"})
    try:
        employee_id = await resolution.add_to_project(
            session,
            user,
            request.app.state.device_projects,
            project_id,
            full_name=body.full_name,
            position=body.position,
            employee_id=body.employee_id,
        )
    except resolution.ResolveRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    if employee_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "employee_not_found"})
    return EmployeeAdded(employee_id=employee_id)

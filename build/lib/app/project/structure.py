"""Оркестрация «задания проекта» через порт `PlanningSink` (Вариант A): запись и обзор.

Высокоуровневая политика: собрать проект + поля карточки (свой домен, напрямую) и
контуры + подложки (домен planning — через порт `PlanningSink`, НЕ импортируя planning);
а также свести обзор проектов из своих сущностей и сущностей planning. Конкретную
реализацию порта подставляет `main.py` (`app.state.planning_sink`). Запись идёт в одной
транзакции запроса (коммит в `get_session`).

`project_id` в дочерние секции проставляется здесь из `project.id` (клиент его не дублирует).
Код редактирования (`edit_code`) хешируется argon2 и ложится в `edit_code_hash`; проверка
кода появится вместе с флоу редактирования проекта (сейчас только устанавливаем).
"""

from __future__ import annotations

from app.accounts.security import hash_password
from app.db import ChangeSource
from app.project import services as project_services
from app.project.ports import PlanningSink
from app.project.schemas import (
    DesktopProjectStructure,
    ProjectEntity,
    ProjectOverview,
)
from sqlalchemy.ext.asyncio import AsyncSession


async def create_project_structure(
    session: AsyncSession, body: DesktopProjectStructure, planning: PlanningSink
) -> None:
    """Применить структуру проекта: project + forms (свой домен) + contours + basemaps (порт)."""
    project_id = body.project.id

    project_data = body.project.model_dump()
    project_data["created_on"] = ChangeSource.DESKTOP.value
    if body.project.edit_code:
        project_data["edit_code_hash"] = hash_password(body.project.edit_code)
    await project_services.create_project(session, project_data)
    await session.flush()  # проект материализуем до детей (FK)

    for form in body.form_definitions:
        await project_services.create_form_definition(
            session, {**form.model_dump(), "project_id": project_id}
        )
    for contour in body.contours:
        await planning.create_contour(
            session, {**contour.model_dump(), "project_id": project_id}
        )
    for basemap in body.basemaps:
        await planning.create_basemap(
            session,
            {
                **basemap.model_dump(),
                "project_id": project_id,
                "storage_path": f"files/{basemap.sha256}",  # путь-соглашение блоба
            },
        )

    # Сеть/профили/точки: FK-цепочка planned_point → profile → grid → contour, а
    # relationship() между мэпперами нет — unit of work порядок вставок не выведет.
    # Поэтому flush после каждого уровня: родитель материализуется до детей (как в
    # sync._apply_structure). Контуры созданы выше — их тоже фиксируем перед сетью.
    if body.grids or body.profiles or body.planned_points:
        await session.flush()
    for grid in body.grids:
        await planning.create_grid(session, {**grid.model_dump(), "project_id": project_id})
    if body.profiles or body.planned_points:
        await session.flush()
    for profile in body.profiles:
        await planning.create_profile(session, {**profile.model_dump(), "project_id": project_id})
    if body.planned_points:
        await session.flush()
    for point in body.planned_points:
        await planning.create_planned_point(
            session, {**point.model_dump(), "project_id": project_id}
        )


async def list_projects_overview(
    session: AsyncSession, planning: PlanningSink
) -> list[ProjectOverview]:
    """Обзор всех проектов: шапка + плоский список сущностей (свои + planning через порт).

    Свои сущности (формы, справочники, исполнители) берём из project.services напрямую;
    planning (контуры, сеть, профили, точки, подложки, треки) — через `PlanningSink`,
    чтобы project не зависел от planning. Собираем батчем (один набор id на оба источника).
    """
    projects = await project_services.list_projects(session)
    project_ids = [p.id for p in projects]

    own = await project_services.list_own_entities(session, project_ids)
    external = await planning.list_project_entities(session, project_ids)

    return [
        ProjectOverview(
            id=p.id,
            name=p.name,
            mode=p.mode,
            site_name=p.site_name,
            crs=p.crs,
            created_on=p.created_on,
            created_at=p.created_at,
            entities=[
                ProjectEntity(type=t, id=i) for t, i in (*own[p.id], *external[p.id])
            ],
        )
        for p in projects
    ]

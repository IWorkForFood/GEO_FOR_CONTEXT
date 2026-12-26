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

from uuid import UUID

from app import geo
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


class InvalidContourGeometry(Exception):
    """Один или несколько контуров невалидны (самопересечение и т. п.) и не чинились.

    Несёт список `(contour_id, причина)` — роутер переводит это в понятный `422`
    вместо `500` от CHECK-ограничения БД. Починка выполняется только по явному
    согласию пользователя (`repair_geometry=True`), поэтому без него — отказ.
    """

    def __init__(self, invalid: list[tuple[UUID, str]]) -> None:
        self.invalid = invalid
        super().__init__(f"невалидная геометрия контуров: {[str(cid) for cid, _ in invalid]}")


def _prepare_contours(
    body: DesktopProjectStructure, project_id: UUID, *, repair_geometry: bool
) -> list[dict]:
    """Проверить (и по согласию починить) геометрию контуров ДО вставки.

    Невалидный контур нарушил бы `CHECK (ST_IsValid(geom))` на `planning.contour`
    и дал бы `500`. Поэтому проверяем тем же движком (GEOS) заранее: при
    `repair_geometry` — чиним `MakeValid`'ом, иначе собираем все невалидные и
    поднимаем `InvalidContourGeometry` (→ 422), не трогая БД.
    """
    payloads: list[dict] = []
    invalid: list[tuple[UUID, str]] = []
    for contour in body.contours:
        data = {**contour.model_dump(), "project_id": project_id}
        reason = geo.invalid_reason(data["geom"])
        if reason is not None:
            if repair_geometry:
                try:
                    data["geom"] = geo.repair_to_multipolygon(data["geom"])
                except geo.GeometryRepairError as exc:
                    invalid.append((contour.id, f"не удалось исправить: {exc}"))
            else:
                invalid.append((contour.id, reason))
        payloads.append(data)
    if invalid:
        raise InvalidContourGeometry(invalid)
    return payloads


async def create_project_structure(
    session: AsyncSession,
    body: DesktopProjectStructure,
    planning: PlanningSink,
    *,
    repair_geometry: bool = False,
) -> None:
    """Применить структуру проекта: project + forms (свой домен) + contours + basemaps (порт).

    Геометрию контуров проверяем до любой вставки (`_prepare_contours`): невалидный
    контур либо чинится по согласию пользователя (`repair_geometry`), либо даёт
    `InvalidContourGeometry` — так БД не ловит `CHECK`-ошибку и клиент получает `422`.
    """
    project_id = body.project.id

    # Fail-fast по геометрии: до вставки проекта и детей (транзакция остаётся чистой).
    contour_payloads = _prepare_contours(body, project_id, repair_geometry=repair_geometry)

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
    for contour_data in contour_payloads:
        await planning.create_contour(session, contour_data)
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
    session: AsyncSession,
    planning: PlanningSink,
    only_project_ids: set[UUID] | None = None,
) -> list[ProjectOverview]:
    """Обзор проектов: шапка + плоский список сущностей (свои + planning через порт).

    Свои сущности (формы, справочники, исполнители) берём из project.services напрямую;
    planning (контуры, сеть, профили, точки, подложки, треки) — через `PlanningSink`,
    чтобы project не зависел от planning. Собираем батчем (один набор id на оба источника).
    `only_project_ids` сужает обзор до видимых пользователю проектов (`None` — все).
    """
    projects = await project_services.list_projects(session, only_ids=only_project_ids)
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

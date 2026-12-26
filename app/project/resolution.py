"""Разбор исполнителей, пришедших с телефона (`pending`): «создать нового» или «объединить».

Объединение: строка pending удаляется, а её id и все её alias становятся alias выбранного
исполнителя. Полевые данные и их история не переписываются: ID из `executors` читается через
`employee_alias` (schema_v4.sql). Поэтому же повторный приём по любому прежнему ID находит
выбранного человека (`services.sync_executor`).

Права (§7): область `all` — любые исполнители; `own` — только если ВСЕ проекты каждого из
участников решения хранились на устройствах пользователя (`accounts.services.devices_of_user`).
То же право нужно, чтобы добавить существующего исполнителя в проект (`add_to_project`): иначе
добавлением в свой проект можно было бы получить право на объединение с ним.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts import services as accounts_services
from app.accounts.models import LoginQrORM
from app.accounts.permissions import Scope, resolve_scope
from app.accounts.schemas import UserDTO
from app.platform import audit
from app.project import services as project_services
from app.project.executors import same_name
from app.project.models import (
    EmployeeAliasORM,
    EmployeeORM,
    EmployeeStatus,
    ProjectEmployeeORM,
    ProjectORM,
)
from app.project.ports import DeviceProjects
from app.project.schemas import PendingEmployeeOut, PendingEmployeeProject

# Действия бизнес-элемента `employee`: «добавить как нового» и «заменить существующим».
_CONFIRM = "create"
_MERGE = "map"

_NO_RIGHT = "У вашей роли нет права разбирать исполнителей."
_NO_DEVICE = (
    "Решение за старшим геологом: за вашей учётной записью не закреплён ни один телефон."
)
_FOREIGN_PROJECT = (
    "Решение за старшим геологом: исполнитель относится не только к проектам, "
    "которые хранились на вашем телефоне."
)
_ADD_NO_RIGHT = "У вашей роли нет права добавлять исполнителей."
_ADD_FOREIGN_PROJECT = (
    "Добавить исполнителя в этот проект может старший геолог: проект вам недоступен."
)
_ADD_FOREIGN_PERSON = (
    "Этого исполнителя может добавить старший геолог: вам доступны только исполнители, "
    "все проекты которых хранились на закреплённом за вами телефоне."
)


class ResolveRejected(Exception):
    """Решение не принято: HTTP-код + машинный код и текст для пользователя."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.detail = {"code": code, "message": message}
        super().__init__(code)


async def list_pending(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    project_id: UUID | None = None,
) -> list[PendingEmployeeOut]:
    """Исполнители, ждущие решения, с подсказкой однофамильцев и доступностью решения.

    Геолог (`project:read = own`) видит только пришедших в его проекты. `project_id` — лишь
    участники этого проекта.
    """
    pending = (
        await session.scalars(
            select(EmployeeORM)
            .where(EmployeeORM.status == EmployeeStatus.PENDING)
            .order_by(EmployeeORM.created_at, EmployeeORM.id)
        )
    ).all()
    if not pending:
        return []

    confirm_scope = await _resolve_scope(session, user, _CONFIRM)
    merge_scope = await _resolve_scope(session, user, _MERGE)
    devices, stored = await _own_projects(session, user, device_projects)
    visible = await _visible_projects(session, user, stored)
    links = await _project_links(session, [e.id for e in pending])

    confirmed = [
        (row.id, row.full_name)
        for row in await session.execute(
            select(EmployeeORM.id, EmployeeORM.full_name)
            .where(EmployeeORM.status == EmployeeStatus.CONFIRMED)
            .order_by(EmployeeORM.full_name)
        )
    ]

    result: list[PendingEmployeeOut] = []
    for employee in pending:
        own_links = links.get(employee.id, [])
        shown = _shown_projects(own_links, visible)
        if project_id is not None and project_id not in {p.id for p in shown}:
            continue
        if visible is not None and not shown:
            continue
        refusal = _own_refusal(devices, stored, [{pid for pid, _, _ in own_links}])
        reasons = {
            scope: _NO_RIGHT if scope is None else refusal if scope == Scope.OWN else None
            for scope in (confirm_scope, merge_scope)
        }
        result.append(
            PendingEmployeeOut(
                id=employee.id,
                full_name=employee.full_name,
                position=employee.position,
                projects=shown,
                same_name_ids=same_name(employee.full_name, confirmed),
                can_confirm=reasons[confirm_scope] is None,
                can_merge=reasons[merge_scope] is None,
                reason=reasons[merge_scope] or reasons[confirm_scope],
            )
        )
    return result


async def projects_of_employees(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    employee_ids: Sequence[UUID],
) -> dict[UUID, list[PendingEmployeeProject]]:
    """Действующие проекты исполнителей, чтобы различать тёзок. Только доступные `user`."""
    _, stored = await _own_projects(session, user, device_projects)
    visible = await _visible_projects(session, user, stored)
    links = await _project_links(session, employee_ids)
    return {i: _shown_projects(own_links, visible) for i, own_links in links.items()}


async def confirm(
    session: AsyncSession, user: UserDTO, device_projects: DeviceProjects, employee_id: UUID
) -> UUID:
    """«Создать нового»: pending остаётся в реестре самостоятельным исполнителем."""
    await project_services.lock_executor_sync(session)
    employee = await _load_pending(session, employee_id)
    await _require(session, user, device_projects, _CONFIRM, [employee_id])
    employee.status = EmployeeStatus.CONFIRMED
    await audit.record(
        session, "employee_confirmed", "employee", employee_id, user_id=user.id,
        new={"full_name": employee.full_name},
    )
    await session.flush()
    return employee_id


async def merge(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    employee_id: UUID,
    target_id: UUID,
) -> UUID:
    """«Объединить с имеющимся»: всё, что ссылалось на pending, переходит к `target_id`.

    Одна транзакция под той же блокировкой, что и приём пакетов: параллельный пакет увидит
    либо pending до объединения, либо уже готовый alias. ФИО и должность выбранного не
    меняются; прежние данные pending остаются в `alias_name` и журнале действий.
    """
    if employee_id == target_id:
        raise ResolveRejected(422, "same_employee", "Нельзя объединить исполнителя с самим собой.")
    await project_services.lock_executor_sync(session)
    source = await _load_pending(session, employee_id)
    target = await session.get(EmployeeORM, target_id, with_for_update=True)
    if target is None:
        raise ResolveRejected(
            404, "target_not_found", "Выбранного исполнителя нет в реестре. Обновите список."
        )
    await _require(session, user, device_projects, _MERGE, [employee_id, target_id])
    if target.status == EmployeeStatus.PENDING:
        raise ResolveRejected(
            409, "target_pending",
            "Выбранный исполнитель сам ждёт решения. Сначала разберите его.",
        )
    if None not in (source.user_id, target.user_id):
        raise ResolveRejected(
            409, "user_conflict",
            "Оба исполнителя привязаны к разным учётным записям. Сначала снимите одну привязку.",
        )

    alias_ids = list(
        await session.scalars(
            select(EmployeeAliasORM.alias_id).where(EmployeeAliasORM.employee_id == employee_id)
        )
    )
    project_ids = await _move_projects(session, employee_id, target_id)
    await session.execute(
        update(EmployeeAliasORM)
        .where(EmployeeAliasORM.employee_id == employee_id)
        .values(employee_id=target_id, created_by=user.id)
    )
    await session.execute(
        update(LoginQrORM)
        .where(LoginQrORM.employee_id == employee_id)
        .values(employee_id=target_id)
    )
    await audit.record(
        session, "employee_merged", "employee", employee_id, user_id=user.id,
        old={
            "full_name": source.full_name,
            "position": source.position,
            "user_id": str(source.user_id) if source.user_id else None,
            "added_from_device": (
                str(source.added_from_device) if source.added_from_device else None
            ),
            "alias_ids": [str(a) for a in alias_ids],
            "project_ids": [str(p) for p in project_ids],
        },
        new={"employee_id": str(target_id)},
    )
    source_name, source_user = source.full_name, source.user_id
    await session.execute(delete(EmployeeORM).where(EmployeeORM.id == employee_id))
    # Телефоны могли получить сам employee.id (`executors[].employee_id`) — он тоже alias.
    session.add(
        EmployeeAliasORM(
            alias_id=employee_id,
            employee_id=target_id,
            alias_name=source_name,
            created_by=user.id,
        )
    )
    if source_user is not None:  # после удаления: employee_one_per_user
        target.user_id = source_user
    await session.flush()
    return target_id


async def add_to_project(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    project_id: UUID,
    *,
    full_name: str | None = None,
    position: str | None = None,
    employee_id: UUID | None = None,
) -> UUID | None:
    """Добавить на проект нового или существующего (`employee_id`); None — такого нет.

    Область `own`: проект должен быть доступен пользователю, а на существующего исполнителя
    нужно уже иметь право — то же, что для объединения и под той же блокировкой.
    """
    if employee_id is not None:
        await project_services.lock_executor_sync(session)
        if await session.get(EmployeeORM, employee_id) is None:
            return None
    scope = await _resolve_scope(session, user, _CONFIRM)
    if scope is None:
        raise ResolveRejected(403, "add_forbidden", _ADD_NO_RIGHT)
    if scope == Scope.OWN:
        _, stored = await _own_projects(session, user, device_projects, lock=True)
        visible = await _visible_projects(session, user, stored)
        if visible is not None and project_id not in visible:
            raise ResolveRejected(403, "add_forbidden", _ADD_FOREIGN_PROJECT)
    if employee_id is not None and (
        await _refusal(session, user, device_projects, _MERGE, [employee_id]) is not None
    ):
        raise ResolveRejected(403, "add_forbidden", _ADD_FOREIGN_PERSON)
    return await project_services.add_employee(
        session, project_id, full_name=full_name, position=position, employee_id=employee_id
    )


async def _move_projects(session: AsyncSession, source_id: UUID, target_id: UUID) -> list[UUID]:
    """Перенести участие в проектах. Общий проект — одна связь: действующая, если
    действовала любая из двух, с более ранней датой добавления."""
    links = (
        await session.scalars(
            select(ProjectEmployeeORM).where(
                ProjectEmployeeORM.employee_id.in_([source_id, target_id])
            )
        )
    ).all()
    existing = {link.project_id: link for link in links if link.employee_id == target_id}
    moved = [link for link in links if link.employee_id == source_id]
    for link in moved:
        kept = existing.get(link.project_id)
        if kept is None:
            session.add(
                ProjectEmployeeORM(
                    project_id=link.project_id,
                    employee_id=target_id,
                    added_at=link.added_at,
                    removed_at=link.removed_at,
                )
            )
            continue
        kept.added_at = min(kept.added_at, link.added_at)
        if link.removed_at is None:
            kept.removed_at = None
    project_ids = [link.project_id for link in moved]
    await session.flush()
    await session.execute(
        delete(ProjectEmployeeORM).where(ProjectEmployeeORM.employee_id == source_id)
    )
    return project_ids


async def _load_pending(session: AsyncSession, employee_id: UUID) -> EmployeeORM:
    """Исполнитель, по которому решения ещё нет; иначе — понятный отказ."""
    employee = await session.get(EmployeeORM, employee_id, with_for_update=True)
    if employee is None:
        if await session.get(EmployeeAliasORM, employee_id) is not None:
            raise ResolveRejected(
                409, "already_resolved", "Этого исполнителя уже объединили с другим."
            )
        raise ResolveRejected(404, "employee_not_found", "Исполнителя нет в реестре.")
    if employee.status != EmployeeStatus.PENDING:
        raise ResolveRejected(
            409, "already_resolved", "Этого исполнителя уже подтвердили как нового."
        )
    return employee


async def _resolve_scope(session: AsyncSession, user: UserDTO, action: str) -> Scope | None:
    """Область права на решение. «Любые исполнители» — только у того, кто правит весь реестр
    (`employee:update = all`), остальным сужаем до `own`: до миграции 0007 в БД у геолога на
    `create`/`map` записано `all`."""
    scope = await resolve_scope(session, user, "employee", action)
    if scope == Scope.ALL and (
        await resolve_scope(session, user, "employee", "update") != Scope.ALL
    ):
        return Scope.OWN
    return scope


async def _visible_projects(
    session: AsyncSession, user: UserDTO, stored: set[UUID]
) -> set[UUID] | None:
    """Проекты, названия которых можно показать пользователю; None — любые."""
    if await resolve_scope(session, user, "project", "read") == Scope.ALL:
        return None
    return stored | await project_services.visible_project_ids_for_user(session, user.id)


async def _project_links(
    session: AsyncSession, employee_ids: Sequence[UUID]
) -> dict[UUID, list[tuple[UUID, str, bool]]]:
    """Проекты исполнителей: (id, название, действует ли связь)."""
    links: dict[UUID, list[tuple[UUID, str, bool]]] = {}
    for employee_id, pid, name, removed_at in await session.execute(
        select(
            ProjectEmployeeORM.employee_id,
            ProjectORM.id,
            ProjectORM.name,
            ProjectEmployeeORM.removed_at,
        )
        .join(ProjectORM, ProjectORM.id == ProjectEmployeeORM.project_id)
        .where(ProjectEmployeeORM.employee_id.in_(employee_ids))
        .order_by(ProjectORM.name)
    ):
        links.setdefault(employee_id, []).append((pid, name, removed_at is None))
    return links


def _shown_projects(
    links: Sequence[tuple[UUID, str, bool]], visible: set[UUID] | None
) -> list[PendingEmployeeProject]:
    return [
        PendingEmployeeProject(id=pid, name=name)
        for pid, name, active in links
        if active and (visible is None or pid in visible)
    ]


async def _own_projects(
    session: AsyncSession, user: UserDTO, device_projects: DeviceProjects, *, lock: bool = False
) -> tuple[set[UUID], set[UUID]]:
    """(устройства пользователя, проекты, которые на них хранились)."""
    devices = await accounts_services.devices_of_user(session, user.id, lock=lock)
    return devices, await device_projects.stored_on(session, devices)


def _own_refusal(
    devices: set[UUID], stored: set[UUID], projects: Sequence[set[UUID]]
) -> str | None:
    """Почему область `own` не разрешает решение; None — разрешает.

    `projects` — проекты каждого участника, включая те, откуда его исключили: его записи
    там остались. Исполнитель без проектов ни к чьему устройству не относится.
    """
    if not devices:
        return _NO_DEVICE
    if all(p and p <= stored for p in projects):
        return None
    return _FOREIGN_PROJECT


async def _refusal(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    action: str,
    employee_ids: Sequence[UUID],
) -> str | None:
    """Почему у пользователя нет права на этих исполнителей; None — право есть."""
    scope = await _resolve_scope(session, user, action)
    if scope == Scope.ALL:
        return None
    if scope is None:
        return _NO_RIGHT
    # Право должно действовать до commit решения, а не только в момент проверки.
    devices, stored = await _own_projects(session, user, device_projects, lock=True)
    projects: dict[UUID, set[UUID]] = {i: set() for i in employee_ids}
    for employee_id, project_id in await session.execute(
        select(ProjectEmployeeORM.employee_id, ProjectEmployeeORM.project_id).where(
            ProjectEmployeeORM.employee_id.in_(employee_ids)
        )
    ):
        projects[employee_id].add(project_id)
    return _own_refusal(devices, stored, list(projects.values()))


async def _require(
    session: AsyncSession,
    user: UserDTO,
    device_projects: DeviceProjects,
    action: str,
    employee_ids: Sequence[UUID],
) -> None:
    """Проверить право на решение по всем участникам; нет права → 403."""
    reason = await _refusal(session, user, device_projects, action, employee_ids)
    if reason is not None:
        raise ResolveRejected(403, "resolve_forbidden", reason)

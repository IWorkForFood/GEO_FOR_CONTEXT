"""Сценарии модуля project (§7): проект, исполнители, справочники, формы.

Работают с ORM напрямую (`project/models.py`); формат форм валидируется
`project/forms.py`. Разрешение исполнителей — через чистые функции `executors.py`.
Публичные сценарии для других модулей (sync, field_data, accounts) живут здесь же.

ОБЪЁМ ЭТОГО ЗАХОДА: сценарии, нужные импорту пакета (`sync.services.import_package`) —
создание проекта и форм из структуры, `accepts_structure_from_package`, `register_unknown`.
Остальное (справочники, подтверждение/сопоставление исполнителей, настройки) — дальше.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import time
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ChangeSource
from app.project.models import (
    CrsKind,
    DictionaryORM,
    DictionaryValueORM,
    EmployeeAliasORM,
    EmployeeORM,
    EmployeeStatus,
    FormDefinitionORM,
    FormScope,
    ProjectEmployeeORM,
    ProjectORM,
    RouteMode,
)

# TODO (next pass): get_settings; lookup; structure_version; list_employees;
# add_employee; include/exclude; confirm; map_executor/unmap_executor; resolve_executor;
# alias_map (для field_data.merge); link_user.


async def ids_of_user(session: AsyncSession, user_id: UUID) -> set[UUID]:
    """ID, которыми веб-пользователь подписан в полевых данных (его `executors`-скоуп, §7).

    Пользователь связан с `project.employee` (employee.user_id); его UUID в `executors`
    это сам `employee.id`, но запись могла прийти с телефона под другим UUID, который при
    синхронизации сопоставили этому сотруднику (`employee_alias.alias_id`). Поэтому «свой»
    набор — id сотрудников пользователя плюс все их алиасы. Нет сотрудника → пустое
    множество (пользователь не увидит ни одной чужой записи). Основа `own_filter()`.
    """
    emp_ids = list(
        (
            await session.execute(
                select(EmployeeORM.id).where(EmployeeORM.user_id == user_id)
            )
        ).scalars()
    )
    if not emp_ids:
        return set()
    alias_ids = list(
        (
            await session.execute(
                select(EmployeeAliasORM.alias_id).where(
                    EmployeeAliasORM.employee_id.in_(emp_ids)
                )
            )
        ).scalars()
    )
    return set(emp_ids) | set(alias_ids)


async def form_options(session: AsyncSession, form_id: UUID) -> dict[UUID, list[str]]:
    """Значения справочников формы: dictionary_id → список действующих значений (§5.3).

    Нужно `card_validation.validate()` для полей `type=list`, завязанных на справочник
    (а не на inline-`options`). Собираем значения всех включённых справочников, на которые
    ссылается форма; отключённые значения (`is_enabled=false`) не предлагаются. Форма с
    одними inline-списками даст пустую карту — и это нормально.
    """
    form = await session.get(FormDefinitionORM, form_id)
    if form is None:
        return {}
    dict_ids = {
        UUID(str(f["dictionary_id"]))
        for f in (form.fields or [])
        if isinstance(f, dict) and f.get("dictionary_id")
    }
    if not dict_ids:
        return {}
    rows = await session.execute(
        select(DictionaryValueORM.dictionary_id, DictionaryValueORM.value)
        .where(
            DictionaryValueORM.dictionary_id.in_(dict_ids),
            DictionaryValueORM.is_enabled.is_(True),
        )
        .order_by(DictionaryValueORM.sort_order)
    )
    options: dict[UUID, list[str]] = {}
    for dictionary_id, value in rows:
        options.setdefault(dictionary_id, []).append(value)
    return options


def accepts_structure_from_package(is_known: bool) -> bool:
    """Структуру из пакета принимаем ТОЛЬКО для неизвестного серверу проекта (ADR-0002 §3).

    Чистое правило без БД: известный проект — источник истины сервер, повторную структуру
    с телефона не льём (вызывающий отвечает `409 project_exists`).
    """
    return not is_known


async def project_exists(session: AsyncSession, project_id: UUID) -> bool:
    """Есть ли проект на сервере (решает ветку «структуру принимать / отклонять»)."""
    return await session.get(ProjectORM, project_id) is not None


async def list_projects(session: AsyncSession) -> list[ProjectORM]:
    """Все проекты сервера (шапки), по возрастанию `created_at` — для обзора `GET /projects`."""
    rows = await session.scalars(select(ProjectORM).order_by(ProjectORM.created_at))
    return list(rows)


async def list_own_entities(
    session: AsyncSession, project_ids: Sequence[UUID]
) -> dict[UUID, list[tuple[str, UUID]]]:
    """Сущности самого модуля project по каждому проекту: project_id → [(тип, id), ...].

    Исполнители берутся из действующих связей project_employee (removed_at IS NULL) — id
    сущности это employee_id; плюс формы карточек и справочники проекта.
    """
    result: dict[UUID, list[tuple[str, UUID]]] = {pid: [] for pid in project_ids}
    if not project_ids:
        return result

    forms = select(FormDefinitionORM.project_id, FormDefinitionORM.id).where(
        FormDefinitionORM.project_id.in_(project_ids)
    )
    dicts = select(DictionaryORM.project_id, DictionaryORM.id).where(
        DictionaryORM.project_id.in_(project_ids)
    )
    employees = select(ProjectEmployeeORM.project_id, ProjectEmployeeORM.employee_id).where(
        ProjectEmployeeORM.project_id.in_(project_ids),
        ProjectEmployeeORM.removed_at.is_(None),
    )
    for entity_type, stmt in (("form_definition", forms), ("dictionary", dicts), ("employee", employees)):
        for project_id, entity_id in await session.execute(stmt):
            result[project_id].append((entity_type, entity_id))
    return result


async def update_project(
    session: AsyncSession, project_id: UUID, fields: Mapping[str, Any]
) -> ProjectORM | None:
    """Частичная правка шапки проекта на десктопе (`name`/`site_name`). None → проекта нет.

    Меняем только переданные (не-None) поля; `server_seq`/`updated_at` поднимет триггер
    `sync.touch` — перечитываем их после flush. Проверка `edit_code` появится вместе с
    полноценным флоу редактирования (сейчас — только аутентификация, как у `POST /projects`).
    """
    project = await session.get(ProjectORM, project_id)
    if project is None:
        return None
    if fields.get("name") is not None:
        project.name = fields["name"]
    if fields.get("site_name") is not None:
        project.site_name = fields["site_name"]
    await session.flush()
    await session.refresh(project, ["server_seq", "updated_at"])
    return project


async def create_project(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать project.project из плоского dict.

    Источник — пакет с телефона (`ProjectV1`, created_on=phone) или сборка с десктопа
    (`DesktopProjectV1`, created_on=desktop). `edit_code_hash` — уже посчитанный хеш кода
    на редактирование (опц.; хеширование — в вызывающем, см. `project/structure.py`).
    """
    session.add(
        ProjectORM(
            id=data["id"],
            name=data["name"],
            mode=RouteMode(data["mode"]),
            site_name=data["site_name"],
            crs=CrsKind(data.get("crs", "WGS84_UTM")),
            utm_zone=data.get("utm_zone"),
            timezone=data["timezone"],
            work_day_start=data.get("work_day_start") or time(7, 0),
            created_on=ChangeSource(data["created_on"]),
            structure_version=data.get("structure_version", 1),
            edit_code_hash=data.get("edit_code_hash"),
        )
    )


async def create_form_definition(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать project.form_definition из `FormDefinitionV1`."""
    session.add(
        FormDefinitionORM(
            id=data["id"],
            project_id=data["project_id"],
            scope=FormScope(data["scope"]),
            version_no=data["version_no"],
            fields=data.get("fields") or [],
            sampled_rule=data.get("sampled_rule") or {"required": []},
        )
    )


async def add_employee(
    session: AsyncSession,
    project_id: UUID,
    *,
    full_name: str | None = None,
    position: str | None = None,
    employee_id: UUID | None = None,
) -> UUID | None:
    """Добавить исполнителя на проект (§7): нового в общий список или существующего.

    Без `employee_id` заводим нового `employee` (сразу `confirmed` — его внёс руководитель
    с десктопа, подтверждать нечего) и связываем с проектом. С `employee_id` берём готового
    из общего списка сервера; нет такого → `None` (вызывающий → 404). Повторное добавление
    идемпотентно: действующая связь остаётся; ранее исключённый (`removed_at`) — возвращается
    в проект. Возвращает `employee_id` добавленного.
    """
    if employee_id is None:
        employee = EmployeeORM(
            id=uuid4(),
            full_name=full_name,
            position=position,
            status=EmployeeStatus.CONFIRMED,
        )
        session.add(employee)
        await session.flush()  # материализуем до project_employee (FK, relationship нет)
        employee_id = employee.id
    elif await session.get(EmployeeORM, employee_id) is None:
        return None

    link = await session.get(
        ProjectEmployeeORM, {"project_id": project_id, "employee_id": employee_id}
    )
    if link is None:
        session.add(ProjectEmployeeORM(project_id=project_id, employee_id=employee_id))
    elif link.removed_at is not None:
        link.removed_at = None  # вернуть ранее исключённого (строку не плодим)
    await session.flush()
    return employee_id


async def register_unknown(
    session: AsyncSession,
    project_id: UUID,
    alias_id: UUID,
    full_name: str,
    device_id: UUID | None = None,
) -> UUID:
    """Завести исполнителя с телефона как `pending` + алиас его UUID (ADR-0002 §3).

    `alias_id` — UUID, которым телефон подписывает исполнителя в полевых данных; на
    сервере появляется настоящий `employee` (статус `pending`) и строка `employee_alias`,
    по которой `field_data.merge` потом сопоставит ID. Возвращает id созданного employee.
    """
    employee = EmployeeORM(
        id=uuid4(),
        full_name=full_name,
        status=EmployeeStatus.PENDING,
        added_from_device=device_id,
    )
    session.add(employee)
    # employee должен материализоваться до зависимых строк: и project_employee, и
    # employee_alias держат на него FK, а ORM-relationship между ними нет (порядок вставок
    # unit of work сам не выведет).
    await session.flush()
    session.add(ProjectEmployeeORM(project_id=project_id, employee_id=employee.id))
    session.add(
        EmployeeAliasORM(
            alias_id=alias_id,
            employee_id=employee.id,
            alias_name=full_name,
            from_device=device_id,
        )
    )
    return employee.id

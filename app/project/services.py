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

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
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


async def sampling_form_fields(
    session: AsyncSession, project_id: UUID
) -> list[dict[str, Any]]:
    """Актуальная форма точки: наблюдение для геологии, опробование для геохимии."""
    mode = await session.scalar(select(ProjectORM.mode).where(ProjectORM.id == project_id))
    scope = FormScope.OBSERVATION_POINT if mode == RouteMode.GEOLOGICAL else FormScope.SAMPLING_POINT
    orm = (
        await session.execute(
            select(FormDefinitionORM)
            .where(
                FormDefinitionORM.project_id == project_id,
            )
            # У старых геологических проектов может быть только форма опробования.
            .order_by((FormDefinitionORM.scope == scope).desc(), FormDefinitionORM.version_no.desc())
        )
    ).scalars().first()
    return list(orm.fields or []) if orm is not None else []


def accepts_structure_from_package(is_known: bool) -> bool:
    """Структуру из пакета принимаем ТОЛЬКО для неизвестного серверу проекта (ADR-0002 §3).

    Чистое правило без БД: известный проект — источник истины сервер, повторную структуру
    с телефона не льём (вызывающий отвечает `409 project_exists`).
    """
    return not is_known


async def project_exists(session: AsyncSession, project_id: UUID) -> bool:
    """Есть ли проект на сервере (решает ветку «структуру принимать / отклонять»)."""
    return await session.get(ProjectORM, project_id) is not None


async def list_projects(
    session: AsyncSession, only_ids: set[UUID] | None = None
) -> list[ProjectORM]:
    """Проекты сервера (шапки), по возрастанию `created_at` — для обзора `GET /projects`.

    `only_ids` сужает выборку (видимость геолога — проекты его исполнителя, §7); `None` —
    все проекты (старший геолог). Пустое множество → ни одного проекта.
    """
    stmt = select(ProjectORM).order_by(ProjectORM.created_at)
    if only_ids is not None:
        stmt = stmt.where(ProjectORM.id.in_(only_ids))
    rows = await session.scalars(stmt)
    return list(rows)


async def visible_project_ids_for_user(session: AsyncSession, user_id: UUID) -> set[UUID]:
    """Проекты, где привязанный к пользователю исполнитель числится (`project_employee`).

    Геолог привязан к исполнителю через `employee.user_id`; «его» проекты — те, где этот
    исполнитель есть среди исполнителей проекта (включая ранее исключённых — он там
    «выступал»). Нет привязанного исполнителя → пустое множество.
    """
    return set(
        (
            await session.execute(
                select(ProjectEmployeeORM.project_id)
                .join(EmployeeORM, EmployeeORM.id == ProjectEmployeeORM.employee_id)
                .where(EmployeeORM.user_id == user_id)
            )
        ).scalars()
    )


async def set_employee_user(
    session: AsyncSession, employee_id: UUID, user_id: UUID
) -> bool:
    """Привязать исполнителя к веб-учётке (`employee.user_id`). Связь 1:1.

    Чтобы не нарушить уникальный индекс `employee_one_per_user`, сперва снимаем привязку с
    любого другого исполнителя этого пользователя. Неизвестный `employee_id` → `False`.
    """
    await lock_executor_sync(session)  # исполнителя могут сейчас объединять
    employee = await session.get(EmployeeORM, employee_id)
    if employee is None:
        return False
    await session.execute(
        update(EmployeeORM)
        .where(EmployeeORM.user_id == user_id, EmployeeORM.id != employee_id)
        .values(user_id=None)
    )
    employee.user_id = user_id
    await session.flush()
    return True


async def clear_employee_user(session: AsyncSession, employee_id: UUID) -> bool:
    """Снять привязку исполнителя к веб-учётке. Неизвестный `employee_id` → `False`."""
    await lock_executor_sync(session)  # исполнителя могут сейчас объединять
    employee = await session.get(EmployeeORM, employee_id)
    if employee is None:
        return False
    employee.user_id = None
    await session.flush()
    return True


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


async def list_all_employees(session: AsyncSession) -> Sequence[Any]:
    """Общий серверный список исполнителей (все `employee`), сортировка по ФИО.

    Это глобальный реестр: проекты выбирают из него по `employee_id` (см. `add_employee`),
    создаются исполнители здесь — вне привязки к проекту. Отдаёт
    `(id, full_name, position, status, user_id)` — `user_id` показывает привязку к геологу.
    """
    return (
        await session.execute(
            select(
                EmployeeORM.id,
                EmployeeORM.full_name,
                EmployeeORM.position,
                EmployeeORM.status,
                EmployeeORM.user_id,
            ).order_by(EmployeeORM.full_name)
        )
    ).all()


async def create_employee(
    session: AsyncSession, *, full_name: str, position: str | None = None
) -> UUID:
    """Завести исполнителя в общий реестр (без привязки к проекту). Возвращает его id.

    Статус сразу `confirmed` — внёс руководитель с десктопа, подтверждать нечего (как и в
    `add_employee` для нового). Привязку к проекту делает отдельно `add_employee(employee_id=…)`.
    """
    employee = EmployeeORM(
        id=uuid4(), full_name=full_name, position=position, status=EmployeeStatus.CONFIRMED
    )
    session.add(employee)
    await session.flush()
    return employee.id


async def list_project_employees(
    session: AsyncSession, project_id: UUID
) -> Sequence[Any]:
    """Действующие исполнители проекта (связь `project_employee` без `removed_at`).

    Отдаёт `(id, full_name, position, status)` для обзора на десктопе (alias — отдельно,
    `aliases_of`); исключённые
    (`removed_at`) и исполнители других проектов не попадают. Сортировка по ФИО.
    """
    return (
        await session.execute(
            select(
                EmployeeORM.id, EmployeeORM.full_name, EmployeeORM.position, EmployeeORM.status
            )
            .join(ProjectEmployeeORM, ProjectEmployeeORM.employee_id == EmployeeORM.id)
            .where(
                ProjectEmployeeORM.project_id == project_id,
                ProjectEmployeeORM.removed_at.is_(None),
            )
            .order_by(EmployeeORM.full_name)
        )
    ).all()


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
    else:
        await lock_executor_sync(session)  # исполнителя могут сейчас объединять
        if await session.get(EmployeeORM, employee_id) is None:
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
    position: str | None = None,
) -> UUID:
    """Завести исполнителя с телефона как `pending` + алиас его UUID (ADR-0002 §3).

    `alias_id` — UUID, которым телефон подписывает исполнителя в полевых данных; на
    сервере появляется настоящий `employee` (статус `pending`) и строка `employee_alias`,
    по которой `field_data.merge` потом сопоставит ID. Возвращает id созданного employee.
    """
    employee = EmployeeORM(
        id=uuid4(),
        full_name=full_name,
        position=position,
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


# Ключ advisory-блокировки приёма исполнителей (произвольная константа, одна на реестр).
_EXECUTOR_SYNC_LOCK = 0x45584543


async def lock_executor_sync(session: AsyncSession) -> None:
    """Приём исполнителей из пакетов и их объединение — по одному, до конца транзакции.

    Один новый человек может прийти сразу в нескольких пакетах (и разных проектов): без
    блокировки каждый не найдёт alias и заведёт своего `employee`. Ключ один на весь реестр,
    а не на человека: иначе пакеты с разным порядком исполнителей блокировали бы друг друга.
    """
    await session.execute(select(func.pg_advisory_xact_lock(_EXECUTOR_SYNC_LOCK)))


async def sync_executor(
    session: AsyncSession,
    project_id: UUID,
    executor_id: UUID,
    full_name: str,
    *,
    device_id: UUID | None = None,
    position: str | None = None,
) -> UUID:
    """Принять исполнителя из пакета телефона: сопоставить или завести. Возвращает employee_id.

    Сопоставляем только по ID: alias (`employee_alias`) → сам `employee.id` (телефон вернул
    серверный). Совпадение ФИО людей не склеивает (см. `executors.suggest_match` — это лишь
    подсказка). Незнакомый ID → `register_unknown`. Карточку известного исполнителя не
    переписываем, а исключённого из проекта (`removed_at`) не возвращаем: это решил десктоп.
    Вызывающий заранее берёт `lock_executor_sync`.
    """
    alias = await session.get(EmployeeAliasORM, executor_id)
    employee_id = alias.employee_id if alias is not None else executor_id
    if alias is None and await session.get(EmployeeORM, executor_id) is None:
        employee_id = await register_unknown(
            session, project_id, executor_id, full_name, device_id, position
        )
    else:  # связь уже есть (в т.ч. с removed_at) или её сейчас добавляет десктоп → не трогаем
        await session.execute(
            pg_insert(ProjectEmployeeORM)
            .values(project_id=project_id, employee_id=employee_id)
            .on_conflict_do_nothing(index_elements=["project_id", "employee_id"])
        )
    await session.flush()  # повтор ID в том же пакете должен найти уже заведённого
    return employee_id


async def aliases_of(
    session: AsyncSession, employee_ids: Sequence[UUID]
) -> dict[UUID, list[EmployeeAliasORM]]:
    """Alias исполнителей: employee_id → строки `employee_alias`, от ранних к поздним."""
    rows = await session.scalars(
        select(EmployeeAliasORM)
        .where(EmployeeAliasORM.employee_id.in_(employee_ids))
        .order_by(EmployeeAliasORM.created_at, EmployeeAliasORM.alias_id)
    )
    result: dict[UUID, list[EmployeeAliasORM]] = {}
    for row in rows:
        result.setdefault(row.employee_id, []).append(row)
    return result

"""Проверка прав (§7). Другие модули проверяют ПРАВА через `can()`, а не сравнивают
коды ролей.

Право = (роль, бизнес-элемент, действие) → область (own|all). Правила, зависящие от
состояния объекта (маршрут правится только в статусе `processing`), в таблицу прав
не кладутся — они в сервисах и `field_data/route_workflow.py`. Что такое «свой»
объект для `Scope.OWN` — в `field_data/services.py::own_filter()` (§7).
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import AccessRuleORM, BusinessElementORM, RoleORM
from app.accounts.schemas import UserDTO
from app.db import session_scope


class Scope(StrEnum):
    OWN = "own"
    ALL = "all"


def current_user() -> UserDTO:
    """Текущий веб-пользователь (из сессии/токена)."""
    raise NotImplementedError  # TODO (next pass)


def can(user: UserDTO, element: str, action: str) -> Scope | None:
    """None — нельзя; OWN — только свои объекты; ALL — любые (§7)."""
    raise NotImplementedError  # TODO (next pass): синхронная обёртка над resolve_scope


async def resolve_scope(
    session: AsyncSession, user: UserDTO, element: str, action: str
) -> Scope | None:
    """Область действия роли на (`element`, `action`): `OWN`/`ALL`, либо None — запрещено.

    Читает единственное правило `access_rule` для роли пользователя. `OWN` — только свои
    объекты (геолог видит/правит записи, где он в `executors` — см.
    `field_data/services.py::own_filter()`), `ALL` — любые (старший геолог). Работает на
    сессии запроса (а не своей) — права и данные читаются в одной транзакции.
    """
    scope = (
        await session.execute(
            select(AccessRuleORM.scope)
            .join(RoleORM, RoleORM.id == AccessRuleORM.role_id)
            .join(BusinessElementORM, BusinessElementORM.id == AccessRuleORM.element_id)
            .where(
                RoleORM.code == user.role_code,
                BusinessElementORM.code == element,
                AccessRuleORM.action == action,
            )
        )
    ).scalar_one_or_none()
    return Scope(scope.value) if scope is not None else None


async def get_user_permissions_for_resource(user: UserDTO, resource: str) -> dict[str, bool]:
    """Карта «действие → доступно ли» для роли пользователя на ресурсе (§7).

    Ключи — все действия, объявленные для бизнес-элемента `resource`
    (`business_element.actions`); значение — есть ли у роли пользователя правило
    доступа на это действие (любая область own|all). Неизвестный ресурс → {}.

    Удобно для FastAPI-зависимости `permission_required`, где достаточно проверить
    `any(perms.get(a, False) for a in actions)`.
    """
    async with session_scope() as session:
        row = (
            await session.execute(
                select(BusinessElementORM.id, BusinessElementORM.actions).where(
                    BusinessElementORM.code == resource
                )
            )
        ).one_or_none()
        if row is None:
            return {}
        elem_id, actions = row

        allowed = set(
            (
                await session.execute(
                    select(AccessRuleORM.action)
                    .join(RoleORM, RoleORM.id == AccessRuleORM.role_id)
                    .where(
                        RoleORM.code == user.role_code,
                        AccessRuleORM.element_id == elem_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        return {action: action in allowed for action in actions}

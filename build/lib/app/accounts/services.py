"""Сценарии модуля accounts (§4): работа с `accounts.user_account` напрямую через ORM.

ORM-модель не покидает модуль: наружу отдаётся `schemas.UserDTO`. Для входа нужен ещё
`password_hash` (в DTO его нет и быть не должно) — он возвращается отдельным значением
из `get_credentials_by_login`. Транзакцией управляет вызывающий (роутер/CLI).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import RoleORM, UserAccountORM
from app.accounts.schemas import UserDTO


@dataclass(frozen=True)
class Credentials:
    """Пользователь вместе с хешем пароля — только для проверки входа."""

    user: UserDTO
    password_hash: str


def _to_dto(user: UserAccountORM, role_code: str) -> UserDTO:
    return UserDTO(
        id=user.id,
        login=user.login,
        role_code=role_code,
        is_active=user.is_active,
        must_change_pw=user.must_change_pw,
    )


async def get_credentials_by_login(session: AsyncSession, login: str) -> Credentials | None:
    row = (
        await session.execute(
            select(UserAccountORM, RoleORM.code)
            .join(RoleORM, RoleORM.id == UserAccountORM.role_id)
            .where(UserAccountORM.login == login)
        )
    ).one_or_none()
    if row is None:
        return None
    user, role_code = row
    return Credentials(user=_to_dto(user, role_code), password_hash=user.password_hash)


async def get_by_id(session: AsyncSession, user_id: UUID) -> UserDTO | None:
    row = (
        await session.execute(
            select(UserAccountORM, RoleORM.code)
            .join(RoleORM, RoleORM.id == UserAccountORM.role_id)
            .where(UserAccountORM.id == user_id)
        )
    ).one_or_none()
    if row is None:
        return None
    user, role_code = row
    return _to_dto(user, role_code)


async def set_password(session: AsyncSession, user_id: UUID, password_hash: str) -> None:
    """Сменить хеш пароля и снять флаг обязательной смены (§7)."""
    user = await session.get(UserAccountORM, user_id)
    if user is None:
        return
    user.password_hash = password_hash
    user.must_change_pw = False


async def create_user(
    session: AsyncSession,
    login: str,
    password_hash: str,
    role_code: str,
    must_change_pw: bool = True,
) -> UserDTO:
    """Завести веб-пользователя с ролью `role_code`. Неизвестная роль → ValueError."""
    role_id = (
        await session.execute(select(RoleORM.id).where(RoleORM.code == role_code))
    ).scalar_one_or_none()
    if role_id is None:
        raise ValueError(f"Роль '{role_code}' не найдена")
    user = UserAccountORM(
        login=login,
        password_hash=password_hash,
        role_id=role_id,
        must_change_pw=must_change_pw,
    )
    session.add(user)
    await session.flush()
    return _to_dto(user, role_code)

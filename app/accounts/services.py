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

from app.accounts.models import DeviceORM, RoleORM, UserAccountORM
from app.accounts.ports import DeviceActivitySource
from app.accounts.schemas import DeviceActivity, DeviceOut, UserDTO
from app.platform import audit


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


async def devices_of_user(
    session: AsyncSession, user_id: UUID, *, lock: bool = False
) -> set[UUID]:
    """Действующие телефоны, закреплённые за пользователем (`device.user_id`), без отозванных.

    Владельца задаёт только сервер (`set_device_owner`). `employee.added_from_device`,
    `employee_alias.from_device` и `device_id` полевых записей телефон сообщает сам, без
    токена, поэтому владельца по ним не определяем.

    `lock` — до конца транзакции не дать снять владельца или отозвать телефон (`FOR SHARE`).
    Приёму пакетов не мешает: внешние ключи берут на телефон совместимый `FOR KEY SHARE`.
    """
    query = (
        select(DeviceORM.id)
        .where(DeviceORM.user_id == user_id, DeviceORM.revoked_at.is_(None))
        .order_by(DeviceORM.id)
    )
    if lock:
        query = query.with_for_update(read=True)
    return set(await session.scalars(query))


class DeviceOwnerRejected(Exception):
    """Владелец телефона не изменён: HTTP-код и текст для пользователя."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message
        super().__init__(message)


async def list_devices(
    session: AsyncSession, source: DeviceActivitySource
) -> list[DeviceOut]:
    """Все телефоны, известные серверу, с владельцем и сведениями об обмене."""
    devices = (
        await session.scalars(select(DeviceORM).order_by(DeviceORM.paired_at, DeviceORM.id))
    ).all()
    activity = await source.activity(session, [d.id for d in devices])
    users = {u.id: u for u in await list_users(session)}
    return [
        DeviceOut(
            id=d.id,
            label=d.label,
            model=d.model,
            revoked_at=d.revoked_at,
            owner=users.get(d.user_id) if d.user_id else None,
            **dict(activity.get(d.id, DeviceActivity())),
        )
        for d in devices
    ]


async def set_device_owner(
    session: AsyncSession, device_id: UUID, user_id: UUID | None, *, actor_id: UUID
) -> None:
    """Закрепить телефон за геологом, сменить владельца или снять (`user_id=None`).

    Единственное место, где меняется `device.user_id`. Закрепить можно только действующий
    телефон за действующей учёткой геолога; снять владельца — всегда, в том числе с
    отозванного телефона или отключённой учётки. Повтор того же ничего не меняет.
    """
    device = await session.get(DeviceORM, device_id, with_for_update=True)
    if device is None:
        raise DeviceOwnerRejected(404, "Телефон не найден. Обновите список.")
    if user_id is not None:
        if device.revoked_at is not None:
            raise DeviceOwnerRejected(409, "Телефон отозван, закрепить его нельзя.")
        user = await get_by_id(session, user_id)
        if user is None:
            raise DeviceOwnerRejected(404, "Учётная запись не найдена. Обновите список.")
        if not user.is_active:
            raise DeviceOwnerRejected(409, "Учётная запись отключена.")
        if user.role_code != "geologist":
            raise DeviceOwnerRejected(
                409, "Телефон закрепляют только за учётной записью геолога."
            )
    previous = device.user_id
    if previous == user_id:
        return
    device.user_id = user_id
    await audit.record(
        session, "device_owner_changed", "device", device_id, user_id=actor_id,
        old={"user_id": str(previous) if previous else None},
        new={"user_id": str(user_id) if user_id else None},
    )
    await session.flush()


async def list_users(session: AsyncSession) -> list[UserDTO]:
    """Все веб-пользователи с их ролью (реестр учёток для десктопа), сортировка по логину."""
    rows = await session.execute(
        select(UserAccountORM, RoleORM.code)
        .join(RoleORM, RoleORM.id == UserAccountORM.role_id)
        .order_by(UserAccountORM.login)
    )
    return [_to_dto(user, role_code) for user, role_code in rows]


async def set_password(session: AsyncSession, user_id: UUID, password_hash: str) -> None:
    """Сменить хеш пароля и снять флаг обязательной смены (§7)."""
    user = await session.get(UserAccountORM, user_id)
    if user is None:
        return
    user.password_hash = password_hash
    user.must_change_pw = False


async def reset_password(session: AsyncSession, user_id: UUID, password_hash: str) -> bool:
    """Сброс пароля старшим геологом: новый хеш + обязательная смена при входе.

    В отличие от `set_password` (сам сменил → флаг снят), здесь выставляем
    `must_change_pw=True`: пароль временный, его задал руководитель. Неизвестный
    пользователь → `False`.
    """
    user = await session.get(UserAccountORM, user_id)
    if user is None:
        return False
    user.password_hash = password_hash
    user.must_change_pw = True
    return True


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

"""FastAPI-зависимости модуля accounts: аутентификация и проверка прав (§7).

Веб-слой: здесь разрешён `fastapi`. ORM за пределы модуля не «утекает» — наружу
отдаётся только `schemas.UserDTO`. `get_current_user` достаёт Bearer-токен, проверяет
подпись/срок (`security`), загружает пользователя и проверяет, что он активен.
В тестах зависимость можно переопределить через `app.dependency_overrides`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.accounts import services
from app.accounts.permissions import Scope, get_user_permissions_for_resource, resolve_scope
from app.accounts.schemas import UserDTO
from app.accounts.security import decode_token
from app.db import get_session, session_scope
from sqlalchemy.ext.asyncio import AsyncSession

_bearer = HTTPBearer(auto_error=True)

_CREDENTIALS_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Недействительный или просроченный токен",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
) -> UserDTO:
    """Текущий аутентифицированный веб-пользователь (из Bearer-токена)."""
    try:
        user_id = decode_token(creds.credentials)
    except jwt.InvalidTokenError:
        raise _CREDENTIALS_EXC

    async with session_scope() as session:
        user = await services.get_by_id(session, user_id)

    if user is None or not user.is_active:
        raise _CREDENTIALS_EXC
    return user


def permission_required(resource: str, actions: Sequence[str]) -> Callable[..., object]:
    """Зависимость: пропустить, если у роли есть ХОТЯ БЫ одно из `actions` на `resource`.

    Пример:
        @router.get(..., dependencies=[Depends(permission_required("project", ["read"]))])
    """

    async def dependency(user: UserDTO = Depends(get_current_user)) -> UserDTO:
        perms = await get_user_permissions_for_resource(user, resource)
        if not any(perms.get(a, False) for a in actions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Нет ни одного из прав {list(actions)} на ресурс '{resource}'",
            )
        return user

    return dependency


@dataclass(frozen=True)
class Access:
    """Результат проверки прав с областью: кто и в каком скоупе (`own`/`all`) действует."""

    user: UserDTO
    scope: Scope


def scoped_permission(resource: str, action: str) -> Callable[..., object]:
    """Зависимость: пропустить с областью, если у роли есть право `action` на `resource`.

    В отличие от `permission_required` (достаточно любого права — для простых проверок),
    возвращает `Access` с конкретной областью (`OWN`/`ALL`), чтобы обработчик/сервис
    сузили выборку до своих объектов (геолог) или отдали все (старший геолог, §7). Нет
    правила на действие → `403`.

    Пример:
        @router.get(..., )
        async def h(access: Access = Depends(scoped_permission("sampling_record", "read"))):
    """

    async def dependency(
        user: UserDTO = Depends(get_current_user),
        session: AsyncSession = Depends(get_session),
    ) -> Access:
        scope = await resolve_scope(session, user, resource, action)
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Нет права '{action}' на ресурс '{resource}'",
            )
        return Access(user=user, scope=scope)

    return dependency

"""FastAPI-роутер аутентификации веб-пользователей (§4).

Логики нет — разбор запроса, проверка входа, вызов сценариев `services`, возврат
Pydantic-схем (ORM наружу не отдаётся). Вход старшего геолога — логин+пароль → JWT.
Вход геолога по QR — отдельным заходом.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.accounts import services
from app.accounts.deps import get_current_user
from app.accounts.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    TokenResponse,
    UserDTO,
)
from app.accounts.security import hash_password, issue_token, verify_password
from app.db import session_scope

router = APIRouter(prefix="/auth", tags=["accounts"])


_BAD_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Неверный логин или пароль",
    headers={"WWW-Authenticate": "Bearer"},
)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest) -> TokenResponse:
    """Вход по логину и паролю. Неактивная учётка и неверный пароль — одинаковый 401."""
    async with session_scope() as session:
        creds = await services.get_credentials_by_login(session, body.login)

    if creds is None or not creds.user.is_active:
        raise _BAD_CREDENTIALS
    if not verify_password(body.password, creds.password_hash):
        raise _BAD_CREDENTIALS

    return TokenResponse(
        access_token=issue_token(creds.user.id),
        must_change_pw=creds.user.must_change_pw,
    )


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    user: UserDTO = Depends(get_current_user),
) -> None:
    """Смена собственного пароля: снимает флаг `must_change_pw`."""
    async with session_scope() as session:
        creds = await services.get_credentials_by_login(session, user.login)
        if creds is None or not verify_password(body.old_password, creds.password_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Текущий пароль неверен",
            )
        await services.set_password(session, user.id, hash_password(body.new_password))
        await session.commit()


@router.get("/me", response_model=UserDTO)
async def me(user: UserDTO = Depends(get_current_user)) -> UserDTO:
    """Текущий аутентифицированный пользователь."""
    return user

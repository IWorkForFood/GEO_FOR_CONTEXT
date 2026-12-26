"""FastAPI-роутер аутентификации веб-пользователей (§4).

Логики нет — разбор запроса, проверка входа, вызов сценариев `services`, возврат
Pydantic-схем (ORM наружу не отдаётся). Вход старшего геолога — логин+пароль → JWT.
Вход геолога по QR — отдельным заходом.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError

from app.accounts import services
from app.accounts.deps import Access, get_current_user, scoped_permission
from app.accounts.schemas import (
    ChangePasswordRequest,
    CreateUserRequest,
    DeviceOut,
    DeviceOwnerRequest,
    LoginRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserDTO,
)
from app.accounts.security import hash_password, issue_token, verify_password
from app.db import CommitBeforeSendRoute, get_session, session_scope
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/auth", tags=["accounts"], route_class=CommitBeforeSendRoute)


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


@router.get(
    "/users",
    response_model=list[UserDTO],
    summary="Список веб-пользователей (учётки с ролями)",
)
async def list_users(
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("user", "read")),
) -> list[UserDTO]:
    """Все веб-пользователи с ролями. Доступно тому, у кого есть `user:read` (старший геолог)."""
    return await services.list_users(session)


@router.post(
    "/users",
    response_model=UserDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Завести веб-пользователя (напр. ещё одного старшего геолога)",
)
async def create_user(
    body: CreateUserRequest,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("user", "create")),
) -> UserDTO:
    """Завести веб-пользователя с ролью `role_code` (по умолчанию — старший геолог).

    Старший геолог добавляет коллегу с той же ролью и полными правами, чтобы тот мог
    подменить его (§7). Доступно тому, у кого есть право `user:create` (старший геолог).
    Новичку ставится `must_change_pw`: при первом входе клиент требует сменить пароль.
    Занятый логин → 409, неизвестная роль → 400. Фиксацию/откат делает `get_session`.
    """
    try:
        return await services.create_user(
            session,
            login=body.login,
            password_hash=hash_password(body.password),
            role_code=body.role_code,
        )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Роль '{body.role_code}' не найдена",
        )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Логин '{body.login}' уже занят",
        )


@router.post(
    "/users/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Сбросить пароль пользователя (старший геолог геологам)",
)
async def reset_user_password(
    user_id: UUID,
    body: ResetPasswordRequest,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("user", "reset_password")),
) -> None:
    """Старший геолог задаёт пользователю новый временный пароль; при следующем входе
    клиент потребует смену (`must_change_pw`). Доступно праву `user:reset_password`
    (старший геолог). Неизвестный `user_id` → `404`."""
    ok = await services.reset_password(session, user_id, hash_password(body.new_password))
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Пользователь не найден")


@router.get(
    "/devices",
    response_model=list[DeviceOut],
    summary="Телефоны, известные серверу, и их владельцы",
)
async def list_devices(
    request: Request,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("device", "read")),
) -> list[DeviceOut]:
    """Телефоны с последним обменом, проектами и владельцем. Доступно `device:read`
    (старший геолог)."""
    return await services.list_devices(session, request.app.state.device_projects)


async def _change_owner(
    session: AsyncSession, device_id: UUID, user_id: UUID | None, actor: UserDTO
) -> None:
    try:
        await services.set_device_owner(session, device_id, user_id, actor_id=actor.id)
    except services.DeviceOwnerRejected as exc:
        raise HTTPException(exc.status_code, detail=exc.message)


@router.put(
    "/devices/{device_id}/owner",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Закрепить телефон за геологом или сменить владельца",
    responses={
        404: {"description": "Нет такого телефона или учётной записи"},
        409: {"description": "Телефон отозван, учётка отключена или это не геолог"},
    },
)
async def set_device_owner(
    device_id: UUID,
    body: DeviceOwnerRequest,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("device", "pair")),
) -> None:
    """Владелец у телефона один, телефонов у геолога может быть несколько. Доступно
    `device:pair` (старший геолог)."""
    await _change_owner(session, device_id, body.user_id, access.user)


@router.delete(
    "/devices/{device_id}/owner",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Снять владельца телефона",
    responses={404: {"description": "Нет такого телефона"}},
)
async def clear_device_owner(
    device_id: UUID,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(scoped_permission("device", "pair")),
) -> None:
    """Права геолога по этому телефону пропадают сразу. Доступно `device:pair`."""
    await _change_owner(session, device_id, None, access.user)

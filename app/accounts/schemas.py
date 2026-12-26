"""Pydantic-схемы модуля accounts (§4).

`UserDTO` — то, что отдаётся наружу и другим модулям вместо ORM (ORM за пределы
модуля не выходит). Request/response-схемы роутера — здесь же.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserDTO(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    login: str
    role_code: str
    is_active: bool
    must_change_pw: bool


class LoginRequest(BaseModel):
    login: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_pw: bool


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8)


class CreateUserRequest(BaseModel):
    """Завести веб-пользователя. По умолчанию — такой же старший геолог (та же роль,
    те же права), чтобы коллега мог подменить автора с полным доступом (§7)."""

    login: str = Field(min_length=1)
    password: str = Field(min_length=8)
    role_code: str = "senior_geologist"


class ResetPasswordRequest(BaseModel):
    """Сброс пароля пользователя старшим геологом: новый временный пароль; при следующем
    входе клиент потребует смену (`must_change_pw`)."""

    new_password: str = Field(min_length=8)


class DeviceProject(BaseModel):
    """Проект, привязанный к телефону."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str


class DeviceActivity(BaseModel):
    """Что сервер знает о телефоне из обмена. `executors` — ФИО исполнителей, пришедших с
    этого телефона: название и модель телефон не сообщает, а людей на нём старший узнает."""

    model_config = ConfigDict(frozen=True)
    last_exchange_at: datetime | None = None
    projects: list[DeviceProject] = []
    executors: list[str] = []


class DeviceOut(DeviceActivity):
    """Телефон в списке `GET /auth/devices`. `owner` — за кем закреплён (`null` — ни за кем),
    `revoked_at` — когда отозван. `id` показывает и сам телефон на экране сервера."""

    id: UUID
    label: str
    model: str | None = None
    revoked_at: datetime | None = None
    owner: UserDTO | None = None


class DeviceOwnerRequest(BaseModel):
    """Тело `PUT /auth/devices/{id}/owner`: за какой учёткой геолога закрепить телефон."""

    user_id: UUID

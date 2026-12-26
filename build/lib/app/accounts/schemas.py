"""Pydantic-схемы модуля accounts (§4).

`UserDTO` — то, что отдаётся наружу и другим модулям вместо ORM (ORM за пределы
модуля не выходит). Request/response-схемы роутера — здесь же.
"""

from __future__ import annotations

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

"""ORM-модели модуля accounts (схема `accounts`). Поля — как в schema_v4.sql.

Identity & Access: роль × бизнес-элемент × действие → own|all. Касается только
веб-пользователей десктопа; на телефоне входа по логину нет.

Эти таблицы НЕ имеют триггера `sync.touch` (их нет в списке sync_touch schema_v4.sql),
поэтому `SyncedMixin`/`server_seq` к ним не применяются. `device.id` генерирует
телефон — без server_default (§6.4). Межмодульный FK: login_qr.employee_id →
project.employee (§6.2).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, pg_enum


class AccessScope(StrEnum):
    OWN = "own"
    ALL = "all"


class RoleORM(Base):
    __tablename__ = "role"
    __table_args__ = {"schema": "accounts"}

    id: Mapped[int] = mapped_column(SmallInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BusinessElementORM(Base):
    __tablename__ = "business_element"

    id: Mapped[int] = mapped_column(SmallInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    context: Mapped[str] = mapped_column(Text)
    actions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "context IN ('accounts', 'project', 'planning', 'field_data', 'reports', 'sync', 'platform')"
        ),
        CheckConstraint("array_length(actions, 1) >= 1"),
        {"schema": "accounts"},
    )


class AccessRuleORM(Base):
    __tablename__ = "access_rule"

    role_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("accounts.role.id", ondelete="CASCADE"), primary_key=True
    )
    element_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("accounts.business_element.id", ondelete="CASCADE"), primary_key=True
    )
    action: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[AccessScope] = mapped_column(pg_enum(AccessScope, "access_scope", "accounts"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint("action ~ '^[a-z_]+$'"), {"schema": "accounts"})


class UserAccountORM(Base):
    __tablename__ = "user_account"
    __table_args__ = {"schema": "accounts"}

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    login: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("accounts.role.id"))
    must_change_pw: Mapped[bool] = mapped_column(server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeviceORM(Base):
    __tablename__ = "device"
    __table_args__ = {"schema": "accounts"}

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # генерирует телефон (§6.4)
    label: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    app_version: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(Text, unique=True)  # NULL до сопряжения (UUID-only/TOFU)
    paired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Чей телефон. Задаёт старший геолог (позже — вход по QR), но не сам телефон и не sync.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id", ondelete="SET NULL")
    )


class LoginQrORM(Base):
    __tablename__ = "login_qr"
    __table_args__ = {"schema": "accounts"}

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    nonce_hash: Mapped[str] = mapped_column(Text, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_by_device: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id")
    )
    # Межмодульный FK (§6.2): кого выбрали на телефоне при входе по QR
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.employee.id", ondelete="SET NULL")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

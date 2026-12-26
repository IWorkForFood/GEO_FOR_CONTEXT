"""ORM-модели модуля project (схема `project`). Поля — как в schema_v4.sql.

Проект, исполнители, справочники, формы. Все 7 таблиц имеют триггер `sync.touch`
→ `SyncedMixin` (updated_at, server_seq). `id` генерирует создатель проекта
(телефон или десктоп) — без server_default (§6.4).

Формат `form_definition.fields` / `sampled_rule` описан Pydantic-моделями
`project/forms.py` и проверяется в сервисах (§6.7). Межмодульные FK (§6.2):
employee.user_id / added_from_device и employee_alias.from_device / created_by —
на accounts. `ChangeSource` берётся из `app.db` (§6.5).
"""

from __future__ import annotations

import uuid
from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, ChangeSource, SyncedMixin, pg_enum


class CrsKind(StrEnum):
    WGS84_DEG = "WGS84_DEG"
    WGS84_UTM = "WGS84_UTM"
    GSK2011 = "GSK2011"


class RouteMode(StrEnum):
    GEOCHEMICAL = "geochemical"
    GEOLOGICAL = "geological"


class DictKind(StrEnum):
    FIELD_VALUES = "field_values"
    NOT_SAMPLED_REASON = "not_sampled_reason"


class FormScope(StrEnum):
    SAMPLING_POINT = "sampling_point"
    OBSERVATION_POINT = "observation_point"


class EmployeeStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"


class ProjectORM(SyncedMixin, Base):
    __tablename__ = "project"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # создатель проекта (§6.4)
    name: Mapped[str] = mapped_column(Text)
    mode: Mapped[RouteMode] = mapped_column(pg_enum(RouteMode, "route_mode", "project"))
    site_name: Mapped[str] = mapped_column(Text)
    crs: Mapped[CrsKind] = mapped_column(
        pg_enum(CrsKind, "crs_kind", "project"), server_default=text("'WGS84_UTM'")
    )
    utm_zone: Mapped[int | None] = mapped_column(SmallInteger)
    timezone: Mapped[str] = mapped_column(Text)
    work_day_start: Mapped[time] = mapped_column(Time, server_default=text("'07:00'"))
    track_interval_s: Mapped[int] = mapped_column(Integer, server_default=text("5"))
    edit_code_hash: Mapped[str | None] = mapped_column(Text)
    created_on: Mapped[ChangeSource] = mapped_column(pg_enum(ChangeSource, "change_source", "sync"))
    structure_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    geobank_code: Mapped[str | None] = mapped_column(Text)
    enterprise: Mapped[str | None] = mapped_column(Text)
    squad: Mapped[str | None] = mapped_column(Text)
    deviation_radius_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("utm_zone BETWEEN 1 AND 60"),
        CheckConstraint("track_interval_s > 0"),
        CheckConstraint("geobank_code ~ '^[A-Za-z0-9]+$'"),
        CheckConstraint("crs <> 'WGS84_UTM' OR utm_zone IS NOT NULL", name="utm_zone_required"),
        {"schema": "project"},
    )


class EmployeeORM(SyncedMixin, Base):
    __tablename__ = "employee"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # сервер или UUID с телефона (§6.4)
    full_name: Mapped[str] = mapped_column(Text)
    position: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id", ondelete="SET NULL")
    )
    added_from_device: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id", ondelete="SET NULL")
    )
    status: Mapped[EmployeeStatus] = mapped_column(
        pg_enum(EmployeeStatus, "employee_status", "project"), server_default=text("'confirmed'")
    )
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index(
            "employee_one_per_user", "user_id", unique=True, postgresql_where=text("user_id IS NOT NULL")
        ),
        Index("employee_pending", "status", postgresql_where=text("status = 'pending'")),
        {"schema": "project"},
    )


class ProjectEmployeeORM(SyncedMixin, Base):
    __tablename__ = "project_employee"

    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE"), primary_key=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.employee.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("project_employee_by_employee", "employee_id"), {"schema": "project"})


class EmployeeAliasORM(SyncedMixin, Base):
    __tablename__ = "employee_alias"

    alias_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # UUID исполнителя с телефона
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.employee.id", ondelete="CASCADE")
    )
    alias_name: Mapped[str] = mapped_column(Text)
    from_device: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("employee_alias_employee", "employee_id"), {"schema": "project"})


class DictionaryORM(SyncedMixin, Base):
    __tablename__ = "dictionary"
    __table_args__ = {"schema": "project"}

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # создатель проекта (§6.4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[DictKind] = mapped_column(pg_enum(DictKind, "dict_kind", "project"))
    is_enabled: Mapped[bool] = mapped_column(server_default=text("true"))


class DictionaryValueORM(SyncedMixin, Base):
    __tablename__ = "dictionary_value"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # создатель проекта (§6.4)
    dictionary_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.dictionary.id", ondelete="CASCADE")
    )
    code: Mapped[str | None] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_enabled: Mapped[bool] = mapped_column(server_default=text("true"))

    __table_args__ = (
        Index(
            "dictionary_code_uq",
            "dictionary_id",
            "code",
            unique=True,
            postgresql_where=text("code IS NOT NULL"),
        ),
        {"schema": "project"},
    )


class FormDefinitionORM(SyncedMixin, Base):
    __tablename__ = "form_definition"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # создатель проекта (§6.4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    scope: Mapped[FormScope] = mapped_column(pg_enum(FormScope, "form_scope", "project"))
    version_no: Mapped[int] = mapped_column(Integer)
    fields: Mapped[list] = mapped_column(JSONB)  # валидируется project/forms.py в сервисах (§6.7)
    sampled_rule: Mapped[dict] = mapped_column(JSONB, server_default=text("'{\"required\":[]}'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("jsonb_typeof(fields) = 'array'"),
        UniqueConstraint("project_id", "scope", "version_no"),
        {"schema": "project"},
    )

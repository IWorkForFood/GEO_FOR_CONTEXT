"""ORM-модели модуля sync (схема `sync`). Поля — как в schema_v4.sql.

Служебные таблицы обмена с телефонами. Сами они НЕ в списке `sync.touch` —
server_seq у них нет, SyncedMixin не применяется. Межмодульные FK (§6.2):
device_id → accounts.device; project_id → project.project; created_by →
accounts.user_account. Тип `sync.change_source` эти таблицы не используют.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class DeviceProjectORM(Base):
    __tablename__ = "device_project"
    __table_args__ = {"schema": "sync"}

    device_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeviceStateORM(Base):
    __tablename__ = "device_state"
    __table_args__ = {"schema": "sync"}

    device_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id", ondelete="CASCADE"), primary_key=True
    )
    last_pull_seq: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    last_push_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReceivedChangeORM(Base):
    __tablename__ = "received_change"

    change_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id")
    )
    entity: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    result: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("result IN ('accepted', 'rejected', 'merged')"),
        {"schema": "sync"},
    )


class ProjectPackageORM(Base):
    __tablename__ = "project_package"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    direction: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    format_version: Mapped[str] = mapped_column(Text)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id", ondelete="SET NULL")
    )
    file_path: Mapped[str | None] = mapped_column(Text)
    structure_version: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("direction IN ('import', 'export')"),
        CheckConstraint("channel IN ('file', 'api')"),
        {"schema": "sync"},
    )

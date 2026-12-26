"""ORM-модели модуля platform (схема `platform`). Поля — как в schema_v4.sql.

Технический модуль: аудит, резервные копии, фоновые задачи. Одна схема `platform`
на все три таблицы. `platform` не импортирует доменные модули (§8), поэтому все
ссылки — uuid без FK (журналы переживают удаление того, о чём пишут — §6.2).

Версии полевых записей сюда НЕ пишутся — они в field_data.record_history (§7).
Доступ к очереди и файлам — только через platform/jobs и platform/storage, не
через таблицу `job` напрямую (§11).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuditEventORM(Base):
    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # bigserial
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    device_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    old_value: Mapped[dict | None] = mapped_column(JSONB)
    new_value: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (
        Index("audit_event_filter_idx", "project_id", text("at DESC")),
        {"schema": "platform"},
    )


class BackupORM(Base):
    __tablename__ = "backup"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))  # → project.project (без FK)
    kind: Mapped[str] = mapped_column(Text)
    includes_maps: Mapped[bool] = mapped_column(server_default=text("false"))
    path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(CHAR(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("kind IN ('manual', 'nightly', 'before_operation')"),
        {"schema": "platform"},
    )


class JobORM(Base):
    __tablename__ = "job"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # bigserial
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"))
    progress: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    result_path: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))  # → accounts.user_account (без FK)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')"),
        Index("job_queue_idx", "id", postgresql_where=text("status = 'queued'")),
        {"schema": "platform"},
    )

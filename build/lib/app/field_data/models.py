"""ORM-модели ядра field_data (схема `field_data`). Поля — как в schema_v4.sql.

Карточки точек опробования, геомаршруты, точки наблюдения, фото, конфликты, история.
Таблицы, куда пишет телефон (sampling_record, georoute, observation_point, media),
имеют `id` БЕЗ server_default (§6.4) и триггер `sync.touch` (→ SyncedMixin).
sync_conflict и record_history заполняются триггером/кодом слияния — без SyncedMixin.

Межмодульные FK (§6.2): project_id → project.project; planned_point_id →
planning.planned_point; form_definition_id → project.form_definition; device_id →
accounts.device; sync_conflict.reviewed_by → accounts.user_account. БЕЗ FK намеренно:
`executors`, `media.executor_id` (ID может быть соответствием из employee_alias),
`record_history` и `*.entity_id` (журнал/ссылки на разные таблицы). `ChangeSource`
из `app.db` (§6.5). Учёт проб отложен (§9).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum

from geoalchemy2 import Geometry
from sqlalchemy import (
    CHAR,
    REAL,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, ChangeSource, SyncedMixin, pg_enum


class RecordStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SAMPLED = "sampled"
    NOT_SAMPLED = "not_sampled"


class FactSource(StrEnum):
    GPS = "gps"
    MAP = "map"


class RouteStatus(StrEnum):
    PROCESSING = "processing"
    MODERATION = "moderation"
    CLOSED = "closed"


class MediaKind(StrEnum):
    PHOTO = "photo"
    AUDIO = "audio"


class UploadStatus(StrEnum):
    PENDING = "pending"
    COMPLETE = "complete"
    FAILED = "failed"


class SamplingRecordORM(SyncedMixin, Base):
    __tablename__ = "sampling_record"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # с телефона (§6.4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    planned_point_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("planning.planned_point.id")
    )
    sample_no: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    status: Mapped[RecordStatus] = mapped_column(
        pg_enum(RecordStatus, "record_status", "field_data"), server_default=text("'in_progress'")
    )
    not_sampled_reason: Mapped[str | None] = mapped_column(Text)
    form_definition_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.form_definition.id")
    )
    values: Mapped[dict] = mapped_column("values", JSONB, server_default=text("'{}'"))
    executors: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), server_default=text("'{}'")
    )  # → project.employee / employee_alias (ID, без FK — §6.2)
    documented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    geom_fact: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326))
    fact_source: Mapped[FactSource | None] = mapped_column(pg_enum(FactSource, "fact_source", "field_data"))
    altitude_m: Mapped[float | None] = mapped_column(REAL)
    h_accuracy_m: Mapped[float | None] = mapped_column(REAL)
    v_accuracy_m: Mapped[float | None] = mapped_column(REAL)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id")
    )
    last_source: Mapped[ChangeSource] = mapped_column(
        pg_enum(ChangeSource, "change_source", "sync"), server_default=text("'phone'")
    )
    record_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("status <> 'not_sampled' OR not_sampled_reason IS NOT NULL"),
        UniqueConstraint("planned_point_id", "sample_no"),
        Index("sampling_record_executors_gin", "executors", postgresql_using="gin"),
        Index("sampling_record_values_gin", "values", postgresql_using="gin"),
        {"schema": "field_data"},
    )


class GeorouteORM(SyncedMixin, Base):
    __tablename__ = "georoute"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # с телефона (§6.4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id")
    )
    executors: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), server_default=text("'{}'")
    )  # → project.employee / employee_alias (ID, без FK — §6.2)
    route_no: Mapped[str] = mapped_column(Text)
    route_date: Mapped[date] = mapped_column(Date)
    status: Mapped[RouteStatus] = mapped_column(
        pg_enum(RouteStatus, "route_status", "field_data"), server_default=text("'processing'")
    )
    weather: Mapped[str | None] = mapped_column(Text)
    goal: Mapped[str | None] = mapped_column(Text)
    conclusions: Mapped[str | None] = mapped_column(Text)
    last_source: Mapped[ChangeSource] = mapped_column(
        pg_enum(ChangeSource, "change_source", "sync"), server_default=text("'phone'")
    )
    record_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("project_id", "route_no"), {"schema": "field_data"})


class ObservationPointORM(SyncedMixin, Base):
    __tablename__ = "observation_point"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # с телефона (§6.4)
    georoute_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("field_data.georoute.id", ondelete="CASCADE")
    )
    point_no: Mapped[int] = mapped_column(Integer)
    form_definition_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.form_definition.id")
    )
    values: Mapped[dict] = mapped_column("values", JSONB, server_default=text("'{}'"))
    description: Mapped[str | None] = mapped_column(Text)
    executors: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), server_default=text("'{}'")
    )  # пусто — как у маршрута (§6.10)
    documented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    geom: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326))
    fact_source: Mapped[FactSource | None] = mapped_column(pg_enum(FactSource, "fact_source", "field_data"))
    altitude_m: Mapped[float | None] = mapped_column(REAL)
    h_accuracy_m: Mapped[float | None] = mapped_column(REAL)
    v_accuracy_m: Mapped[float | None] = mapped_column(REAL)
    last_source: Mapped[ChangeSource] = mapped_column(
        pg_enum(ChangeSource, "change_source", "sync"), server_default=text("'phone'")
    )
    record_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("georoute_id", "point_no"), {"schema": "field_data"})


class MediaORM(SyncedMixin, Base):
    __tablename__ = "media"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # с телефона (§6.4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    sampling_record_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("field_data.sampling_record.id")
    )
    observation_point_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("field_data.observation_point.id")
    )
    kind: Mapped[MediaKind] = mapped_column(pg_enum(MediaKind, "media_kind", "field_data"))
    seq_no: Mapped[int] = mapped_column(Integer)
    file_name: Mapped[str] = mapped_column(Text)
    executor_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))  # → employee / alias (без FK — §6.2)
    storage_path: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    geom: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326))
    caption: Mapped[str | None] = mapped_column(Text)
    upload: Mapped[UploadStatus] = mapped_column(
        pg_enum(UploadStatus, "upload_status", "field_data"), server_default=text("'pending'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("num_nonnulls(sampling_record_id, observation_point_id) = 1"),
        {"schema": "field_data"},
    )


class SyncConflictORM(Base):
    __tablename__ = "sync_conflict"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # bigserial
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    entity: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))  # разные таблицы — без FK (§6.2)
    field: Mapped[str | None] = mapped_column(Text)
    kept_value: Mapped[dict | None] = mapped_column(JSONB)
    kept_source: Mapped[ChangeSource] = mapped_column(pg_enum(ChangeSource, "change_source", "sync"))
    lost_value: Mapped[dict | None] = mapped_column(JSONB)
    lost_source: Mapped[ChangeSource] = mapped_column(pg_enum(ChangeSource, "change_source", "sync"))
    rule: Mapped[str] = mapped_column(Text, server_default=text("'field_data_phone_wins'"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("sync_conflict_open_idx", "project_id", postgresql_where=text("reviewed_at IS NULL")),
        {"schema": "field_data"},
    )


class RecordHistoryORM(Base):
    __tablename__ = "record_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # bigserial
    project_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))  # журнал переживает удаление — без FK (§6.2)
    entity: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    record_version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[ChangeSource] = mapped_column(pg_enum(ChangeSource, "change_source", "sync"))
    device_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))  # → accounts.device (без FK)
    user_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))    # → accounts.user_account (без FK)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("entity IN ('sampling_record', 'observation_point', 'georoute')"),
        UniqueConstraint("entity", "entity_id", "record_version"),
        Index("record_history_project_idx", "project_id", "changed_at"),
        {"schema": "field_data"},
    )

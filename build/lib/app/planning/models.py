"""ORM-модели модуля planning (схема `planning`). Поля — как в schema_v4.sql.

Контур, сеть, профили, проектные точки, назначения, подложки, треки.
Геометрия POINT/MULTIPOLYGON/POLYGON srid=4326 — всегда WGS 84 (§6.6). Телефон может
создать структуру сам → id без server_default у contour/grid/profile/planned_point/track (§6.4).

Триггер `sync.touch` (→ SyncedMixin): contour, grid, profile, planned_point, assignment, track.
Без него: profile_upload, basemap, track_point. Межмодульные FK (§6.2): project_id →
project.project; device_id/uploaded_by/assigned_by → accounts.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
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
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, SyncedMixin, pg_enum


class ContourSource(StrEnum):
    GPX = "GPX"
    KML = "KML"
    KMZ = "KMZ"


class PointOrigin(StrEnum):
    GRID = "grid"
    XLSX = "xlsx"


class TrackSource(StrEnum):
    PHONE = "phone"
    UPLOAD = "upload"


class ContourORM(SyncedMixin, Base):
    __tablename__ = "contour"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    geom: Mapped[object] = mapped_column(Geometry("MULTIPOLYGON", srid=4326))
    source: Mapped[ContourSource] = mapped_column(pg_enum(ContourSource, "contour_source", "planning"))
    source_file: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (CheckConstraint("ST_IsValid(geom)"), {"schema": "planning"})


class GridORM(SyncedMixin, Base):
    __tablename__ = "grid"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    contour_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("planning.contour.id"))
    profile_step_m: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    picket_step_m: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    azimuth_deg: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    start_point: Mapped[object] = mapped_column(Geometry("POINT", srid=4326))
    first_profile_no: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    first_picket_no: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    number_digits: Mapped[int] = mapped_column(SmallInteger, server_default=text("3"))
    algorithm_version: Mapped[str] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    area_m2: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    profiles_count: Mapped[int | None] = mapped_column(Integer)
    points_count: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint("profile_step_m > 0"),
        CheckConstraint("picket_step_m > 0"),
        CheckConstraint("azimuth_deg >= 0 AND azimuth_deg < 360"),
        {"schema": "planning"},
    )


class ProfileUploadORM(Base):
    __tablename__ = "profile_upload"
    __table_args__ = {"schema": "planning"}

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    original_name: Mapped[str] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))  # адрес блоба в files/<sha256> (ADR-0001)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id")
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    rows_loaded: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    errors: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'"))


class ProfileORM(SyncedMixin, Base):
    __tablename__ = "profile"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    grid_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("planning.grid.id"))
    upload_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("planning.profile_upload.id")
    )
    profile_no: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("project_id", "profile_no"),
        CheckConstraint("num_nonnulls(grid_id, upload_id) = 1"),
        {"schema": "planning"},
    )


class PlannedPointORM(SyncedMixin, Base):
    __tablename__ = "planned_point"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    profile_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("planning.profile.id"))
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    profile_no: Mapped[int] = mapped_column(Integer)
    picket_no: Mapped[int] = mapped_column(Integer)
    origin: Mapped[PointOrigin] = mapped_column(pg_enum(PointOrigin, "point_origin", "planning"))
    geom: Mapped[object] = mapped_column(Geometry("POINT", srid=4326))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "planned_point_name_uq",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("planned_point_gix", "geom", postgresql_using="gist"),
        {"schema": "planning"},
    )


class AssignmentORM(SyncedMixin, Base):
    __tablename__ = "assignment"

    profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("planning.profile.id", ondelete="CASCADE"), primary_key=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id"), primary_key=True
    )
    assigned_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id")
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = ({"schema": "planning"},)


class BasemapORM(Base):
    __tablename__ = "basemap"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))  # адрес блоба в files/<sha256> (ADR-0001)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    extent: Mapped[object | None] = mapped_column(Geometry("POLYGON", srid=4326))
    is_blocked: Mapped[bool] = mapped_column(server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))

    __table_args__ = (CheckConstraint("format IN ('MBTiles', 'PMTiles')"), {"schema": "planning"})


class TrackORM(SyncedMixin, Base):
    __tablename__ = "track"
    __table_args__ = {"schema": "planning"}

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.device.id")
    )
    work_date: Mapped[date] = mapped_column(Date)
    executors: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), server_default=text("'{}'")
    )  # → project.employee / employee_alias (ID, без FK — §6.2)
    name: Mapped[str | None] = mapped_column(Text)
    source: Mapped[TrackSource] = mapped_column(pg_enum(TrackSource, "track_source", "planning"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    show_on_phones: Mapped[bool] = mapped_column(server_default=text("true"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrackPointORM(Base):
    __tablename__ = "track_point"
    __table_args__ = {"schema": "planning"}

    track_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("planning.track.id", ondelete="CASCADE"), primary_key=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    geom: Mapped[object] = mapped_column(Geometry("POINT", srid=4326))
    altitude_m: Mapped[float | None] = mapped_column(REAL)
    h_accuracy_m: Mapped[float | None] = mapped_column(REAL)

"""ORM-модели модуля reports (схема `reports`). Поля — как в schema_v4.sql.

Единственная таблица — generated_file. Выгрузки читают модели других модулей
напрямую (§7); координаты выводятся в `project.crs` через `app/geo.py`.
Без триггера `sync.touch` → без SyncedMixin. Межмодульные FK (§6.2):
project_id → project.project; created_by → accounts.user_account.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class GeneratedFileORM(Base):
    __tablename__ = "generated_file"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("project.project.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'"))
    file_path: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.user_account.id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "kind IN ('project_export', 'points_xlsx', 'shp', 'gpkg', 'gpx', "
            "'journal_docx', 'grid_xlsx', 'stats')"
        ),
        {"schema": "reports"},
    )

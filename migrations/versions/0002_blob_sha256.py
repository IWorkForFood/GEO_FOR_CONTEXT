"""blob_sha256: content-addressing для подложек и исходников профилей.

Добавляет `sha256` (адрес блоба в files/<sha256>) в `planning.basemap` и
`planning.profile_upload`, плюс `size_bytes` в `profile_upload`. Без этого
файловый транспорт (`files/missing`, `PUT /files/{sha256}`) применим только к
`field_data.media`, у которой `sha256` уже есть (ADR-0001, docs/adr/README.md).

Идемпотентно (`IF NOT EXISTS`/`IF EXISTS`): миграция 0001 исполняет живой
schema_v4.sql, поэтому на чистой БД столбцы уже создаются ею — здесь это no-op; на
БД, развёрнутой до правки schema_v4.sql, столбцы добавляются.

Revision ID: 0002_blob_sha256
Revises: 0001_schema_v4
Create Date: 2026-11-14
"""

from __future__ import annotations

from alembic import op

revision = "0002_blob_sha256"
down_revision = "0001_schema_v4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE planning.basemap "
        "ADD COLUMN IF NOT EXISTS sha256 char(64) NOT NULL"
    )
    op.execute(
        "ALTER TABLE planning.profile_upload "
        "ADD COLUMN IF NOT EXISTS sha256 char(64) NOT NULL, "
        "ADD COLUMN IF NOT EXISTS size_bytes bigint NOT NULL"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE planning.basemap DROP COLUMN IF EXISTS sha256")
    op.execute(
        "ALTER TABLE planning.profile_upload "
        "DROP COLUMN IF EXISTS sha256, "
        "DROP COLUMN IF EXISTS size_bytes"
    )

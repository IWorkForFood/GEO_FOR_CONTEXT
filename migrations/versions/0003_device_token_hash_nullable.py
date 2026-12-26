"""device.token_hash nullable: UUID-only/TOFU заводит устройство без сопряжения.

Снимает `NOT NULL` с `accounts.device.token_hash`. Флоу сопряжения (QR → токен) ещё
не реализован, а рабочие таблицы sync ссылаются по FK на `accounts.device`; чтобы
принять изменения с нового телефона, `sync.services.ensure_device` заводит строку
устройства по `device_id` при первом контакте — токена на этот момент ещё нет.

Идемпотентно: на чистой БД столбец уже nullable (миграция 0001 исполняет живой
schema_v4.sql с уже снятым NOT NULL) — здесь это no-op; на БД, развёрнутой до правки,
ограничение снимается. `DROP NOT NULL` сам по себе идемпотентен (повтор — no-op).

Revision ID: 0003_device_token_hash_nullable
Revises: 0002_blob_sha256
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0003_device_token_hash_nullable"
down_revision = "0002_blob_sha256"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE accounts.device ALTER COLUMN token_hash DROP NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE accounts.device ALTER COLUMN token_hash SET NOT NULL")

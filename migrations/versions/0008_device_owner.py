"""device.user_id: за какой учёткой закреплён телефон.

Старший геолог закрепляет телефон за геологом вручную (`PUT /auth/devices/{id}/owner`); вход
по QR позже заполнит то же поле. По нему геолог получает право разбирать исполнителей своих
телефонов (`accounts.services.devices_of_user`). Уже известные телефоны остаются без владельца.

Идемпотентно, как 0005: на чистой БД столбец создаёт 0001 (живой schema_v4.sql) — здесь no-op.
Откат удаляет столбец вместе с закреплениями, остальные данные телефонов сохраняются.

Revision ID: 0008_device_owner
Revises: 0007_geologist_employee_own
Create Date: 2026-12-26
"""

from __future__ import annotations

from alembic import op

revision = "0008_device_owner"
down_revision = "0007_geologist_employee_own"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE accounts.device ADD COLUMN IF NOT EXISTS user_id uuid "
        "REFERENCES accounts.user_account(id) ON DELETE SET NULL"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE accounts.device DROP COLUMN IF EXISTS user_id")

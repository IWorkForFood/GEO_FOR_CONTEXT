"""seed главного геолога: первый веб-пользователь с ролью senior_geologist.

В свежей базе паролем войти некому (геологи входят по QR, старший геолог — нет),
а CLI `app.accounts.create_user` требует ручного запуска. Эта миграция заводит
пользователя `glavgeolog` с ролью `senior_geologist` («Старший/главный геолог»:
полные права руководителя проекта из начальных данных schema_v4.sql).

Пароль хранится argon2-хешем (как в `accounts.security.hash_password`); исходный
пароль — `ChangeMe123!`. `must_change_pw=true` — клиент настойчиво предлагает
сменить его при первом входе (`POST /auth/change-password`).

Идемпотентно и безопасно при повторном применении: `ON CONFLICT (login) DO NOTHING`
не трогает пользователя, если его уже заводили (например, тем же CLI). `role_id`
берётся подзапросом по `code`, т.к. он Identity(always) и в начальных данных не
фиксирован. `downgrade` удаляет только эту учётку по логину.

Revision ID: 0004_seed_senior_geologist_user
Revises: 0003_device_token_hash_nullable
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_seed_senior_geologist_user"
down_revision = "0003_device_token_hash_nullable"
branch_labels = None
depends_on = None

_LOGIN = "glavgeolog"
_ROLE_CODE = "senior_geologist"
# argon2id-хеш пароля `ChangeMe123!` (PasswordHasher из app.accounts.security).
_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$ttMSbAVDHUd4A239lGibeg$"
    "Zf2N5dEw/BIsrz7Ov2LxxBLBuf5uedesxecLb3UADeY"
)


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            """
            INSERT INTO accounts.user_account (login, password_hash, role_id, must_change_pw)
            SELECT :login, :pw, r.id, true
            FROM accounts.role r
            WHERE r.code = :role
            ON CONFLICT (login) DO NOTHING
            """
        ),
        {"login": _LOGIN, "pw": _PASSWORD_HASH, "role": _ROLE_CODE},
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text("DELETE FROM accounts.user_account WHERE login = :login"),
        {"login": _LOGIN},
    )

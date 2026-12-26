"""project_work_day_start: настраиваемое начало рабочего дня проекта.

Добавляет `project.project.work_day_start` (time, DEFAULT '07:00') — порог «нового
рабочего дня» в поясе проекта, по которому подтверждаются исполнители на телефоне.
Раньше 07:00 был зашит в логику; теперь руководитель может его изменить.

Идемпотентно (`IF NOT EXISTS`/`IF EXISTS`): на чистой БД столбец создаёт миграция 0001
(живой schema_v4.sql) — здесь no-op; на БД, развёрнутой до правки schema_v4.sql,
столбец добавляется.

Revision ID: 0005_project_work_day_start
Revises: 0004_seed_senior_geologist_user
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op

revision = "0005_project_work_day_start"
down_revision = "0004_seed_senior_geologist_user"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE project.project "
        "ADD COLUMN IF NOT EXISTS work_day_start time NOT NULL DEFAULT '07:00'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE project.project DROP COLUMN IF EXISTS work_day_start")

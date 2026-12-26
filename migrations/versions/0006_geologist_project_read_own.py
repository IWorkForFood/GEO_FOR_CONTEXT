"""geologist: видимость проектов «только свои» (project:read scope all → own).

Геолог теперь видит в `GET /projects` только проекты, где числится привязанный к нему
исполнитель (`project.employee.user_id`). Это реализовано через область права
(`accounts.access_rule`): меняем scope правила `geologist` × `project` × `read` с `all`
на `own`. Старший геолог (`senior_geologist`, scope `all`) по-прежнему видит все проекты.

Идемпотентно: обновляем существующее правило по кодам роли/элемента/действия. На чистой
БД (миграция 0001 исполняет живой schema_v4.sql, где scope уже `own`) — no-op.

Revision ID: 0006_geologist_project_read_own
Revises: 0005_project_work_day_start
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision = "0006_geologist_project_read_own"
down_revision = "0005_project_work_day_start"
branch_labels = None
depends_on = None


def _set_scope(scope: str) -> None:
    op.execute(
        f"""
        UPDATE accounts.access_rule ar
        SET scope = '{scope}'
        FROM accounts.role r, accounts.business_element e
        WHERE ar.role_id = r.id AND ar.element_id = e.id
          AND r.code = 'geologist' AND e.code = 'project' AND ar.action = 'read'
        """
    )


def upgrade() -> None:
    _set_scope("own")


def downgrade() -> None:
    _set_scope("all")

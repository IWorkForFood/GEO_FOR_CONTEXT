"""geologist: разбор исполнителей с телефона «только свои» (employee:create/map all → own).

Геолог подтверждает и объединяет исполнителей, только если они относятся к проектам,
хранившимся на его устройстве (`project/resolution.py`). Это область права `own`; решение
по любому исполнителю (`all`) остаётся за старшим геологом. Данные не затрагиваются.

Идемпотентно, как 0006: на чистой БД (0001 исполняет живой schema_v4.sql) — no-op.

Revision ID: 0007_geologist_employee_own
Revises: 0006_geologist_project_read_own
Create Date: 2026-12-26
"""

from __future__ import annotations

from alembic import op

revision = "0007_geologist_employee_own"
down_revision = "0006_geologist_project_read_own"
branch_labels = None
depends_on = None


def _set_scope(scope: str) -> None:
    op.execute(
        f"""
        UPDATE accounts.access_rule ar
        SET scope = '{scope}'
        FROM accounts.role r, accounts.business_element e
        WHERE ar.role_id = r.id AND ar.element_id = e.id
          AND r.code = 'geologist' AND e.code = 'employee' AND ar.action IN ('create', 'map')
        """
    )


def upgrade() -> None:
    _set_scope("own")


def downgrade() -> None:
    _set_scope("all")

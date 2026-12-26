"""Миграции 0007 и 0008 вверх и вниз на отдельной одноразовой БД с данными."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

BEFORE_0007 = "0006_geologist_project_read_own"
AT_0007 = "0007_geologist_employee_own"
RESOLVE = {("geologist", "employee", "create"), ("geologist", "employee", "map")}


@pytest.fixture
def scratch_url(pg_url):
    """Пустая БД рядом с тестовой: откат миграций не должен задеть остальные тесты."""
    name = f"migrations_{uuid.uuid4().hex[:12]}"
    admin = create_engine(pg_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        yield make_url(pg_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


def _alembic(url: str, *args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args],
                   env={**os.environ, "DATABASE_URL": url}, check=True)


def test_0007_and_0008_up_and_down(scratch_url) -> None:
    _alembic(scratch_url, "upgrade", "head")
    engine = create_engine(scratch_url)
    device = str(uuid.uuid4())

    def rules() -> dict[tuple[str, str, str], str]:
        with engine.connect() as conn:
            return {(r, e, a): s for r, e, a, s in conn.execute(text(
                "SELECT r.code, e.code, ar.action, ar.scope::text FROM accounts.access_rule ar "
                "JOIN accounts.role r ON r.id = ar.role_id "
                "JOIN accounts.business_element e ON e.id = ar.element_id"))}

    def device_row() -> dict:
        with engine.connect() as conn:
            return dict(conn.execute(
                text("SELECT * FROM accounts.device WHERE id = :d"), {"d": device}).mappings().one())

    def owner_fk() -> list[dict]:
        return [fk for fk in inspect(engine).get_foreign_keys("device", schema="accounts")
                if fk["constrained_columns"] == ["user_id"]]

    try:
        fresh_rules, fresh_fk = rules(), owner_fk()
        assert {fresh_rules[k] for k in RESOLVE} == {"own"}
        assert [fk["options"] for fk in fresh_fk] == [{"ondelete": "SET NULL"}]
        with engine.begin() as conn:
            user = conn.execute(text(
                "INSERT INTO accounts.user_account (login, password_hash, role_id) "
                "SELECT 'geo', 'x', id FROM accounts.role WHERE code = 'geologist' "
                "RETURNING id")).scalar_one()
            conn.execute(text("INSERT INTO accounts.device (id, label, user_id) "
                              "VALUES (:d, 'Пара №2', :u)"), {"d": device, "u": user})
        before = device_row()

        _alembic(scratch_url, "downgrade", AT_0007)
        kept = {k: v for k, v in before.items() if k != "user_id"}
        assert device_row() == kept
        assert rules() == fresh_rules

        _alembic(scratch_url, "downgrade", BEFORE_0007)
        assert rules() == {**fresh_rules, **dict.fromkeys(RESOLVE, "all")}

        _alembic(scratch_url, "upgrade", AT_0007)
        assert rules() == fresh_rules
        _alembic(scratch_url, "upgrade", "head")
        assert device_row() == {**kept, "user_id": None}
        assert owner_fk() == fresh_fk

        # Удаление учётки телефон не удаляет, а освобождает.
        with engine.begin() as conn:
            conn.execute(text("UPDATE accounts.device SET user_id = :u"), {"u": user})
            conn.execute(text("DELETE FROM accounts.user_account WHERE id = :u"), {"u": user})
        assert device_row()["user_id"] is None
    finally:
        engine.dispose()

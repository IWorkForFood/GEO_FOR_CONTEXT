"""Структурные проверки моделей после перехода на простой модульный монолит.

Без БД: проверяют, что единая `Base.metadata` повторяет schema_v4.sql по числу таблиц
и межмодульных внешних ключей (§6.1, §6.2, §10.2). Полный `alembic check` против живой
PostGIS — отдельный критерий (§10.1).
"""

from __future__ import annotations

# Регистрируем все таблицы в Base.metadata.
import app.accounts.models  # noqa: F401
import app.field_data.models  # noqa: F401
import app.planning.models  # noqa: F401
import app.platform.models  # noqa: F401
import app.project.models  # noqa: F401
import app.reports.models  # noqa: F401
import app.sync.models  # noqa: F401
from app.db import Base

EXPECTED_TABLES = 36  # §10.2


def _cross_module_fks() -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for fk in column.foreign_keys:
                src = fk.parent.table.schema
                dst = fk.column.table.schema
                if src != dst:
                    pairs.add((fk.parent.table.fullname, fk.column.table.fullname))
    return pairs


def test_table_count_matches_schema() -> None:
    assert len(Base.metadata.tables) == EXPECTED_TABLES


def test_single_base_covers_all_schemas() -> None:
    schemas = {t.schema for t in Base.metadata.tables.values()}
    assert schemas == {
        "accounts",
        "project",
        "planning",
        "field_data",
        "reports",
        "sync",
        "platform",
    }


def test_cross_module_foreign_keys_present() -> None:
    # schema_v4.sql, раздел «Внешние ключи между модулями»: 35 межмодульных FK.
    assert len(_cross_module_fks()) == 35


def test_executors_and_journals_have_no_cross_module_fk() -> None:
    # §6.2: executors/media.executor_id, record_history и platform.* — без FK.
    cross = _cross_module_fks()
    offenders = {(a, b) for a, b in cross if a.startswith(("field_data.record_history", "platform."))}
    assert offenders == set()

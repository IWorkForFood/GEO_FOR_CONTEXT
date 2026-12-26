"""schema_v4: первая миграция, повторяющая schema_v4.sql целиком (§9.1).

На пустой БД `alembic upgrade head` создаёт ровно то же, что прогон schema_v4.sql:
7 схем, типы ENUM, sequence sync.server_seq, функции и триггеры (sync.touch,
write_history, check_rule_action), 36 таблиц, индексы и начальные данные прав
(2 роли, 19 бизнес-элементов, 56 + 18 правил).

Источник истины — файл schema_v4.sql в корне репозитория: миграция читает его и
исполняет пооператорно (с учётом тел функций в `$$ ... $$`). Так модели и схема не
расходятся: править структуру — значит править schema_v4.sql и добавлять миграцию.

Revision ID: 0001_schema_v4
Revises:
Create Date: 2026-11-06
"""

from __future__ import annotations

import re

from alembic import op

from app.shared.resources import resource_root

revision = "0001_schema_v4"
down_revision = None
branch_labels = None
depends_on = None

SCHEMAS = ("accounts", "project", "planning", "field_data", "reports", "sync", "platform")
# schema_v4.sql лежит в каталоге ресурсов (в dev — корень репо, в заморозке — _MEIPASS),
# а не относительно __file__: у упакованного приложения дерева репозитория нет.
_SCHEMA_SQL = resource_root() / "schema_v4.sql"


def _statements(sql: str) -> list[str]:
    """Разбить psql-скрипт на операторы, не ломая тела функций в `$$ ... $$`.

    Комментариев `--` в schema_v4.sql нет внутри строковых литералов, поэтому их можно
    безопасно вырезать до разбиения. `BEGIN;` / `COMMIT;` убираются — транзакцией
    управляет Alembic.
    """
    sql = re.sub(r"--[^\n]*", "", sql)
    stmts: list[str] = []
    buf: list[str] = []
    in_dollar = False
    i = 0
    while i < len(sql):
        if sql[i : i + 2] == "$$":
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        ch = sql[i]
        if ch == ";" and not in_dollar:
            stmt = "".join(buf).strip()
            if stmt and stmt.upper() not in ("BEGIN", "COMMIT"):
                stmts.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail and tail.upper() not in ("BEGIN", "COMMIT"):
        stmts.append(tail)
    return stmts


def upgrade() -> None:
    sql = _SCHEMA_SQL.read_text(encoding="utf-8")
    for stmt in _statements(sql):
        op.execute(stmt)


def downgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")

"""Юнит-тесты чистых функций без БД (§10.4): merge, card_validation, route_workflow,
executors, naming, алгоритм сети.

Сейчас это КАРКАС: доменная логика ещё заглушки («реализация следующим заходом»),
поэтому поведенческие тесты помечены skip. Проверяем только, что модули чистые и
импортируются без БД/веба (это держит и import-linter `pure-functions-are-pure`).
По мере реализации заглушки заменяются на поведенческие проверки из §10.4–10.7.
"""

from __future__ import annotations

import importlib

import pytest

PURE_MODULES = [
    "app.field_data.merge",
    "app.field_data.card_validation",
    "app.field_data.route_workflow",
    "app.planning.grid.algorithm_v1",
    "app.planning.grid.naming",
    "app.project.executors",
]


@pytest.mark.parametrize("module", PURE_MODULES)
def test_pure_module_imports_without_db_or_web(module: str) -> None:
    mod = importlib.import_module(module)
    assert "sqlalchemy" not in getattr(mod, "__dict__", {})


def test_grid_algorithm_version() -> None:
    from app.planning.grid.algorithm_v1 import ALGORITHM_VERSION

    assert ALGORITHM_VERSION == "v1"


def test_merge_two_sides_different_fields() -> None:
    # §10.7: десктоп менял глубину, телефон — цвет → оба значения, конфликтов нет;
    # оба меняют глубину по-разному → глубина телефона, 1 строка в sync_conflict.
    from app.field_data.merge import Conflict, merge

    base = {"depth": 1.0, "color": "Бурый"}
    current = {"depth": 1.4, "color": "Бурый"}
    merged, conflicts = merge(base, current, {"depth": 1.0, "color": "Серый"}, "phone", "desktop")
    assert merged == {"depth": 1.4, "color": "Серый"}
    assert conflicts == []

    merged, conflicts = merge(base, current, {"depth": 1.5, "color": "Бурый"}, "phone", "desktop")
    assert merged == {"depth": 1.5, "color": "Бурый"}
    assert conflicts == [Conflict("depth", 1.5, "phone", 1.4, "desktop")]


def test_phone_base_ignores_desktop_versions() -> None:
    from app.field_data.merge import phone_base

    history = [
        ("phone", {"depth": 1.0, "color": "Бурый"}),
        ("desktop", {"depth": 1.0, "color": "Серый"}),
        ("phone", {"depth": 2.0, "color": "Серый"}),   # цвет остался от десктопа
    ]
    assert phone_base(history) == {"depth": 2.0, "color": "Бурый"}
    assert phone_base([]) == {}


@pytest.mark.skip(reason="card_validation(): реализация следующим заходом (§5.3)")
def test_card_validation_sampled_rule() -> None:
    ...


# --- executors (§5, §7): resolve / suggest_match ------------------------------


def test_resolve_alias_to_employee() -> None:
    from uuid import uuid4

    from app.project.executors import resolve

    alias, employee, other = uuid4(), uuid4(), uuid4()
    aliases = {alias: employee}
    assert resolve(alias, aliases) == employee   # alias_id → employee_id
    assert resolve(other, aliases) == other      # не в карте → как есть
    assert resolve(employee, {}) == employee     # пустая карта → как есть


def test_suggest_match_normalizes_name() -> None:
    from uuid import uuid4

    from app.project.executors import suggest_match

    ivanov, petrov = uuid4(), uuid4()
    candidates = [(ivanov, "Иванов И.И."), (petrov, "Петров П.")]
    # регистр/точки/лишние пробелы не значимы
    assert suggest_match("  иванов   и  и ", candidates) == ivanov
    assert suggest_match("Петров П.", candidates) == petrov
    assert suggest_match("Сидоров С.", candidates) is None   # нет совпадения
    assert suggest_match("", candidates) is None             # пустое ФИО → None

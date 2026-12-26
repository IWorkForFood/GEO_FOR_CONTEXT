"""Переходы статусов геомаршрута (§5, §7) — ЧИСТАЯ функция (тестируется без БД).

Жизненный цикл проверки маршрута на десктопе:

    processing ──submit──▶ moderation ──close──▶ closed
        ▲                      │
        └──────return──────────┘            (возврат на доработку)

`processing` — маршрут в работе, его можно править; `moderation` — отдан на проверку
старшему геологу; `closed` — проверка завершена. Из модерации можно вернуть на
доработку (`return`) или закрыть (`close`). Действия совпадают с `action` бизнес-элемента
`georoute` (schema_v4.sql: submit/return/close).

Статусы — строковые значения `RouteStatus` (а не импорт из models): import-linter
`pure-functions-are-pure` держит модуль без sqlalchemy/fastapi, а `models` тянет
sqlalchemy. Оболочка с БД — `field_data/georoutes.py`.
"""

from __future__ import annotations

PROCESSING = "processing"
MODERATION = "moderation"
CLOSED = "closed"

# action бизнес-элемента `georoute` → (из какого статуса, в какой). Единственный
# источник правды о допустимых переходах; `can_transition` и сервис читают его.
_TRANSITIONS: dict[str, tuple[str, str]] = {
    "submit": (PROCESSING, MODERATION),   # отдать на проверку
    "return": (MODERATION, PROCESSING),   # вернуть на доработку
    "close": (MODERATION, CLOSED),        # закрыть маршрут
}


def editable_in(status: str) -> bool:
    """Можно ли править маршрут и его точки в этом статусе (только `processing`, §5)."""
    return status == PROCESSING


def target_of(action: str) -> str | None:
    """Целевой статус действия (`submit`/`return`/`close`); неизвестное действие → None."""
    pair = _TRANSITIONS.get(action)
    return pair[1] if pair is not None else None


def can_transition(current: str, action: str) -> bool:
    """Допустим ли переход `action` из статуса `current` (иначе — отказ в сервисе)."""
    pair = _TRANSITIONS.get(action)
    return pair is not None and pair[0] == current


def actions_from(current: str) -> list[str]:
    """Какие действия доступны из статуса `current` (для показа кнопок на десктопе)."""
    return [action for action, (src, _) in _TRANSITIONS.items() if src == current]

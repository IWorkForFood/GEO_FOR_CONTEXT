"""Трёхстороннее слияние полевых данных (§5.1) — ЧИСТАЯ функция (тестируется без БД).

Сравнивает снимок базовой версии (`base`), текущую серверную запись (`current`) и
входящее изменение (`incoming`) по каждому полю. Правило: менял одну сторону — берётся
её значение; меняли обе по-разному — **выигрывает телефон**, серверное значение уходит
в список конфликтов (`rule = 'field_data_phone_wins'`). Оболочка с вводом-выводом —
`field_data/services.py::apply_change()`.

import-linter `pure-functions-are-pure` держит модуль без sqlalchemy/fastapi — поэтому
источники (`phone`/`desktop`) типизированы как `str` (значения `ChangeSource`), а не
импортируются из `app.db` (он тянет sqlalchemy). Поля — плоское пространство имён
(ключи `values`-словаря карточки + отдельные верхнеуровневые колонки); разворачивает и
собирает это представление вызывающая сторона (`services`), merge оперирует словарями.

Пока не покрыто (следующий заход): слияние `executors` через `aliases` (чтобы ID с
телефона и ID из employee_alias одного человека не давали ложный конфликт).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Conflict:
    """Один пополевой конфликт: чьё значение оставили, чьё отбросили (→ sync_conflict)."""

    field: str | None
    kept_value: Any
    kept_source: str          # значение ChangeSource — кто победил (телефон)
    lost_value: Any
    lost_source: str          # кто проиграл (обычно desktop)


def merge(
    base: dict[str, Any] | None,
    current: dict[str, Any] | None,
    incoming: dict[str, Any],
    incoming_source: str,
    current_source: str,
) -> tuple[dict[str, Any], list[Conflict]]:
    """Слить `incoming` поверх `current`, зная базу `base`, от которой правил телефон.

    * `current is None` — записи ещё нет: `incoming` принимается целиком (создание).
    * иначе по каждому присланному полю: если сервер его не менял относительно базы
      (`current == base`) — берём значение телефона без конфликта; если менял, а
      телефон прислал другое — телефон выигрывает, а серверное значение фиксируется
      как `Conflict`. Поля, которых телефон не присылал, остаются серверными.
    """
    if current is None:
        return dict(incoming), []

    base = base or {}
    merged = dict(current)
    conflicts: list[Conflict] = []
    for field, inc_val in incoming.items():
        cur_val = current.get(field)
        if cur_val == inc_val:
            continue                          # телефон прислал то же, что уже на сервере
        merged[field] = inc_val               # телефон всегда выигрывает по значению
        if cur_val != base.get(field):        # но сервер тоже менял это поле → конфликт
            conflicts.append(
                Conflict(field, inc_val, incoming_source, cur_val, current_source)
            )
    return merged, conflicts

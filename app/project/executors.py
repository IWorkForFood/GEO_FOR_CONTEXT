"""Исполнители: разрешение ID и подсказка соответствия (§5, §7). ЧИСТЫЕ функции без БД.

Замена исполнителя не переписывает полевые данные: ID = `alias_id` при чтении
разрешается в `employee_id` (`project.employee_alias`). Цепочек соответствий нет —
`employee_id` всегда указывает на исполнителя из списка. `suggest_match()` предлагает
«заменить на …», если ФИО совпадает без учёта регистра, точек и лишних пробелов.
Данные для функций готовит `project/services.py` (запросы к БД); import-linter
`pure-functions-are-pure` держит этот модуль без sqlalchemy/fastapi.
"""

from __future__ import annotations

import re
from uuid import UUID


def resolve(executor_id: UUID, aliases: dict[UUID, UUID]) -> UUID:
    """ID исполнителя из полевых данных → настоящий `employee_id`.

    `aliases` — карта `alias_id → employee_id` (`project.employee_alias`). Если ID есть
    в карте, это заменённый исполнитель с телефона — отдаём его `employee_id`; иначе ID
    уже указывает на исполнителя из списка и возвращается как есть. Цепочек нет:
    `employee_id` в карту ключом не входит (см. §5, `executors`-докстринг модуля).
    """
    return aliases.get(executor_id, executor_id)


def _normalize(name: str) -> str:
    """ФИО к сравнимому виду: регистр, точки и лишние пробелы не значимы.

    «Иванов И.И.» ≡ «иванов и и» ≡ «  Иванов   И.  И. ». Пустое ФИО → пустая строка.
    """
    return re.sub(r"\s+", " ", name.replace(".", " ").strip().lower()).strip()


def suggest_match(pending_name: str, candidates: list[tuple[UUID, str]]) -> UUID | None:
    """Подсказать «заменить на …» для pending-исполнителя по точному совпадению ФИО.

    Сравниваем нормализованные ФИО (регистр/точки/пробелы не значимы). Первый кандидат
    с совпавшим ФИО → его id; нет совпадения (или ФИО пустое) → None. Это только
    подсказка руководителю, не автозамена.
    """
    target = _normalize(pending_name)
    if not target:
        return None
    for employee_id, full_name in candidates:
        if _normalize(full_name) == target:
            return employee_id
    return None


def same_name(pending_name: str, candidates: list[tuple[UUID, str]]) -> list[UUID]:
    """Все кандидаты с тем же ФИО (как в `suggest_match`): их предлагаем первыми."""
    target = _normalize(pending_name)
    return [i for i, full_name in candidates if target and _normalize(full_name) == target]

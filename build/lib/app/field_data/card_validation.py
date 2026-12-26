"""Проверка карточки по форме (§5.3) — ЧИСТАЯ функция (тестируется без БД).

`validate(values, form, dict_options)` — типы (`number`/`text`/`list`), варианты
списка (`options` или значения справочника), `allow_custom`, обязательность. `sampled`
— выполнен ли `sampled_rule` (заполнены нужные поля → статус «отобрана»). Названия
полей, варианты и причины неотбора в код не зашиты — они в данных (`form_definition`,
`project/forms.py`), а значения справочников вызывающая сторона передаёт параметром
`dict_options` (чтобы модуль остался без обращений к БД).

import-linter `pure-functions-are-pure` держит модуль без sqlalchemy/geoalchemy2/fastapi;
`app.project.forms` — чистые Pydantic-модели (тоже без БД), поэтому импорт разрешён.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.project.forms import FormDefinition


@dataclass(frozen=True)
class FieldError:
    """Одна ошибка проверки карточки по форме (→ ответ 422 на правке десктопа)."""

    field: str                 # id поля формы (ключ в values); пусто — ошибка всей карточки
    code: str                  # required | type | not_in_options
    message: str               # человекочитаемое пояснение (для веб-формы)


def _is_blank(value: Any) -> bool:
    """Пусто ли значение поля: None или строка из одних пробелов (не заполнено)."""
    return value is None or (isinstance(value, str) and value.strip() == "")


def validate(
    values: dict[str, Any],
    form: FormDefinition,
    dict_options: dict[UUID, list[str]] | None = None,
) -> list[FieldError]:
    """Проверить `values` карточки по форме `form`; вернуть список ошибок (пусто — ок).

    Для каждого поля формы: обязательное и пустое → `required`; непустое проверяется по
    `type` (`number` — число, но не bool; `text` — строка; `list` — строка из допустимых
    вариантов). Варианты списка — inline `options` поля либо значения справочника из
    `dict_options[field.dictionary_id]`; при `allow_custom` произвольное значение
    допускается. Поля не из формы (лишние ключи `values`) не проверяются — их отсекает
    раскладка в сервисе.
    """
    dict_options = dict_options or {}
    errors: list[FieldError] = []
    for field in form.fields:
        value = values.get(field.id)
        if _is_blank(value):
            if field.required:
                errors.append(
                    FieldError(field.id, "required", f"Поле «{field.name}» обязательно")
                )
            continue

        if field.type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(
                    FieldError(field.id, "type", f"Поле «{field.name}» должно быть числом")
                )
        elif field.type == "text":
            if not isinstance(value, str):
                errors.append(
                    FieldError(field.id, "type", f"Поле «{field.name}» должно быть строкой")
                )
        elif field.type == "list":
            if not isinstance(value, str):
                errors.append(
                    FieldError(field.id, "type", f"Поле «{field.name}» должно быть значением списка")
                )
                continue
            if field.allow_custom:
                continue                       # произвольное значение разрешено
            allowed = (
                dict_options.get(field.dictionary_id)
                if field.dictionary_id is not None
                else field.options
            )
            if allowed is not None and value not in allowed:
                errors.append(
                    FieldError(field.id, "not_in_options", f"«{value}» нет в вариантах «{field.name}»")
                )
    return errors


def sampled(values: dict[str, Any], form: FormDefinition) -> bool:
    """Выполнен ли критерий «проба отобрана»: все поля `sampled_rule.required` заполнены.

    Пустой критерий (`required = []`) считается выполненным: нет требований — отбор
    состоялся, как только карточка заведена (статус определяет сервис по этому флагу).
    """
    return all(not _is_blank(values.get(field_id)) for field_id in form.sampled_rule.required)

"""Формат карточки — Pydantic-модели JSONB-полей `form_definition` (§6.7, §7).

Состав карточки — это ДАННЫЕ (`form_definition.fields`), а не код: новое поле — запись
в `form_definition`, не миграция. Эти модели валидируют `fields` и `sampled_rule` при
чтении и записи в сервисах. Названия полей, варианты и причины неотбора в код не зашивать.
Учёт проб отложен (§9).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FormField(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str                            # ключ в values
    name: str                          # подпись на телефоне и в выгрузке
    type: Literal["number", "text", "list", "map_point"]
    # map_point — поле-геоточка: значение телефон кладёт объектом
    # {longitude, latitude, altitude, accuracy, ...}; приём проецирует координату в
    # колонку sampling_record.geom_fact (карту десктоп рисует по ней). См. field_data.services.
    options: list[str] = []            # варианты для type=list (с телефона)
    dictionary_id: UUID | None = None  # или справочник (по id): значения и коды быстрого ввода
    allow_custom: bool = False         # можно ввести своё значение помимо списка
    required: bool = False
    order: int = 0


class SampledRule(BaseModel):
    model_config = ConfigDict(frozen=True)
    required: list[str] = []           # какие поля нужны для статуса «отобрана»


class FormDefinition(BaseModel):
    model_config = ConfigDict(frozen=True)
    scope: Literal["sampling_point", "observation_point"]
    version_no: int
    fields: list[FormField]
    sampled_rule: SampledRule = SampledRule()

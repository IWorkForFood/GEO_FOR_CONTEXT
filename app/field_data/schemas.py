"""Схемы ядра field_data (§7). Pydantic, frozen=True.

Здесь же — типы обмена, которые раньше были в `contracts`: `FieldChange` (единица,
которую `sync` отдаёт в `services.apply_change()`) и summary-DTO для `reports`.
Данные карточки передаются словарём `values` (id поля → значение), а не отдельным
атрибутом на каждое поле. `ChangeSource` берётся из `app.db` (§6.5). Учёт проб
отложен (§9).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db import ChangeSource


class SamplingRecordSummary(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    planned_point_id: UUID
    point_name: str | None = None      # имя проектной точки (planning)
    sample_no: int
    status: str                        # in_progress | sampled | not_sampled
    not_sampled_reason: str | None = None
    executors: list[UUID] = []         # ID исполнителей (employee / alias)
    values: dict[str, Any] = {}
    lon: float | None = None           # фактические координаты (WGS 84)
    lat: float | None = None


class ObservationPointSummary(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    georoute_id: UUID
    documented_at: datetime
    point_no: int
    description: str | None = None
    executors: list[UUID] = []
    values: dict[str, Any] = {}
    lon: float | None = None
    lat: float | None = None


class MediaSummary(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    kind: str                          # photo | audio
    file_name: str
    sha256: str
    executor_id: UUID | None = None
    caption: str | None = None


class RecordHistoryEntryOut(BaseModel):
    """Одна версия карточки для панели истории (кто/когда/что изменил)."""

    model_config = ConfigDict(frozen=True)
    record_version: int
    source: ChangeSource                # phone | desktop
    changed_at: datetime
    user_login: str | None = None       # правка с десктопа — логин автора
    device_label: str | None = None     # правка с телефона — метка устройства
    changed_fields: list[str] = []      # ключи, изменившиеся относительно прошлой версии


class RecordVersionSummary(BaseModel):
    """Строка ленты «Журнал»: версия полевой записи."""

    model_config = ConfigDict(frozen=True)
    entity: str                        # sampling_record | observation_point | georoute
    entity_id: UUID
    record_version: int
    source: ChangeSource
    changed_fields: list[str] = []     # что изменилось относительно предыдущей версии
    user_id: UUID | None = None
    device_id: UUID | None = None
    changed_at: datetime


# --- правка с десктопа: запросы и ответы (§5.3, §7) ---------------------------


class FieldErrorOut(BaseModel):
    """Ошибка проверки карточки по форме (тело ответа 422 на правке, из card_validation)."""

    model_config = ConfigDict(frozen=True)
    field: str
    code: str                          # required | type | not_in_options
    message: str


class RecordEdit(BaseModel):
    """Правка карточки точки опробования с десктопа (частичная: что прислали, то и меняем).

    `values` заменяет набор полей карточки целиком (как форма на экране). `status` задаётся
    явно только для `not_sampled` (нужна `not_sampled_reason`); в остальных случаях сервер
    выводит статус по `sampled_rule`. Отсутствующее поле (`None`) не трогаем.
    """

    model_config = ConfigDict(frozen=True)
    values: dict[str, Any] | None = None
    executors: list[UUID] | None = None
    status: Literal["not_sampled"] | None = None
    not_sampled_reason: str | None = None


class MovePoint(BaseModel):
    """Перенос фактической точки на карте: новые координаты WGS 84 (fact_source станет 'map')."""

    model_config = ConfigDict(frozen=True)
    lon: float
    lat: float


class RouteEdit(BaseModel):
    """Правка шапки геомаршрута (только в статусе `processing`)."""

    model_config = ConfigDict(frozen=True)
    route_no: str | None = None
    route_date: date | None = None
    weather: str | None = None
    goal: str | None = None
    conclusions: str | None = None
    executors: list[UUID] | None = None


class ObservationEdit(BaseModel):
    """Правка точки наблюдения маршрута (маршрут должен быть в статусе `processing`)."""

    model_config = ConfigDict(frozen=True)
    values: dict[str, Any] | None = None
    description: str | None = None
    executors: list[UUID] | None = None


class RouteTransition(BaseModel):
    """Смена статуса маршрута: submit → moderation, close → closed, return → processing."""

    model_config = ConfigDict(frozen=True)
    action: Literal["submit", "return", "close"]


class GeorouteView(BaseModel):
    """Шапка геомаршрута для десктопа."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    route_no: str
    route_date: date
    started_at: datetime | None = None
    ended_at: datetime | None = None
    observations: list[ObservationPointSummary] = []
    status: str                        # processing | moderation | closed
    weather: str | None = None
    goal: str | None = None
    conclusions: str | None = None
    executors: list[UUID] = []
    record_version: int


class MediaValuesIn(BaseModel):
    """Поля медиа внутри `FieldChange.values` при приёме через sync (ADR-0006).

    Типизирует «мешок» `values` для `entity="media"`: обязательные `kind`, `seq_no`,
    `file_name`, `sha256`, `size_bytes` и ровно одна привязка (карточка ИЛИ точка
    наблюдения — как CHECK таблицы `field_data.media`). Любое нарушение → ошибка
    валидации, которую сервис транслирует в `rejected: invalid_media`.
    """

    model_config = ConfigDict(frozen=True)
    sampling_record_id: UUID | None = None
    observation_point_id: UUID | None = None
    kind: Literal["photo", "audio"]
    seq_no: int
    file_name: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")   # 64-hex содержимого (как /sync/files)
    size_bytes: int
    executor_id: UUID | None = None
    taken_at: datetime | None = None
    caption: str | None = None

    @model_validator(mode="after")
    def _exactly_one_binding(self) -> "MediaValuesIn":
        bound = (self.sampling_record_id is not None) + (self.observation_point_id is not None)
        if bound != 1:
            raise ValueError("ровно одна привязка: sampling_record_id ИЛИ observation_point_id")
        return self


class MediaView(BaseModel):
    """Состояние медиа на сервере: привязка, статус передачи файла, подпись.

    Приём медиа идёт через sync (`FieldChange entity="media"` + `PUT /sync/files/{sha256}`);
    это представление возвращают десктоп-ручки правки подписи и просмотра.
    """

    model_config = ConfigDict(frozen=True)
    id: UUID
    kind: str                          # photo | audio
    file_name: str                     # имя как на телефоне (сервер не менял)
    sha256: str
    seq_no: int
    executor_id: UUID | None = None
    caption: str | None = None
    upload: str                        # pending | complete | failed
    storage_path: str | None = None


class CaptionIn(BaseModel):
    """Подпись к фото/аудио (редактируется на десктопе)."""

    model_config = ConfigDict(frozen=True)
    caption: str | None = None


class FieldChange(BaseModel):
    """Единица обмена: изменение полевой записи, которое sync отдаёт в apply_change()."""

    model_config = ConfigDict(frozen=True)
    entity: str                        # sampling_record | observation_point | georoute | media | track
    entity_id: UUID
    project_id: UUID
    base_version: int                  # версия, от которой правили (для трёхстороннего слияния)
    values: dict[str, Any] = {}        # поля записи (верхний уровень и values)
    source: ChangeSource
    device_id: UUID | None = None

"""Формат пакета проекта, версия 1 (§7). Pydantic = JSON-схема (общая с Kotlin).

`FORMAT_VERSION = "1"`. Из этих моделей генерируется JSON-схема в общий репозиторий;
менять её в одиночку нельзя (§0.3).

Здесь — ТЕЛО пакета: структура проекта (`ProjectStructureV1`) и исполнители. Шапка
(`PackageManifest`) и полевые данные (`OutboxChange`) живут в `sync/v1/schemas.py`
(это контракт эндпоинта), оттуда же собирается `PackageRequest`. Геометрия едет
GeoJSON (как и в выдаче `pull` через `ST_AsGeoJSON`) — всегда WGS 84 (§6.6).

ОБЪЁМ ЭТОГО ЗАХОДА: цепочка планирования, достаточная для «проекта с телефона» —
project → form_definition → contour → grid → profile → planned_point + исполнители.
Справочники (`dictionary`), наблюдения и медиа — следующим заходом.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.db import ChangeSource

FORMAT_VERSION = "1"


class ProjectV1(BaseModel):
    """Проект (→ project.project). `created_on` — кто завёл (phone при импорте с телефона)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    mode: Literal["geochemical", "geological"]
    site_name: str
    timezone: str
    crs: Literal["WGS84_DEG", "WGS84_UTM", "GSK2011"] = "WGS84_UTM"
    utm_zone: int | None = None        # обязателен при crs = WGS84_UTM (CHECK utm_zone_required)
    created_on: ChangeSource
    structure_version: int = 1


class FormDefinitionV1(BaseModel):
    """Определение формы (→ project.form_definition). `fields` — JSONB-массив (§6.7)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    scope: Literal["sampling_point", "observation_point"]
    version_no: int
    fields: list[Any] = []
    sampled_rule: dict[str, Any] = {"required": []}


class ContourV1(BaseModel):
    """Контур участка (→ planning.contour). `geom` — GeoJSON MultiPolygon, WGS 84."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    geom: dict[str, Any]
    source: Literal["GPX", "KML", "KMZ"]
    source_file: str | None = None


class GridV1(BaseModel):
    """Сеть (→ planning.grid). `start_point` — GeoJSON Point; шаги/азимут с CHECK-ами схемы."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    contour_id: UUID
    profile_step_m: float
    picket_step_m: float
    azimuth_deg: float
    start_point: dict[str, Any]
    algorithm_version: str


class ProfileV1(BaseModel):
    """Профиль (→ planning.profile). Ровно один из `grid_id`/`upload_id` (CHECK num_nonnulls=1)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    grid_id: UUID | None = None
    upload_id: UUID | None = None
    profile_no: int
    name: str


class PlannedPointV1(BaseModel):
    """Проектная точка (→ planning.planned_point). `geom` — GeoJSON Point, WGS 84."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    profile_id: UUID
    project_id: UUID
    name: str
    profile_no: int
    picket_no: int
    origin: Literal["grid", "xlsx"]
    geom: dict[str, Any]


class ExecutorV1(BaseModel):
    """Исполнитель проекта; один формат в обе стороны.

    Телефон → сервер: `id` — UUID из пула телефона (свой alias либо id, полученный с
    сервера); незнакомый серверу станет pending-employee.
    Сервер → телефон: `id` — под каким UUID исполнителя держать на телефоне (alias, если
    он есть, иначе `employee_id`); `alias_ids` — все привязанные alias. Пустой `alias_ids` —
    исполнитель ни к кому с телефона не привязан. Новые поля необязательны: старые пакеты
    их не содержат, на приёме `employee_id`/`alias_ids` не используются.
    """

    model_config = ConfigDict(frozen=True)
    id: UUID
    full_name: str
    device_id: UUID | None = None
    role: str | None = None            # должность (→ employee.position)
    employee_id: UUID | None = None
    alias_ids: list[UUID] = []


class ProjectStructureV1(BaseModel):
    """Структура проекта целиком — принимается ТОЛЬКО если проект серверу неизвестен (§3)."""

    model_config = ConfigDict(frozen=True)
    project: ProjectV1
    form_definitions: list[FormDefinitionV1] = []
    contours: list[ContourV1] = []
    grids: list[GridV1] = []
    profiles: list[ProfileV1] = []
    planned_points: list[PlannedPointV1] = []
    executors: list[ExecutorV1] = []


class TrackPointV1(BaseModel):
    """Одна GPS-засечка трека (→ planning.track_point). Координаты WGS 84."""

    model_config = ConfigDict(frozen=True)
    recorded_at: str                   # ISO-datetime (ключ вместе с track_id)
    lon: float
    lat: float
    altitude_m: float | None = None
    h_accuracy_m: float | None = None


class TrackV1(BaseModel):
    """Трек прохождения маршрута (→ planning.track + track_point). `id` = id сессии/маршрута
    (`georoute.id`), чтобы линия пути находилась по id маршрута. Полная детализация —
    точки едут целиком (без прореживания), отдельной частью пакета `tracks.jsonl`."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    project_id: UUID
    device_id: UUID | None = None
    work_date: str                     # ISO-date
    executors: list[UUID] = []
    name: str | None = None
    source: str = "phone"
    started_at: str | None = None
    ended_at: str | None = None
    points: list[TrackPointV1] = []

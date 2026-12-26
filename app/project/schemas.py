"""Pydantic-схемы HTTP-API модуля project (§4). Только для роутера модуля.

Формат формы карточки — в `project/forms.py` (FormDefinition и т. д.).

`DesktopProjectStructure` — тело `POST /projects`: десктоп собирает проект локально
(статус «в процессе создания» живёт на клиенте) и публикует целиком одной транзакцией.
`project_id` в дочерние секции не дублируется — проставляется из `project.id` в
`project/structure.py`. Крупные тайлы подложек заливаются заранее `PUT /sync/files/{sha256}`.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator


class DesktopProjectV1(BaseModel):
    """Шапка проекта при создании с десктопа (→ project.project; created_on=desktop)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    mode: Literal["geochemical", "geological"]
    site_name: str
    timezone: str                      # пояс показа/выгрузки времён (хранятся в UTC)
    work_day_start: time = time(7, 0)  # начало рабочего дня в поясе проекта (подтверждение исполнителей); настраивается
    crs: Literal["WGS84_DEG", "WGS84_UTM", "GSK2011"] = "WGS84_UTM"
    utm_zone: int | None = None        # обязателен при crs = WGS84_UTM (CHECK utm_zone_required)
    edit_code: str | None = None       # plaintext → argon2 → edit_code_hash (право редактировать)


class FormDefinitionIn(BaseModel):
    """Определение формы карточки (→ project.form_definition). `fields` — JSONB-массив."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    scope: Literal["sampling_point", "observation_point"]
    version_no: int = 1
    fields: list[Any] = []
    sampled_rule: dict[str, Any] = {"required": []}


class ContourIn(BaseModel):
    """Контур участка (→ planning.contour). `geom` — GeoJSON MultiPolygon, WGS 84."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    geom: dict[str, Any]
    source: Literal["GPX", "KML", "KMZ"]
    source_file: str | None = None


class BasemapIn(BaseModel):
    """Подложка (→ planning.basemap). Тайлы залиты заранее через `PUT /sync/files/{sha256}`."""

    model_config = ConfigDict(frozen=True)
    name: str
    format: Literal["MBTiles", "PMTiles"]
    sha256: str
    size_bytes: int
    extent: dict[str, Any] | None = None   # GeoJSON Polygon, охват подложки (опц.)


class GridIn(BaseModel):
    """Сеть (→ planning.grid). `start_point` — GeoJSON Point; `contour_id` — из `contours`."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    contour_id: UUID
    profile_step_m: float
    picket_step_m: float
    azimuth_deg: float
    start_point: dict[str, Any]
    algorithm_version: str


class ProfileIn(BaseModel):
    """Профиль (→ planning.profile). Ровно один из `grid_id`/`upload_id` (CHECK num_nonnulls=1)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    grid_id: UUID | None = None
    upload_id: UUID | None = None
    profile_no: int
    name: str


class PlannedPointIn(BaseModel):
    """Проектная точка (→ planning.planned_point). `geom` — GeoJSON Point, `profile_id` — из `profiles`."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    profile_id: UUID
    name: str
    profile_no: int
    picket_no: int
    origin: Literal["grid", "xlsx"]
    geom: dict[str, Any]


class DesktopProjectStructure(BaseModel):
    """Тело `POST /projects`: проект + поля карточки + контуры + подложки + сеть/профили/точки,
    одной транзакцией.

    Сеть (`grids`), профили и проектные точки собираются на десктопе заранее и публикуются
    вместе со структурой (как в пакете с телефона). FK-цепочка внутри:
    `planned_point → profile → grid → contour` — поэтому точки идут вместе со своими профилями
    и сетью; `project_id` в дочерние секции не дублируется (проставляется в `structure.py`).
    """

    model_config = ConfigDict(frozen=True)
    project: DesktopProjectV1
    form_definitions: list[FormDefinitionIn] = []
    contours: list[ContourIn] = []
    basemaps: list[BasemapIn] = []
    grids: list[GridIn] = []
    profiles: list[ProfileIn] = []
    planned_points: list[PlannedPointIn] = []


class ProjectCreated(BaseModel):
    """Ответ `POST /projects`."""

    model_config = ConfigDict(frozen=True)
    project_id: UUID
    status: Literal["created"] = "created"


class ProjectEdit(BaseModel):
    """Тело `PATCH /projects/{id}`: частичная правка шапки (переданы только меняемые поля)."""

    model_config = ConfigDict(frozen=True)
    name: str | None = None
    site_name: str | None = None


class ProjectHeader(BaseModel):
    """Ответ `PATCH /projects/{id}`: актуальная шапка проекта после правки."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    site_name: str


class EmployeeIn(BaseModel):
    """Тело `POST /projects/{id}/employees`: нового исполнителя (`full_name`) или
    существующего из общего списка сервера (`employee_id`). Нужно ровно одно из двух."""

    model_config = ConfigDict(frozen=True)
    full_name: str | None = None
    position: str | None = None
    employee_id: UUID | None = None

    @model_validator(mode="after")
    def _one_source(self) -> "EmployeeIn":
        if self.employee_id is None and not (self.full_name and self.full_name.strip()):
            raise ValueError("нужно указать full_name (новый) или employee_id (из списка)")
        if self.employee_id is not None and self.full_name:
            raise ValueError("full_name и employee_id взаимоисключающие")
        return self


class EmployeeAdded(BaseModel):
    """Ответ `POST /projects/{id}/employees`: id добавленного на проект исполнителя."""

    model_config = ConfigDict(frozen=True)
    employee_id: UUID
    status: Literal["added"] = "added"


class EmployeeCreate(BaseModel):
    """Тело `POST /employees`: новый исполнитель в общий реестр (ФИО обязательно)."""

    model_config = ConfigDict(frozen=True)
    full_name: str
    position: str | None = None

    @model_validator(mode="after")
    def _name_required(self) -> "EmployeeCreate":
        if not self.full_name.strip():
            raise ValueError("full_name не может быть пустым")
        return self


class PendingEmployeeProject(BaseModel):
    """Проект, в котором числится исполнитель."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str


class EmployeeOut(BaseModel):
    """Исполнитель проекта в обзоре `GET /projects/{id}/employees` и общий реестр `GET /employees`.

    `status`: `confirmed` — внесён с десктопа руководителем; `pending` — пришёл с
    телефона и ждёт подтверждения (ADR-0002 §3). `user_id` — к какой веб-учётке привязан
    исполнитель (геолог видит проекты, где он числится); `None` — не привязан.
    `alias_ids` — UUID, которыми исполнителя подписывают телефоны: в полевых данных
    встречается и `id`, и любой из них. Заполняется только в списке проекта.
    `projects` — проекты исполнителя, доступные текущему пользователю (различать тёзок).
    Заполняется только в общем реестре.
    """

    model_config = ConfigDict(frozen=True)
    id: UUID
    full_name: str
    position: str | None = None
    status: Literal["pending", "confirmed"]
    user_id: UUID | None = None
    alias_ids: list[UUID] = []
    projects: list[PendingEmployeeProject] = []


class PendingEmployeeOut(BaseModel):
    """Исполнитель с телефона, ждущий решения (`GET /employees/pending`).

    `same_name_ids` — подтверждённые исполнители с тем же ФИО (подсказка, не автозамена).
    `can_confirm`/`can_merge` — доступны ли решения текущему пользователю, `reason` — почему
    нет. Для объединения сервер проверяет ещё и выбранного исполнителя.
    """

    model_config = ConfigDict(frozen=True)
    id: UUID
    full_name: str
    position: str | None = None
    projects: list[PendingEmployeeProject]
    same_name_ids: list[UUID]
    can_confirm: bool
    can_merge: bool
    reason: str | None = None


class EmployeeMerge(BaseModel):
    """Тело `POST /employees/{id}/merge`: с кем объединить."""

    model_config = ConfigDict(frozen=True)
    target_id: UUID


class EmployeeResolved(BaseModel):
    """Итог решения: под каким id исполнитель теперь в реестре."""

    model_config = ConfigDict(frozen=True)
    employee_id: UUID


class EmployeeUserLink(BaseModel):
    """Тело `PUT /employees/{id}/user`: привязать исполнителя к веб-учётке геолога."""

    user_id: UUID


class CardFieldView(BaseModel):
    """Поле формы карточки для подписи значений на десктопе (id → name/type)."""

    model_config = ConfigDict(frozen=True)
    id: str
    name: str
    type: str                          # number | text | list
    options: list[str] = []


# Типы сущностей в обзоре проекта: свои (project) + planning (через порт PlanningSink).
ProjectEntityType = Literal[
    "form_definition",
    "dictionary",
    "employee",
    "contour",
    "grid",
    "profile",
    "planned_point",
    "basemap",
    "track",
]


class ProjectEntity(BaseModel):
    """Одна сущность проекта в обзоре: её тип и id (`entity` + `entity_id`)."""

    model_config = ConfigDict(frozen=True)
    type: ProjectEntityType
    id: UUID


class ProjectOverview(BaseModel):
    """Карточка проекта в списке `GET /projects`: шапка + плоский список сущностей."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    mode: Literal["geochemical", "geological"]
    site_name: str
    crs: Literal["WGS84_DEG", "WGS84_UTM", "GSK2011"]
    created_on: Literal["phone", "desktop"]
    created_at: datetime
    entities: list[ProjectEntity] = []

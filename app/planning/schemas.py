"""Pydantic-схемы HTTP-API модуля planning (§4). Только для роутера модуля."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# TODO (next pass): ContourDTO, GridParams, request/response-схемы контура/сети/профилей.


class PlannedPointEdit(BaseModel):
    """Тело `PATCH /planning/planned-points/{id}`: частичная правка (`name` и/или координаты).

    Координаты — WGS 84 (`lon`/`lat`, srid=4326, как `geom` точки); задаются вместе, чтобы
    перенести точку в новое место на карте. Оба None — геометрию не трогаем.
    """

    model_config = ConfigDict(frozen=True)
    name: str | None = None
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)


class PlannedPointView(BaseModel):
    """Ответ правки проектной точки: актуальные поля после изменения."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    profile_no: int
    picket_no: int

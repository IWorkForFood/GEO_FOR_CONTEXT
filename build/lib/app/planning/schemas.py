"""Pydantic-схемы HTTP-API модуля planning (§4). Только для роутера модуля."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

# TODO (next pass): ContourDTO, GridParams, request/response-схемы контура/сети/профилей.


class PlannedPointEdit(BaseModel):
    """Тело `PATCH /planning/planned-points/{id}`: частичная правка (пока только `name`)."""

    model_config = ConfigDict(frozen=True)
    name: str | None = None


class PlannedPointView(BaseModel):
    """Ответ правки проектной точки: актуальные поля после изменения."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    profile_no: int
    picket_no: int
